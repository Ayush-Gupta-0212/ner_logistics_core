"""Create (or update) the demo control-room user from .env.

    python manage.py seed_demo

Username DEMO_CONTROL_USER (default "control"), password DEMO_CONTROL_PASSWORD. Local/demo use only.
"""

import os

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Create the demo control-room user from DEMO_CONTROL_USER / DEMO_CONTROL_PASSWORD in .env."

    def handle(self, *args, **opts):
        username = os.environ.get("DEMO_CONTROL_USER", "control")
        password = os.environ.get("DEMO_CONTROL_PASSWORD")
        if not password:
            raise CommandError("Set DEMO_CONTROL_PASSWORD in .env first")
        user, created = User.objects.get_or_create(username=username, defaults={"role": User.Role.CONTROL_ROOM_ADMIN})
        user.role = User.Role.CONTROL_ROOM_ADMIN
        user.is_staff = True
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} control-room user {username!r}"))
