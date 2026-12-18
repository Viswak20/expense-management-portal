"""Create demo accounts for each role so the workflow can be tried end to end.

Usage:  python manage.py seed_demo [--password YOUR_PASSWORD]
Existing users are left untouched (their passwords are not changed).
"""
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Profile

DEMO_USERS = [
    # username, first, last, role, department, manager username
    ("manager1", "Arjun", "Mehta", Profile.Role.MANAGER, "Sales", None),
    ("finance1", "Kavya", "Iyer", Profile.Role.FINANCE, "Finance", None),
    ("employee1", "Priya", "Sharma", Profile.Role.EMPLOYEE, "Sales", "manager1"),
    ("employee2", "Rahul", "Verma", Profile.Role.EMPLOYEE, "Sales", "manager1"),
]


class Command(BaseCommand):
    help = "Create demo employee, manager and finance accounts."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="Demo@12345", help="Password for newly created demo users")

    @transaction.atomic
    def handle(self, *args, password, **options):
        rows = []
        for username, first, last, role, department, manager_username in DEMO_USERS:
            user = Profile.find_user(username)
            created = user is None
            user_id = Profile.create_user(username, make_password(password), first, last) if created else user.id
            Profile.ensure_for(user_id)
            manager = Profile.find_user(manager_username) if manager_username else None
            Profile.update(user_id, role, department, manager.id if manager else None)
            rows.append((username, Profile.Role(role).label, "created" if created else "already existed"))

        self.stdout.write(self.style.SUCCESS("Demo accounts ready:"))
        for username, role, state in rows:
            self.stdout.write(f"  {username:<10} {role:<10} ({state})")
        self.stdout.write(f"Password for newly created accounts: {password}")
