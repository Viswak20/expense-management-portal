"""Expense claims and their audit trail, with every SQL query that reads or writes them.

The fields below define the tables (Django migrations create them). The queries are
plain MySQL written out in full in the methods; values are always passed as %s
parameters, never put into the SQL text.

Expense queries use the same table aliases everywhere:
    e = expenses_expense   u = auth_user (the employee)   p = accounts_profile (the employee's)
so a caller can pass a WHERE condition such as "e.status = %s AND p.manager_id = %s".
"""
import os

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.http import Http404

from accounts.models import user_to_dict
from core.db import execute, fetch_all, fetch_one, fetch_value, placeholders
from finance.models import payment_to_dict

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


class Expense(models.Model):
    class Category(models.TextChoices):
        TRAVEL = "travel", "Travel"
        FOOD = "food", "Food & Meals"
        ACCOMMODATION = "accommodation", "Accommodation"
        OFFICE_SUPPLIES = "office_supplies", "Office Supplies"
        TRAINING = "training", "Training"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending Approval"
        INFO_REQUESTED = "info_requested", "Info Requested"
        APPROVED = "approved", "Manager Approved"
        VERIFIED = "verified", "Finance Verified"
        PAID = "paid", "Paid"
        REJECTED = "rejected", "Rejected"

    # Statuses where the claim is still moving through the workflow
    IN_PROGRESS = (Status.PENDING, Status.INFO_REQUESTED, Status.APPROVED, Status.VERIFIED)

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="expenses"
    )
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(0.01)]
    )
    category = models.CharField(max_length=30, choices=Category.choices)
    date = models.DateField()
    description = models.TextField()
    receipt = models.FileField(
        upload_to="receipts/%Y/%m/",
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at"]

    # =====================================================================
    # SQL: reading expenses
    # =====================================================================

    # The tables every expense query reads from (see the aliases in the module docstring)
    FROM_SQL = """
        FROM expenses_expense e
        JOIN auth_user u ON u.id = e.employee_id
        LEFT JOIN accounts_profile p ON p.user_id = e.employee_id
    """
    SELECT_SQL = """
        SELECT e.id, e.employee_id, e.amount, e.category, e.`date`, e.description, e.receipt,
               e.status, e.submitted_at, e.updated_at,
               u.username AS employee_username, u.first_name AS employee_first_name,
               u.last_name AS employee_last_name, p.department AS employee_department
    """ + FROM_SQL

    @classmethod
    def search(cls, where="1 = 1", params=(), order_by="e.submitted_at DESC", limit=None):
        """Expenses matching a WHERE condition, newest first unless order_by says otherwise.

        Example: Expense.search("e.employee_id = %s AND e.status = %s", [user_id, "paid"])
        """
        sql = f"{cls.SELECT_SQL} WHERE {where} ORDER BY {order_by}, e.id DESC"
        params = list(params)
        if limit:
            sql += " LIMIT %s"
            params.append(limit)
        return fetch_all(sql, params)

    @classmethod
    def count(cls, where="1 = 1", params=()):
        """How many expenses match a WHERE condition."""
        return fetch_value(f"SELECT COUNT(*) {cls.FROM_SQL} WHERE {where}", params)

    @classmethod
    def get(cls, pk, where="1 = 1", params=()):
        """One expense by id (optionally only if it also matches a WHERE condition), or None."""
        return fetch_one(f"{cls.SELECT_SQL} WHERE e.id = %s AND ({where})", [pk, *params])

    @classmethod
    def get_or_404(cls, pk, where="1 = 1", params=()):
        expense = cls.get(pk, where, params)
        if expense is None:
            raise Http404("Expense not found")
        return expense

    @classmethod
    def lock(cls, pk):
        """Lock the expense row until the transaction ends (so two people can't act on it at
        once), then return it fresh."""
        fetch_value("SELECT id FROM expenses_expense WHERE id = %s FOR UPDATE", [pk])
        return cls.get_or_404(pk)

    @classmethod
    def summary_for(cls, employee_id):
        """Totals for the My Expenses page: amount and count overall, per status, in progress."""
        S = cls.Status
        in_progress = placeholders(cls.IN_PROGRESS)
        row = fetch_one(
            f"""
            SELECT SUM(e.amount) AS total,
                   COUNT(*)      AS count,
                   SUM(CASE WHEN e.status = %s THEN e.amount END)   AS pending_amount,
                   COUNT(CASE WHEN e.status = %s THEN 1 END)        AS pending_count,
                   SUM(CASE WHEN e.status = %s THEN e.amount END)   AS info_requested_amount,
                   COUNT(CASE WHEN e.status = %s THEN 1 END)        AS info_requested_count,
                   SUM(CASE WHEN e.status = %s THEN e.amount END)   AS approved_amount,
                   COUNT(CASE WHEN e.status = %s THEN 1 END)        AS approved_count,
                   SUM(CASE WHEN e.status = %s THEN e.amount END)   AS verified_amount,
                   COUNT(CASE WHEN e.status = %s THEN 1 END)        AS verified_count,
                   SUM(CASE WHEN e.status = %s THEN e.amount END)   AS paid_amount,
                   COUNT(CASE WHEN e.status = %s THEN 1 END)        AS paid_count,
                   SUM(CASE WHEN e.status = %s THEN e.amount END)   AS rejected_amount,
                   COUNT(CASE WHEN e.status = %s THEN 1 END)        AS rejected_count,
                   SUM(CASE WHEN e.status IN ({in_progress}) THEN e.amount END) AS in_progress_amount,
                   COUNT(CASE WHEN e.status IN ({in_progress}) THEN 1 END)      AS in_progress_count
            FROM expenses_expense e
            WHERE e.employee_id = %s
            """,
            [S.PENDING, S.PENDING, S.INFO_REQUESTED, S.INFO_REQUESTED, S.APPROVED, S.APPROVED,
             S.VERIFIED, S.VERIFIED, S.PAID, S.PAID, S.REJECTED, S.REJECTED,
             *cls.IN_PROGRESS, *cls.IN_PROGRESS, employee_id],
        )
        return {key: value or 0 for key, value in row.items()}

    @classmethod
    def find_duplicate(cls, expense):
        """Id of another non-rejected claim by the same employee with the same amount, date
        and category, or None."""
        return fetch_value(
            """
            SELECT id FROM expenses_expense
            WHERE employee_id = %s AND amount = %s AND `date` = %s AND category = %s
              AND id <> %s AND status <> %s
            ORDER BY submitted_at DESC
            LIMIT 1
            """,
            [expense.employee_id, expense.amount, expense.date, expense.category,
             expense.id, cls.Status.REJECTED],
        )

    # =====================================================================
    # SQL: writing expenses
    # =====================================================================

    @classmethod
    def insert(cls, employee_id, amount, category, date, description, receipt):
        """Save a new claim (status: pending). Returns its id."""
        return execute(
            """
            INSERT INTO expenses_expense
                (employee_id, amount, category, `date`, description, receipt, status, submitted_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))
            """,
            [employee_id, amount, category, date, description, receipt, cls.Status.PENDING],
        )

    @staticmethod
    def update_details(pk, amount, category, date, description, receipt=None):
        """Edit the claim details. The receipt is replaced only when a new file name is given."""
        execute(
            """
            UPDATE expenses_expense
            SET amount = %s, category = %s, `date` = %s, description = %s,
                receipt = COALESCE(%s, receipt), updated_at = UTC_TIMESTAMP(6)
            WHERE id = %s
            """,
            [amount, category, date, description, receipt, pk],
        )

    @staticmethod
    def set_status(pk, status):
        execute(
            "UPDATE expenses_expense SET status = %s, updated_at = UTC_TIMESTAMP(6) WHERE id = %s",
            [status, pk],
        )

    @classmethod
    def change_status(cls, expense, user_id, action, to_status, comment=""):
        """Move the expense to a new status and record who did it in its history."""
        cls.set_status(expense.id, to_status)
        ExpenseAction.insert(expense.id, user_id, action, expense.status, to_status, comment.strip())
        expense["status"] = to_status

    # =====================================================================
    # SQL: reports (all take the same WHERE condition, so every chart shows the same expenses)
    # =====================================================================

    @classmethod
    def report_totals(cls, where, params):
        """Total, average, paid, in-pipeline and rejected amounts and counts."""
        S = cls.Status
        in_progress = placeholders(cls.IN_PROGRESS)
        row = fetch_one(
            f"""
            SELECT SUM(e.amount)            AS total,
                   COUNT(*)                 AS count,
                   ROUND(AVG(e.amount), 2)  AS average,
                   SUM(CASE WHEN e.status = %s THEN e.amount END)                AS paid,
                   COUNT(CASE WHEN e.status = %s THEN 1 END)                     AS paid_count,
                   SUM(CASE WHEN e.status IN ({in_progress}) THEN e.amount END)  AS pipeline,
                   COUNT(CASE WHEN e.status IN ({in_progress}) THEN 1 END)       AS pipeline_count,
                   SUM(CASE WHEN e.status = %s THEN e.amount END)                AS rejected,
                   COUNT(CASE WHEN e.status = %s THEN 1 END)                     AS rejected_count
            {cls.FROM_SQL}
            WHERE {where}
            """,
            [S.PAID, S.PAID, *cls.IN_PROGRESS, *cls.IN_PROGRESS, S.REJECTED, S.REJECTED, *params],
        )
        return {key: value or 0 for key, value in row.items()}

    @classmethod
    def report_by_month(cls, where, params, start, end):
        """Amount and count per calendar month, for expense dates in [start, end)."""
        return fetch_all(
            f"""
            SELECT CAST(DATE_FORMAT(e.`date`, '%%Y-%%m-01') AS DATE) AS month_start,
                   SUM(e.amount) AS total,
                   COUNT(*)      AS count
            {cls.FROM_SQL}
            WHERE ({where}) AND e.`date` >= %s AND e.`date` < %s
            GROUP BY month_start
            """,
            [*params, start, end],
        )

    @classmethod
    def report_by_category(cls, where, params):
        return fetch_all(
            f"""
            SELECT e.category, SUM(e.amount) AS total, COUNT(*) AS count
            {cls.FROM_SQL}
            WHERE {where}
            GROUP BY e.category
            ORDER BY total DESC
            """,
            params,
        )

    @classmethod
    def report_by_status(cls, where, params):
        return fetch_all(
            f"""
            SELECT e.status, SUM(e.amount) AS total, COUNT(*) AS count
            {cls.FROM_SQL}
            WHERE {where}
            GROUP BY e.status
            """,
            params,
        )

    @classmethod
    def report_by_employee(cls, where, params, limit=10):
        """Top claimants by amount claimed."""
        return fetch_all(
            f"""
            SELECT e.employee_id, u.username, u.first_name, u.last_name, p.department,
                   SUM(e.amount) AS total,
                   COUNT(*)      AS count,
                   SUM(CASE WHEN e.status = %s THEN e.amount END) AS paid
            {cls.FROM_SQL}
            WHERE {where}
            GROUP BY e.employee_id, u.username, u.first_name, u.last_name, p.department
            ORDER BY total DESC
            LIMIT %s
            """,
            [cls.Status.PAID, *params, limit],
        )

    @classmethod
    def report_export(cls, where, params):
        """Every matching expense with its payment details, for the CSV export."""
        return fetch_all(
            f"""
            SELECT e.id, e.category, e.`date`, e.amount, e.status, e.submitted_at, e.description,
                   u.username AS employee_username, u.first_name AS employee_first_name,
                   u.last_name AS employee_last_name, p.department AS employee_department,
                   r.paid_on, r.method, r.reference
            {cls.FROM_SQL}
            LEFT JOIN finance_reimbursement r ON r.expense_id = e.id
            WHERE {where}
            ORDER BY e.submitted_at DESC, e.id DESC
            """,
            params,
        )


class ExpenseAction(models.Model):
    """One workflow step taken on an expense (who, what, when, comment)."""

    class Type(models.TextChoices):
        APPROVED = "approved", "Approved by manager"
        REJECTED = "rejected", "Rejected by manager"
        INFO_REQUESTED = "info_requested", "Requested more information"
        RESUBMITTED = "resubmitted", "Responded and resubmitted"
        VERIFIED = "verified", "Verified by finance"
        FINANCE_REJECTED = "finance_rejected", "Rejected by finance"
        PAID = "paid", "Reimbursed"

    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="actions")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    action = models.CharField(max_length=30, choices=Type.choices)
    from_status = models.CharField(max_length=20)
    to_status = models.CharField(max_length=20)
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    # =====================================================================
    # SQL   (a = expenses_expenseaction, au / ap = the actor's user and profile)
    # =====================================================================

    SELECT_SQL = """
        SELECT a.id, a.expense_id, a.action, a.from_status, a.to_status, a.comment, a.created_at,
               a.actor_id, au.username AS actor_username, au.first_name AS actor_first_name,
               au.last_name AS actor_last_name, ap.department AS actor_department
        FROM expenses_expenseaction a
        LEFT JOIN auth_user au ON au.id = a.actor_id
        LEFT JOIN accounts_profile ap ON ap.user_id = a.actor_id
    """

    @classmethod
    def for_expense(cls, expense_id):
        """The expense's history, oldest first."""
        return fetch_all(f"{cls.SELECT_SQL} WHERE a.expense_id = %s ORDER BY a.created_at, a.id", [expense_id])

    @classmethod
    def latest(cls, expense_id, action=None, to_status=None):
        """The most recent step on the expense (optionally of one type / into one status), or None."""
        sql = f"{cls.SELECT_SQL} WHERE a.expense_id = %s"
        params = [expense_id]
        if action:
            sql += " AND a.action = %s"
            params.append(action)
        if to_status:
            sql += " AND a.to_status = %s"
            params.append(to_status)
        return fetch_one(sql + " ORDER BY a.created_at DESC, a.id DESC LIMIT 1", params)

    @classmethod
    def approved_by_someone_else(cls, expense_id, employee_id):
        """True if a manager other than the claimant approved the expense."""
        return fetch_value(
            """
            SELECT 1 FROM expenses_expenseaction
            WHERE expense_id = %s AND action = %s AND (actor_id IS NULL OR actor_id <> %s)
            LIMIT 1
            """,
            [expense_id, cls.Type.APPROVED, employee_id],
        ) is not None

    @staticmethod
    def insert(expense_id, actor_id, action, from_status, to_status, comment):
        return execute(
            """
            INSERT INTO expenses_expenseaction
                (expense_id, actor_id, action, from_status, to_status, comment, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, UTC_TIMESTAMP(6))
            """,
            [expense_id, actor_id, action, from_status, to_status, comment],
        )


# =========================================================================
# Rows -> JSON for the pages
# =========================================================================

CATEGORY_LABELS = dict(Expense.Category.choices)
STATUS_LABELS = dict(Expense.Status.choices)
ACTION_LABELS = dict(ExpenseAction.Type.choices)
# Colour of each step in the activity list
ACTION_TONES = {
    "approved": "done", "verified": "done", "paid": "done",
    "rejected": "failed", "finance_rejected": "failed",
    "info_requested": "attention", "resubmitted": "current",
}


def receipt_filename(expense):
    return os.path.basename(expense["receipt"] or "")


def expense_to_dict(expense, with_payment=False):
    receipt = expense["receipt"]
    data = {
        "id": expense["id"],
        "amount": expense["amount"],
        "category": expense["category"],
        "category_label": CATEGORY_LABELS.get(expense["category"], expense["category"]),
        "date": expense["date"],
        "description": expense["description"],
        "status": expense["status"],
        "status_label": STATUS_LABELS.get(expense["status"], expense["status"]),
        "submitted_at": expense["submitted_at"],
        "updated_at": expense["updated_at"],
        "employee": user_to_dict(expense, "employee"),
        "receipt_url": default_storage.url(receipt) if receipt else None,
        "receipt_name": receipt_filename(expense),
        "receipt_is_image": os.path.splitext(receipt or "")[1].lower() in IMAGE_EXTENSIONS,
    }
    if with_payment:
        data["payment"] = payment_to_dict(expense.get("reimbursement"))
    return data


def action_to_dict(action):
    if action is None:
        return None
    return {
        "id": action["id"],
        "action": action["action"],
        "label": ACTION_LABELS.get(action["action"], action["action"]),
        "tone": ACTION_TONES.get(action["action"], "current"),
        "comment": action["comment"],
        "created_at": action["created_at"],
        "actor": user_to_dict(action, "actor"),
    }
