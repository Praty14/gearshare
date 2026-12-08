from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from core.models import Activity, Notification
from core.utils import client_ip, describe_agent, log_activity, notify

from .models import LoginRecord, UserSession


def _ua(request):
    return (request.META.get("HTTP_USER_AGENT", "") if request else "")[:300]


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    method = getattr(request, "_login_method", LoginRecord.Method.PASSWORD)
    ip, ua = client_ip(request), _ua(request)
    seen_device_before = LoginRecord.objects.filter(user=user, success=True, user_agent=ua).exists()
    LoginRecord.objects.create(
        user=user, username_attempted=user.username, success=True, method=method, ip_address=ip, user_agent=ua,
    )

    # Track the session so it shows on the "Active sessions" page.
    if not request.session.session_key:
        request.session.save()
    UserSession.objects.update_or_create(
        session_key=request.session.session_key,
        defaults={
            "user": user, "ip_address": ip, "user_agent": ua,
            "remember_me": request.session.get_expire_at_browser_close() is False,
        },
    )
    request.session["_tracked"] = True

    # Merge anything a guest saved before signing in.
    from gear.views import merge_guest_saves
    merge_guest_saves(request, user)

    log_activity(user, Activity.Verb.SIGNED_IN, f"Signed in with {LoginRecord.Method(method).label.lower()}", request=request)
    if not seen_device_before and LoginRecord.objects.filter(user=user, success=True).count() > 1:
        notify(
            user, f"New sign-in from {describe_agent(ua)}",
            body=f"From IP {ip}. If this wasn't you, end that session and change your password.",
            url="/accounts/security/", kind=Notification.Kind.SECURITY,
        )


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is None:
        return
    if request.session.session_key:
        UserSession.objects.filter(session_key=request.session.session_key).delete()
    log_activity(user, Activity.Verb.SIGNED_OUT, "Signed out", request=request)


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    from django.contrib.auth import get_user_model
    attempted = (credentials or {}).get("username", "")[:150]
    User = get_user_model()
    lookup = {"email__iexact": attempted} if "@" in attempted else {"username__iexact": attempted}
    user = User.objects.filter(**lookup).first() if attempted else None
    LoginRecord.objects.create(
        user=user, username_attempted=attempted, success=False,
        ip_address=client_ip(request), user_agent=_ua(request),
    )
    if user:
        recent_fails = LoginRecord.objects.filter(user=user, success=False).order_by("-created")[:3]
        if len(recent_fails) == 3:
            notify(
                user, "Several failed sign-in attempts",
                body="Someone entered the wrong password 3 times. If it wasn't you, consider resetting your password.",
                url="/accounts/security/", kind=Notification.Kind.SECURITY,
            )
