from datetime import datetime, timedelta

from django.utils import timezone

ONE_YEAR = 60 * 60 * 24 * 365
NEW_VISIT_AFTER = timedelta(minutes=30)


class VisitCookieMiddleware:
    """
    Cookies that remember visits:
      gs_visit       time of the latest request (refreshed every request)
      gs_last_visit  start of the previous visit — powers "Welcome back, last here 3 days ago"
    A gap of 30+ minutes counts as a new visit.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        now = timezone.now()
        prev_raw = request.COOKIES.get("gs_visit")
        new_last = None
        if prev_raw:
            try:
                prev = datetime.fromisoformat(prev_raw)
                if now - prev > NEW_VISIT_AFTER:
                    new_last = prev_raw
                    request.COOKIES["gs_last_visit"] = prev_raw
            except ValueError:
                pass
        response = self.get_response(request)
        if request.path.startswith(("/static/", "/media/")):
            return response
        response.set_cookie("gs_visit", now.isoformat(timespec="seconds"), max_age=ONE_YEAR, samesite="Lax", httponly=True)
        if new_last:
            response.set_cookie("gs_last_visit", new_last, max_age=ONE_YEAR, samesite="Lax", httponly=True)
        return response
