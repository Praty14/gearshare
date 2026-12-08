from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.timesince import timesince
from django.views.decorators.http import require_POST

from .models import Activity, Notification

ONE_YEAR = 60 * 60 * 24 * 365


def _back(request, fallback="/"):
    nxt = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure()):
        return nxt
    return fallback


# ----- Notifications ---------------------------------------------------------

@login_required
def notifications(request):
    qs = request.user.notifications.select_related("actor", "actor__profile")
    show = request.GET.get("show", "all")
    if show == "unread":
        qs = qs.filter(is_read=False)
    kind = request.GET.get("kind", "")
    if kind:
        qs = qs.filter(kind=kind)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "core/notifications.html", {
        "page": page, "show": show, "kind": kind, "kinds": Notification.Kind.choices,
        "kind_label": dict(Notification.Kind.choices).get(kind, "All types"),
    })


@login_required
def notification_open(request, pk):
    n = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not n.is_read:
        n.is_read = True
        n.save(update_fields=["is_read"])
    return redirect(n.url or "core:notifications")


@login_required
@require_POST
def notifications_mark_all(request):
    n = request.user.notifications.filter(is_read=False).update(is_read=True)
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True, "marked": n})
    messages.success(request, "All notifications marked as read.")
    return redirect(_back(request, "/notifications/"))


@login_required
@require_POST
def notification_delete(request, pk):
    get_object_or_404(Notification, pk=pk, recipient=request.user).delete()
    return redirect(_back(request, "/notifications/"))


@login_required
def notifications_poll(request):
    """Polled by the bell every 30s so the badge updates without a reload."""
    latest = request.user.notifications.select_related("actor")[:6]
    return JsonResponse({
        "unread": request.user.notifications.filter(is_read=False).count(),
        "items": [
            {"id": n.id, "title": n.title, "body": n.body, "kind": n.kind, "read": n.is_read,
             "ago": timesince(n.created).split(",")[0] + " ago", "url": f"/notifications/{n.id}/open/"}
            for n in latest
        ],
    })


# ----- History ---------------------------------------------------------------

@login_required
def history(request):
    qs = Activity.objects.filter(user=request.user)
    group = request.GET.get("group", "")
    groups = {
        "account": ["signed_up", "signed_in", "signed_out", "password", "profile"],
        "listings": ["listed", "edited", "removed", "uploaded"],
        "loans": ["requested", "approved", "declined", "cancelled", "picked_up", "returned", "reviewed", "messaged", "saved"],
    }
    if group in groups:
        qs = qs.filter(verb__in=groups[group])
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(description__icontains=q)
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    # Group rows by day for the timeline.
    days = {}
    for a in page.object_list:
        days.setdefault(a.created.date(), []).append(a)
    labels = {"": "Everything", "account": "Account & sign-ins", "listings": "My listings", "loans": "Loans & messages"}
    return render(request, "core/history.html", {
        "page": page, "days": days, "group": group, "q": q, "group_labels": labels,
        "group_label": labels.get(group, "Everything"),
    })


# ----- Cookies: theme + consent ---------------------------------------------

@require_POST
def set_theme(request):
    theme = request.POST.get("theme")
    if theme not in ("light", "dark"):
        theme = "dark" if request.COOKIES.get("gs_theme") != "dark" else "light"
    resp = JsonResponse({"theme": theme}) if request.headers.get("x-requested-with") == "fetch" else redirect(_back(request))
    resp.set_cookie("gs_theme", theme, max_age=ONE_YEAR, samesite="Lax")
    return resp


@require_POST
def cookie_consent(request):
    choice = "all" if request.POST.get("choice") == "all" else "essential"
    resp = JsonResponse({"ok": True}) if request.headers.get("x-requested-with") == "fetch" else redirect(_back(request))
    resp.set_cookie("gs_cookie_consent", choice, max_age=ONE_YEAR, samesite="Lax")
    if choice == "essential":
        resp.delete_cookie("gs_theme")
    return resp


def cookies_page(request):
    known = {
        "sessionid": "Keeps you signed in. Ends when you close the browser unless you chose “Keep me signed in”.",
        "csrftoken": "Protects forms from cross-site request forgery.",
        "gs_visit": "Time of your latest page view, to tell visits apart.",
        "gs_last_visit": "When your previous visit started, for the “Welcome back” note.",
        "gs_theme": "Your light or dark theme choice.",
        "gs_cookie_consent": "Remembers your answer to the cookie banner.",
    }
    rows = [{"name": k, "purpose": v, "present": k in request.COOKIES} for k, v in known.items()]
    session_rows = [
        ("Recently viewed items", len(request.session.get("recently_viewed", []))),
        ("Saved items (guest)", len(request.session.get("guest_saved", []))),
        ("Last search filters", "yes" if request.session.get("last_search") else "none"),
        ("Guest mode", "on" if request.session.get("guest") else "off"),
    ]
    return render(request, "core/cookies.html", {
        "rows": rows, "session_rows": session_rows,
        "expiry": request.session.get_expiry_date() if request.user.is_authenticated else None,
        "at_close": request.session.get_expire_at_browser_close(),
    })


@require_POST
def clear_session_data(request):
    for k in ("recently_viewed", "last_search", "counted_views"):
        request.session.pop(k, None)
    messages.success(request, "Cleared your recently viewed items and saved search.")
    return redirect("core:cookies")


def about(request):
    return render(request, "core/about.html")


def handler404(request, exception):
    return render(request, "404.html", status=404)


def handler403(request, exception):
    return render(request, "403.html", status=403)
