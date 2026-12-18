"""Finance: verify manager-approved expenses and record reimbursements."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from accounts.permissions import can_pay, can_verify, finance_where, is_finance
from core.utils import api_login_required, forbidden, form_errors, get_tab, success
from expenses.models import Expense, ExpenseAction, expense_to_dict

from .forms import FinanceReviewForm, PaymentForm
from .models import METHOD_LABELS, Reimbursement

Status = Expense.Status
Action = ExpenseAction.Type

# decision -> (history entry, new status)
DECISIONS = {
    "verify": (Action.VERIFIED, Status.VERIFIED),
    "reject": (Action.FINANCE_REJECTED, Status.REJECTED),
}


# =========================================================================
# Pages
# =========================================================================

@login_required
def verification_page(request):
    if not is_finance(request.user):
        return forbidden(request)
    return render(request, "finance/verification.html")


@login_required
def payments_page(request):
    if not is_finance(request.user):
        return forbidden(request)
    return render(request, "finance/payments.html")


# =========================================================================
# API
# =========================================================================

def check_finance(user):
    if not is_finance(user):
        raise PermissionDenied("You don't have permission to open this page.")


@require_GET
@api_login_required
def api_verification(request):
    """GET /api/finance/verification/?tab=queue|history"""
    user = request.user
    check_finance(user)
    tab = get_tab(request, {"queue", "history"}, "queue")
    others, params = finance_where(user)  # everyone's expenses except my own

    # Each tab: (WHERE condition, params, ORDER BY)
    tabs = {
        "queue": (others + " AND e.status = %s", [*params, Status.APPROVED], "e.updated_at ASC"),
        "history": (
            others + " AND EXISTS (SELECT 1 FROM expenses_expenseaction a"
                     "             WHERE a.expense_id = e.id AND a.actor_id = %s AND a.action IN (%s, %s))",
            [*params, user.pk, Action.VERIFIED, Action.FINANCE_REJECTED],
            "e.updated_at DESC",
        ),
    }
    where, where_params, order_by = tabs[tab]

    return JsonResponse({
        "tabs": [
            {"key": "queue", "label": "To verify", "count": Expense.count(*tabs["queue"][:2])},
            {"key": "history", "label": "Reviewed by me", "count": Expense.count(*tabs["history"][:2])},
        ],
        "active_tab": tab,
        "action_label": "Verify" if tab == "queue" else "View",
        "expenses": [expense_to_dict(e) for e in Expense.search(where, where_params, order_by)],
    })


@require_POST
@api_login_required
def api_verify(request, pk):
    """POST /api/finance/<pk>/verify/  decision=verify|reject, confirm_policy, comment"""
    user = request.user
    check_finance(user)
    Expense.get_or_404(pk, *finance_where(user))
    form = FinanceReviewForm(request.POST)
    if not form.is_valid():
        return form_errors(form)

    decision = form.cleaned_data["decision"]
    with transaction.atomic():
        expense = Expense.lock(pk)  # nobody else can change it until we are done
        if not can_verify(user, expense):
            raise PermissionDenied("This expense is not awaiting finance verification.")
        action, new_status = DECISIONS[decision]
        Expense.change_status(expense, user.pk, action, new_status, form.cleaned_data["comment"])

    if decision == "verify":
        text = f"Expense #{expense.id} verified and moved to payments."
    else:
        text = f"Expense #{expense.id} rejected for policy non-compliance."
    return success(request, text, reverse("finance_verification"))


@require_GET
@api_login_required
def api_payments(request):
    """GET /api/finance/payments/?tab=queue|paid"""
    user = request.user
    check_finance(user)
    tab = get_tab(request, {"queue", "paid"}, "queue")
    others, params = finance_where(user)  # everyone's expenses except my own

    # Each tab: (WHERE condition, params, ORDER BY)
    tabs = {
        "queue": (others + " AND e.status = %s", [*params, Status.VERIFIED], "e.updated_at ASC"),
        "paid": (others + " AND e.status = %s", [*params, Status.PAID], "e.updated_at DESC"),
    }
    where, where_params, order_by = tabs[tab]
    expenses = Expense.search(where, where_params, order_by)
    if tab == "paid":
        payments = Reimbursement.for_expenses([e.id for e in expenses])
        for e in expenses:
            e["reimbursement"] = payments.get(e.id)

    return JsonResponse({
        "tabs": [
            {"key": "queue", "label": "Ready to pay", "count": Expense.count(*tabs["queue"][:2])},
            {"key": "paid", "label": "Paid", "count": Expense.count(*tabs["paid"][:2])},
        ],
        "active_tab": tab,
        "action_label": "Pay" if tab == "queue" else "View",
        "show_payment": tab == "paid",
        "expenses": [expense_to_dict(e, with_payment=tab == "paid") for e in expenses],
    })


@require_POST
@api_login_required
def api_pay(request, pk):
    """POST /api/finance/<pk>/pay/  method, reference, amount, paid_on, notes"""
    user = request.user
    check_finance(user)
    expense = Expense.get_or_404(pk, *finance_where(user))
    form = PaymentForm(request.POST, expense=expense)
    if not form.is_valid():
        return form_errors(form)
    data = form.cleaned_data

    with transaction.atomic():
        expense = Expense.lock(pk)  # nobody else can change it until we are done
        if not can_pay(user, expense):
            raise PermissionDenied("This expense is not ready for payment.")
        Reimbursement.insert(expense.id, data["method"], data["reference"], data["amount"],
                             data["paid_on"], data["notes"], user.pk)
        note = f"{METHOD_LABELS[data['method']]} · Ref {data['reference']} · ₹{data['amount']:,.2f}"
        if data["notes"]:
            note += f"\n{data['notes']}"
        Expense.change_status(expense, user.pk, Action.PAID, Status.PAID, note)

    return success(request, f"Expense #{expense.id} marked as paid (₹{data['amount']:,.2f}).",
                   reverse("finance_payments"))
