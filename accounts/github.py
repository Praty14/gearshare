# FILE: accounts/github.py  ('Continue with GitHub')
# PURPOSE: GitHub sign-in using OAuth 2.0, written by hand with Python's standard library (no
# extra package).
# Needs GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET in .env; without them the button explains
# that it isn't set up.

"""
"Continue with GitHub" — a small, dependency-free OAuth 2.0 flow.

1. /accounts/github/login/    → redirect to GitHub with a random `state`
2. GitHub sends the person back to /accounts/github/callback/?code=…&state=…
3. We swap the code for a token, read their profile + verified email,
   then sign in the matching account (or create one).
"""
import json
import secrets
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.text import slugify

from core.models import Activity
from core.utils import log_activity

from .models import LoginRecord, Profile

# GitHub's OAuth endpoints.
AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
API = "https://api.github.com"


# True when the OAuth app keys are present in settings.
def is_configured():
    return bool(settings.GITHUB_CLIENT_ID and settings.GITHUB_CLIENT_SECRET)


# Tiny HTTP helper: POST (if data is given) or GET, send the token if we have one, return the
# JSON reply.
def _http_json(url, data=None, token=None):
    headers = {"Accept": "application/json", "User-Agent": "GearShare-Django"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


# STEP 1: send the user to GitHub's 'Authorize GearShare?' page.
def github_login(request):
    if not is_configured():
        messages.warning(
            request,
            "GitHub sign-in isn't set up on this server yet. Add GITHUB_CLIENT_ID and "
            "GITHUB_CLIENT_SECRET to your .env file (see README).",
        )
        return redirect("accounts:login")
    # 'state' is a random one-time value kept in the session. GitHub sends it back, and we
    # check it matches; this stops an attacker from forcing their own GitHub login onto your
    # browser (CSRF).
    state = secrets.token_urlsafe(24)
    request.session["github_state"] = state
    request.session["github_next"] = request.GET.get("next", "")
    request.session["github_link"] = request.user.is_authenticated
    # scope: we only ask to read the profile and email addresses.
    params = {
        "client_id": settings.GITHUB_CLIENT_ID,
        "redirect_uri": request.build_absolute_uri(reverse("accounts:github_callback")),
        "scope": "read:user user:email",
        "state": state,
        "allow_signup": "true",
    }
    return redirect(f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}")


# STEP 2: GitHub redirects back here with ?code=...&state=...
def github_callback(request):
    expected = request.session.pop("github_state", None)
    # Reject the request unless state matches what we stored (pop() also makes it single-use).
    if not expected or request.GET.get("state") != expected:
        messages.error(request, "GitHub sign-in expired or was tampered with. Try again.")
        return redirect("accounts:login")
    if "error" in request.GET:
        messages.info(request, "GitHub sign-in was cancelled.")
        return redirect("accounts:login")

    # STEP 3: swap the temporary code for an access token (server-to-server, using our client
    # secret), then read the user's profile and email addresses.
    try:
        token = _http_json(TOKEN_URL, {
            "client_id": settings.GITHUB_CLIENT_ID,
            "client_secret": settings.GITHUB_CLIENT_SECRET,
            "code": request.GET.get("code", ""),
            "redirect_uri": request.build_absolute_uri(reverse("accounts:github_callback")),
        }).get("access_token")
        if not token:
            raise ValueError("no token")
        gh_user = _http_json(f"{API}/user", token=token)
        emails = _http_json(f"{API}/user/emails", token=token)
    except Exception:
        messages.error(request, "We couldn't reach GitHub. Check your connection and try again.")
        return redirect("accounts:login")

    gh_id = str(gh_user["id"])
    gh_login = gh_user.get("login", "")
    # Only trust an email GitHub says is the account's primary AND verified.
    primary = next((e["email"] for e in emails if e.get("primary") and e.get("verified")), None)

    User = get_user_model()

    # Linking GitHub to an account that's already signed in.
    # CASE A: an already signed-in user clicked 'Link GitHub' on their profile page.
    if request.session.pop("github_link", False) and request.user.is_authenticated:
        if Profile.objects.filter(github_id=gh_id).exclude(user=request.user).exists():
            messages.error(request, f"GitHub account @{gh_login} is already linked to another GearShare user.")
        else:
            p = request.user.profile
            p.github_id, p.github_username = gh_id, gh_login
            p.save(update_fields=["github_id", "github_username"])
            log_activity(request.user, Activity.Verb.PROFILE, f"Linked GitHub account @{gh_login}", request=request)
            messages.success(request, f"Linked GitHub account @{gh_login}.")
        return redirect("accounts:profile")

    # CASE B: signing in. Find the user by linked GitHub id, otherwise by matching verified
    # email...
    profile = Profile.objects.filter(github_id=gh_id).select_related("user").first()
    user = profile.user if profile else None
    created = False
    if user is None and primary:
        user = User.objects.filter(email__iexact=primary).first()
    # ...otherwise create a new account. Username comes from the GitHub login, with a number
    # added if it's taken. No password is set: they sign in with GitHub.
    if user is None:
        base = slugify(gh_login)[:140] or "github-user"
        username, n = base, 2
        while User.objects.filter(username__iexact=username).exists():
            username, n = f"{base}{n}", n + 1
        name = (gh_user.get("name") or "").split(" ", 1)
        user = User.objects.create_user(
            username=username, email=primary or "",
            first_name=name[0] if name else "", last_name=name[1] if len(name) > 1 else "",
        )
        user.set_unusable_password()
        user.save()
        created = True
        log_activity(user, Activity.Verb.SIGNED_UP, "Created an account with GitHub", request=request)

    # Remember the GitHub id so next time we find them directly.
    p = user.profile
    if not p.github_id:
        p.github_id, p.github_username = gh_id, gh_login
        p.save(update_fields=["github_id", "github_username"])

    # STEP 4: sign them in (the signal records 'GitHub' as the method) and go to ?next= or the
    # dashboard.
    request._login_method = LoginRecord.Method.GITHUB
    login(request, user, backend="accounts.backends.UsernameOrEmailBackend")
    messages.success(request, f"Welcome{' to GearShare' if created else ' back'}, {user.first_name or user.username}.")
    nxt = request.session.pop("github_next", "")
    return redirect(nxt if nxt.startswith("/") else settings.LOGIN_REDIRECT_URL)
