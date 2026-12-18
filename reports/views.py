"""Reports: totals, charts and CSV export for the expenses the user may see
(their own, their team's, or everyone's for finance and admins)."""
import csv
import datetime

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from accounts.models import full_name
from accounts.permissions import report_employees, report_scope_label, visible_where
from core.utils import api_login_required, form_errors
from expenses.models import CATEGORY_LABELS, STATUS_LABELS, Expense, expense_to_dict
from finance.models import METHOD_LABELS

from .forms import ReportFilterForm

RECENT_LIMIT = 25   # expenses listed under the charts
MAX_MONTHS = 24     # bars in the monthly chart


@login_required
def report_page(request):
    return render(request, "reports/index.html", {
        "statuses": Expense.Status.choices, "categories": Expense.Category.choices,
    })


@require_GET
@api_login_required
def api_reports(request):
    """GET /api/reports/?date_from=&date_to=&status=&category=&employee="""
    form = get_filter_form(request)
    if form.is_bound and not form.is_valid():
        return form_errors(form)
    filters = form.filters() if form.is_bound else {}
    where, params = get_where(request.user, filters)
    show_people = "employee" in form.fields
    monthly = monthly_totals(where, params, filters)

    return JsonResponse({
        "scope_label": report_scope_label(request.user),
        "kpis": Expense.report_totals(where, params),
        "monthly": monthly,
        "categories": category_totals(where, params),
        "statuses": status_totals(where, params),
        "show_people": show_people,
        "employees": top_claimants(where, params) if show_people else [],
        "employee_options": form.employees if show_people else [],
        "recent": [expense_to_dict(e) for e in Expense.search(where, params, limit=RECENT_LIMIT)],
        "recent_limit": RECENT_LIMIT,
    })


@require_GET
@api_login_required
def api_export(request):
    """GET /api/reports/export/  same filters, downloaded as a CSV file"""
    form = get_filter_form(request)
    filters = form.filters() if form.is_bound else {}
    where, params = get_where(request.user, filters)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="expenses-{timezone.localdate():%Y%m%d}.csv"'
    response.write("﻿")  # so Excel opens the file as UTF-8 (₹)

    writer = csv.writer(response)
    writer.writerow([
        "ID", "Employee", "Department", "Category", "Expense date", "Amount (INR)", "Status",
        "Submitted at", "Paid on", "Payment method", "Payment reference", "Description",
    ])
    for e in Expense.report_export(where, params):
        paid = e.paid_on is not None
        writer.writerow([
            e.id,
            csv_safe(full_name(e, "employee")),
            csv_safe(e.employee_department or ""),
            CATEGORY_LABELS.get(e.category, e.category),
            e.date.isoformat(),
            f"{e.amount:.2f}",
            STATUS_LABELS.get(e.status, e.status),
            timezone.localtime(e.submitted_at).strftime("%Y-%m-%d %H:%M"),
            e.paid_on.isoformat() if paid else "",
            METHOD_LABELS.get(e.method, e.method) if paid else "",
            csv_safe(e.reference if paid else ""),
            csv_safe(e.description),
        ])
    return response


# =========================================================================
# Helpers
# =========================================================================

def get_filter_form(request):
    employees = [
        {"id": u.id, "name": f"{u.first_name} {u.last_name}".strip() or u.username}
        for u in report_employees(request.user)
    ]
    return ReportFilterForm(request.GET or None, employees=employees)


def get_where(user, filters):
    """SQL condition: what the user may see, narrowed by the filters."""
    where, params = visible_where(user)
    if filters.get("date_from"):
        where += " AND e.`date` >= %s"
        params.append(filters["date_from"])
    if filters.get("date_to"):
        where += " AND e.`date` <= %s"
        params.append(filters["date_to"])
    if filters.get("status"):
        where += " AND e.status = %s"
        params.append(filters["status"])
    if filters.get("category"):
        where += " AND e.category = %s"
        params.append(filters["category"])
    if filters.get("employee"):
        where += " AND e.employee_id = %s"
        params.append(filters["employee"])
    return where, params


def add_months(day, months):
    """First day of the month `months` after day's month."""
    month_index = day.month - 1 + months
    return datetime.date(day.year + month_index // 12, month_index % 12 + 1, 1)


def monthly_totals(where, params, filters):
    """One bar per month: the last 12 months, or the filtered date range (max 24 months)."""
    end = (filters.get("date_to") or timezone.localdate()).replace(day=1)
    start = filters.get("date_from")
    start = start.replace(day=1) if start else add_months(end, -11)
    if start > end:
        start = end
    if (end.year - start.year) * 12 + end.month - start.month >= MAX_MONTHS:
        start = add_months(end, -(MAX_MONTHS - 1))

    by_month = {row["month_start"]: row for row in Expense.report_by_month(where, params, start, add_months(end, 1))}
    months = []
    month = start
    while month <= end:
        row = by_month.get(month, {})
        months.append({"month": month, "total": row.get("total") or 0, "count": row.get("count") or 0})
        month = add_months(month, 1)

    peak = max((m["total"] for m in months), default=0)
    for m in months:
        m["pct"] = round(m["total"] / peak * 100) if peak else 0
    return {"months": months, "peak": peak}


def category_totals(where, params):
    rows = Expense.report_by_category(where, params)
    grand_total = sum(r["total"] for r in rows)
    peak = rows[0]["total"] if rows else 0
    for r in rows:
        r["label"] = CATEGORY_LABELS.get(r["category"], r["category"])
        r["pct"] = round(r["total"] / peak * 100) if peak else 0
        r["share"] = round(r["total"] / grand_total * 100) if grand_total else 0
    return rows


def status_totals(where, params):
    found = {r["status"]: r for r in Expense.report_by_status(where, params)}
    rows = []
    for value, label in Expense.Status.choices:
        row = found.get(value, {})
        rows.append({"status": value, "label": label, "count": row.get("count", 0), "total": row.get("total") or 0})
    peak = max((r["count"] for r in rows), default=0)
    for r in rows:
        r["pct"] = round(r["count"] / peak * 100) if peak else 0
    return rows


def top_claimants(where, params):
    rows = []
    for r in Expense.report_by_employee(where, params):
        rows.append({
            "name": f"{r['first_name']} {r['last_name']}".strip() or r["username"],
            "department": r["department"] or "",
            "total": r["total"],
            "count": r["count"],
            "paid": r["paid"] or 0,
        })
    return rows


def csv_safe(value):
    """Stop spreadsheet apps from treating user text as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
