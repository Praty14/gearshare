# FILE: accounts/views.py
# PURPOSE: Pages for accounts:
#   - register, sign in (with 'remember me'), sign out, continue as guest
#   - forgot password (email link) and change password
#   - edit profile, public profile page, unlink GitHub
#   - 'Sign-ins & sessions' security page: login history and active devices

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib.sessions.models import Session
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.models import Activity, Notification
from core.utils import log_activity, notify

from . import github
from .forms import LoginForm, ProfileForm, RegisterForm, UserForm
from .models import LoginRecord, UserSession


# Where to go after signing in/up: the ?next= page, but only if it's on our own site (prevents
# open-redirect attacks).
def _safe_next(request, fallback):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure()):
        return nxt
    return fallback


# Sign-up page. On success: create the user, sign them in straight away, log it, send a welcome
# notification.
def register(request):
    if request.user.is_authenticated:
        return redirect("gear:dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        # Tells the sign-in signal (accounts/signals.py) to record this as a new-account
        # sign-in.
        request._login_method = LoginRecord.Method.REGISTER
        login(request, user, backend="accounts.backends.UsernameOrEmailBackend")
        log_activity(user, Activity.Verb.SIGNED_UP, "Created a GearShare account", request=request)
        notify(
            user, "Welcome to GearShare",
            body="Add a photo to your profile, then list something you'd lend or browse what's nearby.",
            url="/accounts/profile/", kind=Notification.Kind.SYSTEM,
        )
        messages.success(request, f"Account created. Welcome, {user.first_name}.")
        return redirect(_safe_next(request, "gear:dashboard"))
    return render(request, "accounts/register.html", {"form": form, "github_enabled": github.is_configured()})


# Sign-in page, built on Django's own LoginView with our form (username OR email + 'keep me
# signed in').
class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        # "Remember me": persistent cookie for 30 days, otherwise ends when the browser closes.
        if form.cleaned_data.get("remember_me"):
            self.request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        else:
            self.request.session.set_expiry(0)
        response = super().form_valid(form)
        user = form.get_user()
        messages.success(self.request, f"Signed in. Good to see you, {user.first_name or user.username}.")
        return response

    # Tell the template whether to show the 'Continue with GitHub' button.
    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["github_enabled"] = github.is_configured()
        return ctx


# Sign out. POST only, so a link or image on another site can't sign you out.
@require_POST
def logout_view(request):
    from django.contrib.auth import logout
    logout(request)
    messages.info(request, "You've signed out.")
    return redirect("gear:home")


# Guest mode is just a flag in the session; saved items are kept in the session until they
# create an account.
def continue_as_guest(request):
    """Guest interface: browse and save items without an account."""
    request.session["guest"] = True
    request.session.setdefault("guest_saved", [])
    messages.info(request, "You're browsing as a guest. Create an account any time to borrow or lend.")
    return redirect(_safe_next(request, "gear:browse"))


# ----- Password reset ("Forgot password") -----------------------------------

# Forgot-password flow, using Django's secure built-in views with our templates:
# 1) enter your email -> 2) 'check your email' -> 3) open the link, set a new password -> 4)
# done.
# The link contains a signed token that only works once and expires after 3 hours
# (settings.PASSWORD_RESET_TIMEOUT). In development the email prints in the terminal.
class PasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/email/password_reset_email.txt"
    html_email_template_name = "accounts/email/password_reset_email.html"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


# Step 3. After the new password is saved we log it, notify the user and sign out every other
# device.
class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")
    form_class = SetPasswordForm

    def form_valid(self, form):
        response = super().form_valid(form)
        user = form.user
        log_activity(user, Activity.Verb.PASSWORD, "Reset password from an emailed link", request=self.request)
        notify(user, "Your password was reset", body="If you didn't do this, contact support right away.",
               url="/accounts/security/", kind=Notification.Kind.SECURITY)
        # End every other session for safety.
        _end_sessions(user)
        return response


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"


# Change password while signed in. update_session_auth_hash keeps THIS browser signed in; all
# other sessions are ended.
@login_required
def password_change(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        _end_sessions(user, keep=request.session.session_key)
        log_activity(user, Activity.Verb.PASSWORD, "Changed password", request=request)
        notify(user, "Password changed", body="Other devices were signed out.",
               url="/accounts/security/", kind=Notification.Kind.SECURITY)
        messages.success(request, "Password changed. Other devices have been signed out.")
        return redirect("accounts:security")
    return render(request, "accounts/password_change.html", {"form": form})


# ----- Profile ---------------------------------------------------------------

# Edit-profile page: two forms on one page (User fields + Profile fields). The prefixes 'u' and
# 'p' keep their field names apart.
@login_required
def profile(request):
    uform = UserForm(request.POST or None, instance=request.user, prefix="u")
    pform = ProfileForm(request.POST or None, request.FILES or None, instance=request.user.profile, prefix="p")
    if request.method == "POST":
        if request.POST.get("remove_avatar"):
            p = request.user.profile
            if p.avatar:
                p.avatar.delete(save=False)
            p.avatar = ""
            p.save()
            messages.success(request, "Profile photo removed.")
            return redirect("accounts:profile")
        if uform.is_valid() and pform.is_valid():
            uform.save()
            pform.save()
            what = "Updated profile photo and details" if "p-avatar" in request.FILES else "Updated profile details"
            log_activity(request.user, Activity.Verb.PROFILE, what, request=request)
            messages.success(request, "Profile saved.")
            return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {
        "uform": uform, "pform": pform, "github_enabled": github.is_configured(),
    })


# Remove the linked GitHub account, unless it's their only way to sign in (no password set).
@login_required
@require_POST
def github_unlink(request):
    p = request.user.profile
    if not request.user.has_usable_password():
        messages.error(request, "Set a password first, otherwise you'd have no way to sign in.")
        return redirect("accounts:profile")
    p.github_id = p.github_username = ""
    p.save(update_fields=["github_id", "github_username"])
    messages.success(request, "GitHub account unlinked.")
    return redirect("accounts:profile")


# Public page for a lender: their active listings and the reviews they've received.
def public_profile(request, username):
    from django.contrib.auth import get_user_model
    from gear.models import Item, Review
    user = get_object_or_404(get_user_model(), username=username, is_active=True)
    items = Item.objects.active().filter(owner=user).prefetch_related("images").select_related("category")
    reviews = Review.objects.filter(reviewee=user).select_related("reviewer", "item")[:12]
    return render(request, "accounts/public_profile.html", {"person": user, "items": items, "reviews": reviews})


# ----- Security: auth log + active sessions ---------------------------------

# Sign a user out everywhere (optionally except one session) by deleting their Django session
# rows and our UserSession rows. Returns how many were ended.
def _end_sessions(user, keep=None):
    qs = UserSession.objects.filter(user=user)
    if keep:
        qs = qs.exclude(session_key=keep)
    keys = list(qs.values_list("session_key", flat=True))
    Session.objects.filter(session_key__in=keys).delete()
    qs.delete()
    return len(keys)


# 'Sign-ins & sessions' page: last 40 sign-in attempts, active sessions, and counts of
# successful vs failed attempts.
@login_required
def security(request):
    records = LoginRecord.objects.filter(user=request.user)[:40]
    sessions = UserSession.objects.filter(user=request.user)
    stats = LoginRecord.objects.filter(user=request.user).values("success").annotate(n=Count("id"))
    stat = {("ok" if s["success"] else "failed"): s["n"] for s in stats}
    return render(request, "accounts/security.html", {
        "records": records, "sessions": sessions, "current_key": request.session.session_key,
        "stat": stat, "expires_at_close": request.session.get_expire_at_browser_close(),
        "session_expiry": request.session.get_expiry_date(),
    })


# Sign out one other device. The pk + user filter means you can only end your own sessions.
@login_required
@require_POST
def end_session(request, pk):
    us = get_object_or_404(UserSession, pk=pk, user=request.user)
    if us.session_key == request.session.session_key:
        messages.info(request, "That's this browser. Use Sign out instead.")
        return redirect("accounts:security")
    Session.objects.filter(session_key=us.session_key).delete()
    us.delete()
    messages.success(request, f"Signed out {us.device}.")
    return redirect("accounts:security")


# 'Sign out everywhere else' button.
@login_required
@require_POST
def end_other_sessions(request):
    n = _end_sessions(request.user, keep=request.session.session_key)
    messages.success(request, f"Signed out of {n} other session{'s' if n != 1 else ''}.")
    return redirect("accounts:security")
