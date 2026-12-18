"""One-time move of data from the old single `appname` app into the new per-module apps.

Copies rows (keeping their IDs) from appname_* tables into accounts/expenses/finance tables,
then drops the old tables. On a fresh database (no appname tables) it only makes sure every
user has a profile.
"""
from django.conf import settings
from django.core.management.color import no_style
from django.db import migrations

LEGACY_TABLES = [
    # (old table, new table, columns) — parents before children
    ("appname_profile", "accounts_profile",
     ["id", "user_id", "role", "manager_id", "department"]),
    ("appname_expense", "expenses_expense",
     ["id", "employee_id", "amount", "category", "date", "description", "receipt", "status", "submitted_at", "updated_at"]),
    ("appname_expenseaction", "expenses_expenseaction",
     ["id", "expense_id", "actor_id", "action", "from_status", "to_status", "comment", "created_at"]),
    ("appname_reimbursement", "finance_reimbursement",
     ["id", "expense_id", "method", "reference", "amount", "paid_on", "notes", "recorded_by_id", "recorded_at"]),
]


def import_legacy(apps, schema_editor):
    connection = schema_editor.connection
    quote = schema_editor.quote_name
    existing = set(connection.introspection.table_names())

    with connection.cursor() as cursor:
        for old, new, columns in LEGACY_TABLES:
            if old in existing:
                cols = ", ".join(quote(c) for c in columns)
                cursor.execute(f"INSERT INTO {quote(new)} ({cols}) SELECT {cols} FROM {quote(old)}")
        for old, _, _ in reversed(LEGACY_TABLES):  # children first
            if old in existing:
                cursor.execute(f"DROP TABLE {quote(old)}")
        cursor.execute("DELETE FROM django_migrations WHERE app = %s", ["appname"])

        # Keep auto-increment counters ahead of the copied IDs (needed on PostgreSQL etc.)
        models = [
            apps.get_model("accounts", "Profile"),
            apps.get_model("expenses", "Expense"),
            apps.get_model("expenses", "ExpenseAction"),
            apps.get_model("finance", "Reimbursement"),
        ]
        for sql in connection.ops.sequence_reset_sql(no_style(), models):
            cursor.execute(sql)

        # Every user needs a profile
        cursor.execute(
            "INSERT INTO accounts_profile (user_id, role, department, manager_id) "
            "SELECT u.id, CASE WHEN u.is_superuser = 1 THEN 'admin' ELSE 'employee' END, '', NULL "
            "FROM auth_user u LEFT JOIN accounts_profile p ON p.user_id = u.id "
            "WHERE p.id IS NULL"
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("expenses", "0001_initial"),
        ("finance", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [migrations.RunPython(import_legacy, migrations.RunPython.noop)]
