"""Bootstrap the first superadmin (there is no public way to create platform staff).

    python manage.py create_platform_staff you@example.com --role superadmin

The password is prompted for (or read from PLATFORM_STAFF_PASSWORD for automation). MFA is enrolled at first sign-in.
"""
import getpass
import os

from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import ValidationError

from apps.platform_admin import catalog, services


class Command(BaseCommand):
    help = "Create a platform staff account (superadmin, support_agent, billing, read_only_analytics)."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--role", choices=catalog.ROLES, default="superadmin")
        parser.add_argument("--first-name", default="")
        parser.add_argument("--last-name", default="")

    def handle(self, *args, email, role, first_name, last_name, **options):
        password = os.environ.get("PLATFORM_STAFF_PASSWORD") or getpass.getpass("Password: ")
        try:
            staff = services.create_staff(actor=None, email=email, password=password, role=role,
                                          first_name=first_name, last_name=last_name)
        except ValidationError as e:
            raise CommandError(str(e.detail))
        self.stdout.write(self.style.SUCCESS(f"Created {role} {staff.user.email}. They set up MFA at first sign-in."))
