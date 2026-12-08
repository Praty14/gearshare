# FILE: core/apps.py
# PURPOSE: Registers the 'core' app with Django (shared features used by the other apps).

from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"
