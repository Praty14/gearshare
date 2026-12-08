from django.contrib.contenttypes.models import ContentType

from .models import Activity, Notification


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def describe_agent(ua: str) -> str:
    """Turn a user-agent string into something like 'Chrome on Windows'."""
    ua = ua or ""
    browser = "Unknown browser"
    for needle, name in (
        ("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
        ("Chrome/", "Chrome"), ("Safari/", "Safari"),
    ):
        if needle in ua:
            browser = name
            break
    os_name = "unknown device"
    for needle, name in (
        ("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
        ("Windows", "Windows"), ("Mac OS X", "macOS"), ("Linux", "Linux"),
    ):
        if needle in ua:
            os_name = name
            break
    return f"{browser} on {os_name}"


def log_activity(user, verb, description, *, target=None, url="", request=None):
    if user is None or not user.is_authenticated:
        return None
    kwargs = {}
    if target is not None:
        kwargs["content_type"] = ContentType.objects.get_for_model(target)
        kwargs["object_id"] = target.pk
        if not url and hasattr(target, "get_absolute_url"):
            url = target.get_absolute_url()
    return Activity.objects.create(
        user=user, verb=verb, description=description[:255], url=url,
        ip_address=client_ip(request), **kwargs,
    )


def notify(recipient, title, *, body="", url="", kind=Notification.Kind.SYSTEM, actor=None):
    if recipient is None:
        return None
    return Notification.objects.create(
        recipient=recipient, actor=actor, kind=kind, title=title[:140], body=body[:300], url=url,
    )
