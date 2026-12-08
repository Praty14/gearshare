# FILE: accounts/admin.py
# PURPOSE: Shows profiles, the authentication log and active sessions in the Django admin.

from django.contrib import admin

from .models import LoginRecord, Profile, UserSession


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "program", "github_username", "email_notifications")
    search_fields = ("user__username", "user__email", "github_username")


# The authentication log is read-only in the admin so nobody can alter the record.
@admin.register(LoginRecord)
class LoginRecordAdmin(admin.ModelAdmin):
    list_display = ("created", "username_attempted", "user", "success", "method", "ip_address", "device")
    list_filter = ("success", "method", "created")
    search_fields = ("username_attempted", "user__username", "ip_address")
    readonly_fields = [f.name for f in LoginRecord._meta.fields]


@admin.register(UserSession)
class UserSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "device", "ip_address", "remember_me", "created", "last_seen")
    search_fields = ("user__username", "ip_address")
