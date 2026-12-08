# FILE: core/context_processors.py
# PURPOSE: site() adds values that EVERY template needs (header, footer, banners), so
# individual views don't have to pass them. Registered in settings.TEMPLATES.

from django.conf import settings

from gear.models import Category


def site(request):
    # theme / cookie_consent  -> from cookies
    # nav_categories          -> the Browse menu
    # is_guest / guest_saved_count -> guest mode banner and the heart counter
    # dev_email               -> show a hint that reset emails print to the terminal
    ctx = {
        "theme": request.COOKIES.get("gs_theme", "light"),
        "cookie_consent": request.COOKIES.get("gs_cookie_consent"),
        "nav_categories": Category.objects.all(),
        "is_guest": (not request.user.is_authenticated) and request.session.get("guest", False),
        "guest_saved_count": len(request.session.get("guest_saved", [])) if not request.user.is_authenticated else 0,
        "github_repo_url": settings.GITHUB_REPO_URL,
        "dev_email": settings.EMAIL_BACKEND.endswith("console.EmailBackend"),
    }
    # Signed-in users also get the unread badge count and the newest notifications for the bell
    # dropdown.
    if request.user.is_authenticated:
        qs = request.user.notifications.all()
        ctx["unread_count"] = qs.filter(is_read=False).count()
        ctx["nav_notifications"] = qs.select_related("actor", "actor__profile")[:6]
    return ctx
