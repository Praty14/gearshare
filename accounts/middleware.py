# FILE: accounts/middleware.py
# PURPOSE: Runs on every request for signed-in users to keep the 'Active sessions' list
# accurate.

from datetime import timedelta

from django.contrib.auth import logout
from django.utils import timezone

from .models import UserSession


class UserSessionMiddleware:
    """
    Keeps UserSession rows in step with the browser's session cookie:
    - refreshes `last_seen` (at most once a minute, to keep writes cheap)
    - signs the browser out if that session was ended from another device
    """

    def __init__(self, get_response):
        self.get_response = get_response

    # Look up this browser's session in our UserSession table.
    def __call__(self, request):
        user = getattr(request, "user", None)
        key = request.session.session_key
        if user is not None and user.is_authenticated and key:
            us = UserSession.objects.filter(session_key=key).first()
            if us is None and request.session.get("_tracked"):
                # The row was deleted from "Active sessions" elsewhere — honour it.
                logout(request)
            # Update 'last seen', but at most once a minute so we don't write to the database
            # on every page view.
            elif us is not None and timezone.now() - us.last_seen > timedelta(minutes=1):
                UserSession.objects.filter(pk=us.pk).update(last_seen=timezone.now())
        return self.get_response(request)
