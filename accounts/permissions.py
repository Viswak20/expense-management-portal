"""Who can see and do what, based on the user's role.

Roles: employee, manager, finance, admin (superusers are always admin).

The *_where() functions return the SQL condition for the expenses a user may see, as
(where, params). Add your own conditions with AND, for example:

    where, params = approval_where(user)
    Expense.search(where + " AND e.status = %s", params + ["pending"])
"""
from expenses.models import Expense

from .models import Profile

Role = Profile.Role


def get_role(user):
    """The user's role (read once per request and remembered on the user object)."""
    if not user.is_authenticated:
        return None
    if not hasattr(user, "_role"):
        user._role = Role.ADMIN if user.is_superuser else Profile.ensure_for(user.pk)
    return user._role


def role_label(user):
    role = get_role(user)
    return Role(role).label if role else ""


def is_admin(user):
    return get_role(user) == Role.ADMIN


def is_manager(user):
    return get_role(user) in (Role.MANAGER, Role.ADMIN)


def is_finance(user):
    return get_role(user) in (Role.FINANCE, Role.ADMIN)


def sees_everyone(user):
    return get_role(user) in (Role.FINANCE, Role.ADMIN)


# ----- Which expenses a user may see: (SQL condition, params) -----

def visible_where(user):
    """Expenses the user may view (detail pages and reports)."""
    if sees_everyone(user):
        return "1 = 1", []
    if get_role(user) == Role.MANAGER:
        return "(e.employee_id = %s OR p.manager_id = %s)", [user.pk, user.pk]
    return "e.employee_id = %s", [user.pk]


def approval_where(user):
    """Expenses the user approves as a manager (never their own)."""
    if is_admin(user):
        # Admins approve everyone, which covers employees with no manager
        return "e.employee_id <> %s", [user.pk]
    if get_role(user) == Role.MANAGER:
        return "e.employee_id <> %s AND p.manager_id = %s", [user.pk, user.pk]
    return "1 = 0", []


def finance_where(user):
    """Expenses the user handles as finance (never their own)."""
    if not is_finance(user):
        return "1 = 0", []
    return "e.employee_id <> %s", [user.pk]


# ----- What the user may do with one expense -----

def is_owner(user, expense):
    return expense.employee_id == user.pk


def manages(user, expense):
    if is_admin(user):
        return True
    return get_role(user) == Role.MANAGER and Profile.is_manager_of(user.pk, expense.employee_id)


def can_view(user, expense):
    return is_owner(user, expense) or sees_everyone(user) or manages(user, expense)


def can_approve(user, expense):
    return (
        expense.status == Expense.Status.PENDING
        and not is_owner(user, expense)
        and is_manager(user)
        and manages(user, expense)
    )


def can_verify(user, expense):
    return expense.status == Expense.Status.APPROVED and is_finance(user) and not is_owner(user, expense)


def can_pay(user, expense):
    return expense.status == Expense.Status.VERIFIED and is_finance(user) and not is_owner(user, expense)


def can_respond(user, expense):
    return expense.status == Expense.Status.INFO_REQUESTED and is_owner(user, expense)


# ----- Reports -----

def report_employees(user):
    """Employees the user can filter reports by (none for plain employees)."""
    if sees_everyone(user):
        return Profile.active_users()
    if get_role(user) == Role.MANAGER:
        return Profile.manager_and_team(user.pk)
    return []


def report_scope_label(user):
    if sees_everyone(user):
        return "All employees"
    if get_role(user) == Role.MANAGER:
        return "You and your team"
    return "Your expenses"
