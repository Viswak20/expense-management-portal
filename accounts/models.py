"""Employee profile (role and reporting manager), the SQL queries for users and profiles,
and the login backend. Nothing here uses the Django ORM: every query is raw SQL."""
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models

from core.db import execute, fetch_all, fetch_one, fetch_value


class Profile(models.Model):
    class Role(models.TextChoices):
        EMPLOYEE = "employee", "Employee"
        MANAGER = "manager", "Manager"
        FINANCE = "finance", "Finance"
        ADMIN = "admin", "Administrator"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.EMPLOYEE)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_reports",
        help_text="Approves this employee's expenses. If empty, administrators approve them.",
    )
    department = models.CharField(max_length=100, blank=True)

    # =====================================================================
    # SQL: profiles (accounts_profile)
    # =====================================================================

    @staticmethod
    def role_of(user_id):
        """The user's role, or None if they have no profile yet."""
        return fetch_value("SELECT role FROM accounts_profile WHERE user_id = %s", [user_id])

    @classmethod
    def ensure_for(cls, user_id, role=Role.EMPLOYEE):
        """Create the user's profile if it is missing. Returns the user's role."""
        existing = cls.role_of(user_id)
        if existing is not None:
            return existing
        execute(
            """
            INSERT INTO accounts_profile (user_id, role, department, manager_id)
            VALUES (%s, %s, '', NULL)
            ON DUPLICATE KEY UPDATE user_id = user_id
            """,
            [user_id, role],
        )
        return cls.role_of(user_id)

    @staticmethod
    def update(user_id, role, department, manager_id):
        execute(
            "UPDATE accounts_profile SET role = %s, department = %s, manager_id = %s WHERE user_id = %s",
            [role, department, manager_id, user_id],
        )

    @staticmethod
    def is_manager_of(manager_id, employee_id):
        """True if manager_id is the employee's reporting manager."""
        return fetch_value(
            "SELECT 1 FROM accounts_profile WHERE user_id = %s AND manager_id = %s LIMIT 1",
            [employee_id, manager_id],
        ) is not None

    # =====================================================================
    # SQL: users (auth_user)
    # =====================================================================

    @staticmethod
    def active_users():
        return fetch_all(
            """
            SELECT id, username, first_name, last_name
            FROM auth_user
            WHERE is_active = 1
            ORDER BY first_name, username
            """
        )

    @staticmethod
    def manager_and_team(manager_id):
        """The manager plus everyone who reports to them."""
        return fetch_all(
            """
            SELECT u.id, u.username, u.first_name, u.last_name
            FROM auth_user u
            LEFT JOIN accounts_profile p ON p.user_id = u.id
            WHERE u.id = %s OR p.manager_id = %s
            ORDER BY u.first_name, u.username
            """,
            [manager_id, manager_id],
        )

    @staticmethod
    def find_user(username):
        return fetch_one("SELECT id, username FROM auth_user WHERE username = %s", [username])

    @staticmethod
    def create_user(username, password_hash, first_name="", last_name=""):
        """Insert a login (password must already be hashed). Returns the new user's id."""
        return execute(
            """
            INSERT INTO auth_user
                (password, last_login, is_superuser, username, first_name, last_name,
                 email, is_staff, is_active, date_joined)
            VALUES (%s, NULL, 0, %s, %s, %s, '', 0, 1, UTC_TIMESTAMP(6))
            """,
            [password_hash, username, first_name, last_name],
        )

    # Every column of auth_user, for building the request.user object
    USER_COLUMNS = """
        id, username, password, first_name, last_name, email,
        is_active, is_staff, is_superuser, last_login, date_joined
    """

    @classmethod
    def user_by_username(cls, username):
        return fetch_one(f"SELECT {cls.USER_COLUMNS} FROM auth_user WHERE username = %s", [username])

    @classmethod
    def user_by_id(cls, user_id):
        return fetch_one(f"SELECT {cls.USER_COLUMNS} FROM auth_user WHERE id = %s", [user_id])

    @staticmethod
    def set_password(user_id, raw_password):
        execute("UPDATE auth_user SET password = %s WHERE id = %s", [make_password(raw_password), user_id])

    @staticmethod
    def set_last_login(user_id):
        execute("UPDATE auth_user SET last_login = UTC_TIMESTAMP(6) WHERE id = %s", [user_id])


# =========================================================================
# Login without the ORM
# =========================================================================

def user_from_row(row):
    """Build the request.user object from an auth_user row. Creating the object in memory
    runs no query; the app never calls .save() on it."""
    from django.contrib.auth.models import User

    return User(
        id=row["id"], username=row["username"], password=row["password"],
        first_name=row["first_name"], last_name=row["last_name"], email=row["email"],
        is_active=bool(row["is_active"]), is_staff=bool(row["is_staff"]),
        is_superuser=bool(row["is_superuser"]),
        last_login=row["last_login"], date_joined=row["date_joined"],
    )


class SqlAuthBackend:
    """Login backend (settings.AUTHENTICATION_BACKENDS) using raw SQL instead of the ORM.

    authenticate(): checks the username and password at sign-in.
    get_user():     loads request.user on every request from the id stored in the session.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or password is None:
            return None
        row = Profile.user_by_username(username)
        if row is None:
            make_password(password)  # same work as a real check, so timing doesn't reveal valid usernames
            return None
        # check_password also upgrades old password hashes; save the new hash with SQL
        if not check_password(password, row["password"], setter=lambda raw: Profile.set_password(row["id"], raw)):
            return None
        if not row["is_active"]:
            return None
        return user_from_row(row)

    def get_user(self, user_id):
        row = Profile.user_by_id(user_id)
        if row is None or not row["is_active"]:
            return None
        return user_from_row(row)


# =========================================================================
# Rows -> JSON. Queries join users in under a prefix (employee_first_name, actor_username...)
# =========================================================================

def full_name(row, prefix):
    """'First Last', or the username when no name is set."""
    name = f"{row[f'{prefix}_first_name']} {row[f'{prefix}_last_name']}".strip()
    return name or row[f"{prefix}_username"]


def user_to_dict(row, prefix):
    if row.get(f"{prefix}_id") is None:
        return None
    name = full_name(row, prefix)
    return {
        "id": row[f"{prefix}_id"],
        "username": row[f"{prefix}_username"],
        "name": name,
        "initial": name[:1].upper(),
        "department": row.get(f"{prefix}_department") or "",
    }
