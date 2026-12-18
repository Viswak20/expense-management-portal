"""Payment details recorded by finance when an expense is reimbursed, with their SQL queries."""
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from accounts.models import user_to_dict
from core.db import execute, fetch_all, fetch_one, placeholders


class Reimbursement(models.Model):
    class Method(models.TextChoices):
        BANK_TRANSFER = "bank_transfer", "Bank transfer (NEFT/IMPS/RTGS)"
        UPI = "upi", "UPI"
        CHEQUE = "cheque", "Cheque"
        PAYROLL = "payroll", "Added to payroll"
        CASH = "cash", "Cash"

    expense = models.OneToOneField(
        "expenses.Expense", on_delete=models.CASCADE, related_name="reimbursement"
    )
    method = models.CharField(max_length=20, choices=Method.choices)
    reference = models.CharField("Transaction reference", max_length=100)
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0.01)])
    paid_on = models.DateField()
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    # =====================================================================
    # SQL   (r = finance_reimbursement, ru / rp = the finance user who recorded it)
    # =====================================================================

    SELECT_SQL = """
        SELECT r.id, r.expense_id, r.method, r.reference, r.amount, r.paid_on, r.notes, r.recorded_at,
               r.recorded_by_id, ru.username AS recorded_by_username,
               ru.first_name AS recorded_by_first_name, ru.last_name AS recorded_by_last_name,
               rp.department AS recorded_by_department
        FROM finance_reimbursement r
        LEFT JOIN auth_user ru ON ru.id = r.recorded_by_id
        LEFT JOIN accounts_profile rp ON rp.user_id = r.recorded_by_id
    """

    @classmethod
    def for_expense(cls, expense_id):
        """The payment recorded for one expense, or None."""
        return fetch_one(f"{cls.SELECT_SQL} WHERE r.expense_id = %s", [expense_id])

    @classmethod
    def for_expenses(cls, expense_ids):
        """{expense_id: payment} for many expenses in one query."""
        if not expense_ids:
            return {}
        rows = fetch_all(
            f"{cls.SELECT_SQL} WHERE r.expense_id IN ({placeholders(expense_ids)})", expense_ids
        )
        return {row["expense_id"]: row for row in rows}

    @staticmethod
    def insert(expense_id, method, reference, amount, paid_on, notes, recorded_by_id):
        return execute(
            """
            INSERT INTO finance_reimbursement
                (expense_id, method, reference, amount, paid_on, notes, recorded_by_id, recorded_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, UTC_TIMESTAMP(6))
            """,
            [expense_id, method, reference, amount, paid_on, notes, recorded_by_id],
        )


# =========================================================================
# Rows -> JSON
# =========================================================================

METHOD_LABELS = dict(Reimbursement.Method.choices)


def payment_to_dict(payment):
    if payment is None:
        return None
    return {
        "method": payment["method"],
        "method_label": METHOD_LABELS.get(payment["method"], payment["method"]),
        "reference": payment["reference"],
        "amount": payment["amount"],
        "paid_on": payment["paid_on"],
        "notes": payment["notes"],
        "recorded_by": user_to_dict(payment, "recorded_by"),
        "recorded_at": payment["recorded_at"],
    }
