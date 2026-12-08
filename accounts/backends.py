# FILE: accounts/backends.py
# PURPOSE: Custom authentication backend so the sign-in box accepts a username OR an email
# address. Enabled by AUTHENTICATION_BACKENDS in settings.py.

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class UsernameOrEmailBackend(ModelBackend):
    """Lets people sign in with either their username or their email."""

    # Called by Django's login process with what the user typed.
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        User = get_user_model()
        # Contains '@' -> treat it as an email, otherwise as a username. Both are
        # case-insensitive.
        lookup = {"email__iexact": username} if "@" in username else {"username__iexact": username}
        user = User.objects.filter(**lookup).order_by("id").first()
        # No such user: still hash the password so the response takes the same time. Otherwise
        # an attacker could tell which usernames exist by timing the reply.
        if user is None:
            User().set_password(password)  # equalise timing with a real check
            return None
        # Correct password and the account is active -> signed in.
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
