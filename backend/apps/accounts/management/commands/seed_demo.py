"""Create (or update) the demo users from .env.

    python manage.py seed_demo

- control-room user DEMO_CONTROL_USER (default "control"), password DEMO_CONTROL_PASSWORD; also a
  Django admin superuser;
- field officers "officer1" and "officer2" and driver "driver1", password DEMO_FIELD_PASSWORD
  (defaults to DEMO_CONTROL_PASSWORD), for the field app at /field.
Local/demo use only.
"""

import os

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User

FIELD_USERS = [
    # first/last name are shown on reports as "<role> · <name>", so they name the post, not a person
    ("officer1", User.Role.FIELD_OFFICER, "Melli", "outpost"),
    ("officer2", User.Role.FIELD_OFFICER, "Rangpo", "checkpost"),
    ("driver1", User.Role.DRIVER, "Siliguri", "depot"),
]


class Command(BaseCommand):
    help = "Create the demo users (control room, two field officers, one driver) from .env."

    def handle(self, *args, **opts):
        username = os.environ.get("DEMO_CONTROL_USER", "control")
        password = os.environ.get("DEMO_CONTROL_PASSWORD")
        if not password:
            raise CommandError("Set DEMO_CONTROL_PASSWORD in .env first")
        # The control room runs the Django admin too, so it gets full admin rights (a staff flag alone
        # opens the admin but shows "You don't have permission to view or edit anything").
        self._upsert(username, password, User.Role.CONTROL_ROOM_ADMIN, staff=True, superuser=True)
        field_password = os.environ.get("DEMO_FIELD_PASSWORD") or password
        for name, role, first, last in FIELD_USERS:
            self._upsert(name, field_password, role, first_name=first, last_name=last)

    def _upsert(self, username, password, role, staff=False, superuser=False, **names):
        user, created = User.objects.get_or_create(username=username, defaults={"role": role})
        user.role = role
        user.is_staff = staff or user.is_staff
        user.is_superuser = superuser or user.is_superuser
        for k, v in names.items():
            setattr(user, k, v)
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} {role.label.lower()} {username!r}"))
