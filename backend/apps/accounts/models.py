from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        CONTROL_ROOM_ADMIN = "CONTROL_ROOM_ADMIN", "Control-room admin"
        FIELD_OFFICER = "FIELD_OFFICER", "Field officer"
        DRIVER = "DRIVER", "Driver"

    role = models.CharField(max_length=32, choices=Role.choices, default=Role.FIELD_OFFICER)
