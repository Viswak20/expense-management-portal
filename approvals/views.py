"""Manager approvals: the team's queue and approve / reject / ask-for-info decisions."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from accounts.models import full_name
from accounts.permissions import approval_where, can_approve, is_manager
from core.utils import api_login_required, forbidden, form_errors, get_tab, success
from expenses.models import Expense, ExpenseAction, expense_to_dict

from .forms import ManagerDecisionForm

Status = Expense.Status
Action = ExpenseAction.Type

# decision -> (history entry, new status)
DECISIONS = {
    "approve": (Action.APPROVED, Status.APPROVED),
    "reject": (Action.REJECTED, Status.REJECTED),
    "request_info": (Action.INFO_REQUESTED, Status.INFO_REQUESTED),
}


@login_required
def approval_queue(request):
    if not is_manager(request.user):
        return forbidden(request)
    return render(request, "approvals/queue.html")


@require_GET
@api_login_required
def api_approvals(request):
    """GET /api/approvals/?tab=pending|info|decided"""
    user = request.user
    if not is_manager(user):
        raise PermissionDenied("You don't have permission to open this page.")
    tab = get_tab(request, {"pending", "info", "decided"}, "pending")
    team, params = approval_where(user)  # this manager's team (everyone for admins)

    # Each tab: (WHERE condition, params, ORDER BY)
    tabs = {
        "pending": (team + " AND e.status = %s", [*params, Status.PENDING], "e.submitted_at ASC"),
        "info": (team + " AND e.status = %s", [*params, Status.INFO_REQUESTED], "e.submitted_at DESC"),
        "decided": (
            team + " AND EXISTS (SELECT 1 FROM expenses_expenseaction a"
                   "             WHERE a.expense_id = e.id AND a.actor_id = %s AND a.action IN (%s, %s))",
            [*params, user.pk, Action.APPROVED, Action.REJECTED],
            "e.updated_at DESC",
        ),
    }
    where, where_params, order_by = tabs[tab]

    return JsonResponse({
        "tabs": [
            {"key": "pending", "label": "Awaiting my approval", "count": Expense.count(*tabs["pending"][:2])},
            {"key": "info", "label": "Waiting on employee", "count": Expense.count(*tabs["info"][:2])},
            {"key": "decided", "label": "Decided by me", "count": Expense.count(*tabs["decided"][:2])},
        ],
        "active_tab": tab,
        "action_label": "Review" if tab == "pending" else "View",
        "expenses": [expense_to_dict(e) for e in Expense.search(where, where_params, order_by)],
    })


@require_POST
@api_login_required
def api_decide(request, pk):
    """POST /api/approvals/<pk>/decide/  decision=approve|reject|request_info, comment"""
    user = request.user
    if not is_manager(user):
        raise PermissionDenied("You don't have permission to open this page.")
    Expense.get_or_404(pk, *approval_where(user))  # 404 if it isn't in this manager's team
    form = ManagerDecisionForm(request.POST)
    if not form.is_valid():
        return form_errors(form)

    decision = form.cleaned_data["decision"]
    with transaction.atomic():
        expense = Expense.lock(pk)  # nobody else can change it until we are done
        if not can_approve(user, expense):
            raise PermissionDenied("You can't make a decision on this expense.")
        action, new_status = DECISIONS[decision]
        Expense.change_status(expense, user.pk, action, new_status, form.cleaned_data["comment"])

    text = {
        "approve": f"Approved expense #{expense.id}. Sent to finance for verification.",
        "reject": f"Rejected expense #{expense.id}.",
        "request_info": f"Asked {full_name(expense, 'employee')} for more information on expense #{expense.id}.",
    }
    return success(request, text[decision], reverse("approval_queue"))
