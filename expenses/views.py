"""Employee expenses: My Expenses, submit, detail, and answering a manager's question.

Pages are rendered by Django; each page's AngularJS controller then loads its data
from the api_* views below (JSON).

Workflow: pending -> (info_requested <-> pending) -> approved -> verified -> paid
          (rejected can happen at the manager or the finance step)
"""
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.permissions import (can_approve, can_pay, can_respond, can_verify, can_view,
                                  is_finance, is_owner)
from core.utils import api_login_required, forbidden, form_errors, success
from finance.models import Reimbursement, payment_to_dict

from .forms import ExpenseForm, ExpenseResponseForm
from .models import (CATEGORY_LABELS, Expense, ExpenseAction, action_to_dict, expense_to_dict,
                     receipt_filename)

Status = Expense.Status


# =========================================================================
# Pages
# =========================================================================

@login_required
def expense_list(request):
    return render(request, "expenses/list.html")


@login_required
def expense_new(request):
    return render(request, "expenses/form.html", {"mode": "create", "categories": Expense.Category.choices})


@login_required
def expense_detail(request, pk):
    expense = Expense.get_or_404(pk)
    user = request.user
    if not can_view(user, expense):
        return forbidden(request, "You don't have access to this expense.")

    # Each action form is only put in the page for the user allowed to use it
    context = {
        "expense": expense,
        "can_approve": can_approve(user, expense),
        "can_verify": can_verify(user, expense),
        "can_pay": can_pay(user, expense),
        "can_respond": can_respond(user, expense),
        "payment_methods": Reimbursement.Method.choices,
    }

    # Breadcrumb back to the list the user most likely came from
    if is_owner(user, expense):
        context["crumb"] = ("expense_list", "My Expenses")
    elif context["can_approve"]:
        context["crumb"] = ("approval_queue", "Approvals")
    elif context["can_verify"]:
        context["crumb"] = ("finance_verification", "Verification")
    elif context["can_pay"]:
        context["crumb"] = ("finance_payments", "Reimbursements")
    else:
        context["crumb"] = ("report_index", "Reports")

    return render(request, "expenses/detail.html", context)


@login_required
def expense_respond(request, pk):
    expense = Expense.get_or_404(pk)
    if not can_respond(request.user, expense):
        return forbidden(request, "This expense is not waiting for your response.")
    return render(request, "expenses/form.html", {
        "mode": "respond", "pk": pk, "expense": expense, "categories": Expense.Category.choices,
    })


# =========================================================================
# API
# =========================================================================

@require_http_methods(["GET", "POST"])
@api_login_required
def api_expenses(request):
    """GET: my expenses (optionally ?status=) with totals.  POST: submit a new expense."""
    if request.method == "POST":
        return submit_expense(request)

    user_id = request.user.pk
    status = request.GET.get("status", "")
    if status in Status.values:
        expenses = Expense.search("e.employee_id = %s AND e.status = %s", [user_id, status])
    else:
        status = ""
        expenses = Expense.search("e.employee_id = %s", [user_id])

    return JsonResponse({
        "summary": Expense.summary_for(user_id),
        "status": status,
        "expenses": [expense_to_dict(e) for e in expenses],
    })


def submit_expense(request):
    form = ExpenseForm(request.POST, request.FILES)
    if not form.is_valid():
        return form_errors(form)
    data = form.cleaned_data
    with transaction.atomic():
        expense_id = Expense.insert(
            request.user.pk, data["amount"], data["category"], data["date"], data["description"],
            save_receipt(data["receipt"]),
        )
    expense = Expense.get(expense_id)
    return success(
        request, f"Expense of ₹{expense.amount:,.2f} submitted for manager approval.",
        reverse("expense_detail", args=[expense.id]), status=201, expense=expense_to_dict(expense),
    )


@require_GET
@api_login_required
def api_expense(request, pk):
    """Everything the detail page shows for one expense."""
    expense = Expense.get_or_404(pk)
    user = request.user
    if not can_view(user, expense):
        raise PermissionDenied("You don't have access to this expense.")

    info_request = None
    if expense.status == Status.INFO_REQUESTED:
        info_request = ExpenseAction.latest(expense.id, action=ExpenseAction.Type.INFO_REQUESTED)
    payment = Reimbursement.for_expense(expense.id) if expense.status == Status.PAID else None
    show_checks = is_finance(user) and expense.status in (Status.APPROVED, Status.VERIFIED, Status.PAID)
    allowed_to_pay = can_pay(user, expense)

    return JsonResponse({
        "expense": expense_to_dict(expense),
        "stages": get_stages(expense),
        "actions": [action_to_dict(a) for a in ExpenseAction.for_expense(expense.id)],
        "info_request": action_to_dict(info_request),
        "reimbursement": payment_to_dict(payment),
        "checks": policy_checks(expense) if show_checks else None,
        "permissions": {
            "is_owner": is_owner(user, expense),
            "can_approve": can_approve(user, expense),
            "can_verify": can_verify(user, expense),
            "can_pay": allowed_to_pay,
            "can_respond": can_respond(user, expense),
        },
        "payment_defaults": {"amount": expense.amount, "paid_on": timezone.localdate()} if allowed_to_pay else None,
    })


@require_POST
@api_login_required
def api_respond(request, pk):
    """The employee answers the manager's question; the claim goes back to the manager."""
    form = ExpenseResponseForm(request.POST, request.FILES)
    with transaction.atomic():
        expense = Expense.lock(pk)  # nobody else can change it until we are done
        if not can_respond(request.user, expense):
            raise PermissionDenied("This expense is not waiting for your response.")
        if not form.is_valid():
            return form_errors(form)
        data = form.cleaned_data
        new_receipt = save_receipt(data["receipt"]) if data.get("receipt") else None
        Expense.update_details(expense.id, data["amount"], data["category"], data["date"],
                               data["description"], new_receipt)
        Expense.change_status(expense, request.user.pk, ExpenseAction.Type.RESUBMITTED, Status.PENDING,
                              data["response"])
    return success(
        request, "Response sent. The expense is back with your manager.",
        reverse("expense_detail", args=[expense.id]), expense_id=expense.id,
    )


# =========================================================================
# Helpers
# =========================================================================

def save_receipt(upload):
    """Store an uploaded receipt under receipts/YYYY/MM/ and return its file name."""
    field = Expense._meta.get_field("receipt")
    name = field.generate_filename(None, upload.name)
    return field.storage.save(name, upload, max_length=field.max_length)


def get_stages(expense):
    """The four workflow steps and how far the expense got, for the progress bar."""
    labels = ["Submitted", "Manager approval", "Finance verification", "Reimbursement"]
    subs = {
        "done": "Completed", "current": "In progress", "attention": "Waiting on employee",
        "failed": "Rejected", "upcoming": "Not started",
    }
    rejected = expense.status == Status.REJECTED
    if rejected:
        last = ExpenseAction.latest(expense.id, to_status=Status.REJECTED)
        progress = 2 if last and last.action == ExpenseAction.Type.FINANCE_REJECTED else 1
    else:
        progress = {
            Status.PENDING: 1, Status.INFO_REQUESTED: 1,
            Status.APPROVED: 2, Status.VERIFIED: 3, Status.PAID: 4,
        }[expense.status]

    stages = []
    for index, label in enumerate(labels):
        if index < progress:
            state = "done"
        elif index == progress:
            if rejected:
                state = "failed"
            elif expense.status == Status.INFO_REQUESTED:
                state = "attention"
            else:
                state = "current"
        else:
            state = "upcoming"
        stages.append({"label": label, "state": state, "sub": subs[state]})
    return stages


# Finance policy: maximum amount per claim by category (INR), and how old a claim may be
CATEGORY_LIMITS = {
    Expense.Category.TRAVEL: Decimal("10000"),
    Expense.Category.FOOD: Decimal("2000"),
    Expense.Category.ACCOMMODATION: Decimal("8000"),
    Expense.Category.OFFICE_SUPPLIES: Decimal("5000"),
    Expense.Category.TRAINING: Decimal("25000"),
    Expense.Category.OTHER: Decimal("3000"),
}
MAX_CLAIM_AGE_DAYS = 90


def policy_checks(expense):
    """The checks finance sees before verifying a claim."""
    limit = CATEGORY_LIMITS.get(expense.category)
    category = CATEGORY_LABELS.get(expense.category, expense.category)
    age_days = (timezone.localtime(expense.submitted_at).date() - expense.date).days
    duplicate_id = Expense.find_duplicate(expense)
    approved_by_other = ExpenseAction.approved_by_someone_else(expense.id, expense.employee_id)

    return [
        {
            "label": "Receipt attached",
            "passed": bool(expense.receipt),
            "detail": receipt_filename(expense) if expense.receipt else "No receipt on file",
        },
        {
            "label": f"Within {category} limit",
            "passed": limit is None or expense.amount <= limit,
            "detail": f"₹{expense.amount:,.2f} of ₹{limit:,.0f} allowed" if limit else "No limit set",
        },
        {
            "label": f"Claimed within {MAX_CLAIM_AGE_DAYS} days",
            "passed": age_days <= MAX_CLAIM_AGE_DAYS,
            "detail": f"Submitted {age_days} day{'s' if age_days != 1 else ''} after the expense",
        },
        {
            "label": "No duplicate claim",
            "passed": duplicate_id is None,
            "detail": f"Matches expense #{duplicate_id}" if duplicate_id else "No matching claims found",
        },
        {
            "label": "Independent manager approval",
            "passed": approved_by_other,
            "detail": "Approved by someone other than the claimant" if approved_by_other else "Approval record missing",
        },
    ]
