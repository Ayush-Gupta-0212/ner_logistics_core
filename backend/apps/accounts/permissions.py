from rest_framework.permissions import BasePermission

from .models import User


class IsControlRoom(BasePermission):
    """Control-room admins (or superusers) only: status changes, scenario controls."""

    message = "Only control-room users can do this."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and (user.is_superuser or user.role == User.Role.CONTROL_ROOM_ADMIN))
