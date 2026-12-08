from django.urls import path

from . import github, views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("guest/", views.continue_as_guest, name="guest"),

    path("password/forgot/", views.PasswordResetView.as_view(), name="password_reset"),
    path("password/forgot/sent/", views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", views.PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("password/reset/done/", views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
    path("password/change/", views.password_change, name="password_change"),

    path("profile/", views.profile, name="profile"),
    path("security/", views.security, name="security"),
    path("security/sessions/<int:pk>/end/", views.end_session, name="end_session"),
    path("security/sessions/end-others/", views.end_other_sessions, name="end_other_sessions"),

    path("github/login/", github.github_login, name="github_login"),
    path("github/callback/", github.github_callback, name="github_callback"),
    path("github/unlink/", views.github_unlink, name="github_unlink"),

    path("u/<str:username>/", views.public_profile, name="public_profile"),
]
