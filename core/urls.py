# FILE: core/urls.py
# PURPOSE: URL routes for the core app (notifications, history, theme, cookies, about).
# Included at the site root by gearshare/urls.py, so these are /notifications/, /history/, etc.

from django.urls import path

from . import views

# Namespace, so templates can write {% url 'core:history' %}.
app_name = "core"

urlpatterns = [
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/poll/", views.notifications_poll, name="notifications_poll"),
    path("notifications/read-all/", views.notifications_mark_all, name="notifications_mark_all"),
    path("notifications/<int:pk>/open/", views.notification_open, name="notification_open"),
    path("notifications/<int:pk>/delete/", views.notification_delete, name="notification_delete"),
    path("history/", views.history, name="history"),
    path("theme/", views.set_theme, name="set_theme"),
    path("cookies/", views.cookies_page, name="cookies"),
    path("cookies/consent/", views.cookie_consent, name="cookie_consent"),
    path("cookies/clear/", views.clear_session_data, name="clear_session_data"),
    path("about/", views.about, name="about"),
]
