"""Added to every page: the signed-in user, the sidebar for their role, and flash messages."""
from django.contrib.messages import get_messages
from django.utils import timezone

from accounts.permissions import approval_where, finance_where, is_finance, is_manager, role_label
from expenses.models import Expense


def app(request):
    context = {
        "today": timezone.localdate().isoformat(),
        "flash": [{"message": str(m), "type": m.level_tag} for m in get_messages(request)],
    }
    user = request.user
    if user.is_authenticated:
        name = user.get_full_name() or user.username
        context["me"] = {"name": name, "initial": name[:1].upper(), "role_label": role_label(user)}
        context["nav"] = sidebar(request)
    return context


def sidebar(request):
    """Sidebar sections. Managers and finance get extra links, with how many items wait for them."""
    user = request.user
    current = request.resolver_match.url_name if request.resolver_match else ""
    Status = Expense.Status

    def link(url_name, icon, label, count=0, attention=False, also_active_on=()):
        return {
            "url_name": url_name, "icon": icon, "label": label, "count": count, "attention": attention,
            "active": current == url_name or current in also_active_on,
        }

    needs_my_answer = Expense.count("e.employee_id = %s AND e.status = %s", [user.pk, Status.INFO_REQUESTED])
    sections = [
        ("My workspace", [
            link("expense_list", "grid", "My Expenses", needs_my_answer, attention=True,
                 also_active_on=("expense_detail", "expense_respond")),
            link("expense_new", "plus-circle", "Submit Expense"),
        ]),
    ]

    if is_manager(user):
        team, params = approval_where(user)
        to_approve = Expense.count(team + " AND e.status = %s", [*params, Status.PENDING])
        sections.append(("Manager", [link("approval_queue", "users", "Approvals", to_approve)]))

    if is_finance(user):
        others, params = finance_where(user)
        to_verify = Expense.count(others + " AND e.status = %s", [*params, Status.APPROVED])
        to_pay = Expense.count(others + " AND e.status = %s", [*params, Status.VERIFIED])
        sections.append(("Finance", [
            link("finance_verification", "shield", "Verification", to_verify),
            link("finance_payments", "card", "Reimbursements", to_pay),
        ]))

    sections.append(("Insights", [link("report_index", "chart", "Reports")]))
    return sections
