from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class NERUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "is_staff", "is_active")
    list_filter = ("role", "is_staff", "is_active")
    fieldsets = UserAdmin.fieldsets + (("Platform role", {"fields": ("role",)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Platform role", {"fields": ("role",)}),)
