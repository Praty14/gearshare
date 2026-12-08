# FILE: accounts/apps.py
# PURPOSE: Registers the 'accounts' app with Django (users, profiles, sign-in, sessions).

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"

    # ready() runs once when Django starts. Importing signals here connects our signal handlers
    # (create a profile for every new user, log sign-ins / failed sign-ins).
    def ready(self):
        from . import signals  # noqa: F401
