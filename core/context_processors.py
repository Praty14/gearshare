from django.conf import settings

from gear.models import Category


def site(request):
    ctx = {
        "theme": request.COOKIES.get("gs_theme", "light"),
        "cookie_consent": request.COOKIES.get("gs_cookie_consent"),
        "nav_categories": Category.objects.all(),
        "is_guest": (not request.user.is_authenticated) and request.session.get("guest", False),
        "guest_saved_count": len(request.session.get("guest_saved", [])) if not request.user.is_authenticated else 0,
        "github_repo_url": settings.GITHUB_REPO_URL,
        "dev_email": settings.EMAIL_BACKEND.endswith("console.EmailBackend"),
    }
    if request.user.is_authenticated:
        qs = request.user.notifications.all()
        ctx["unread_count"] = qs.filter(is_read=False).count()
        ctx["nav_notifications"] = qs.select_related("actor", "actor__profile")[:6]
    return ctx
