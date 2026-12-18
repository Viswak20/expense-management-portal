"""Create a login with a role, using raw SQL (replaces Django's createsuperuser, which uses the ORM).

Usage:
    python manage.py adduser USERNAME --role admin|manager|finance|employee
                             [--first-name NAME] [--last-name NAME] [--department DEPT]
                             [--manager MANAGER_USERNAME] [--password PASSWORD]

Without --password it asks for one. Running it again for an existing user updates the
role, department and manager, and sets the new password if one is given.
"""
import getpass

from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import Profile


class Command(BaseCommand):
    help = "Create (or update) a login with a role: admin, manager, finance or employee."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--role", choices=Profile.Role.values, required=True)
        parser.add_argument("--first-name", default="")
        parser.add_argument("--last-name", default="")
        parser.add_argument("--department", default="")
        parser.add_argument("--manager", help="Username of the manager who approves this user's expenses")
        parser.add_argument("--password", help="Leave out to be asked for it")

    @transaction.atomic
    def handle(self, *args, username, role, first_name, last_name, department, manager, password, **options):
        manager_id = None
        if manager:
            row = Profile.find_user(manager)
            if row is None:
                raise CommandError(f"Manager '{manager}' does not exist.")
            manager_id = row.id

        existing = Profile.find_user(username)
        if existing is None and password is None:
            password = self.ask_password()
        if password is not None:
            try:
                validate_password(password)
            except ValidationError as exc:
                raise CommandError(" ".join(exc.messages)) from None

        if existing is None:
            user_id = Profile.create_user(username, make_password(password), first_name, last_name)
            state = "created"
        else:
            user_id = existing.id
            if password is not None:
                Profile.set_password(user_id, password)
            state = "updated"

        Profile.ensure_for(user_id)
        Profile.update(user_id, role, department, manager_id)
        self.stdout.write(self.style.SUCCESS(f"{username} {state} as {Profile.Role(role).label}."))

    @staticmethod
    def ask_password():
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Password (again): "):
            raise CommandError("Passwords don't match.")
        return password
