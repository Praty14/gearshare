# FILE: accounts/urls.py
# PURPOSE: URL routes for everything under /accounts/ (sign-up, sign-in, password reset,
# profile, security, GitHub sign-in, public profiles).

from django.urls import path

from . import github, views

app_name = "accounts"

urlpatterns = [
    # Sign up / in / out, and guest mode.
    path("register/", views.register, name="register"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("guest/", views.continue_as_guest, name="guest"),

    # Forgot-password flow (4 steps) and change password.
    path("password/forgot/", views.PasswordResetView.as_view(), name="password_reset"),
    path("password/forgot/sent/", views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", views.PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("password/reset/done/", views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
    path("password/change/", views.password_change, name="password_change"),

    # Your profile and the 'Sign-ins & sessions' security page.
    path("profile/", views.profile, name="profile"),
    path("security/", views.security, name="security"),
    path("security/sessions/<int:pk>/end/", views.end_session, name="end_session"),
    path("security/sessions/end-others/", views.end_other_sessions, name="end_other_sessions"),

    # GitHub OAuth (see accounts/github.py).
    path("github/login/", github.github_login, name="github_login"),
    path("github/callback/", github.github_callback, name="github_callback"),
    path("github/unlink/", views.github_unlink, name="github_unlink"),

    # Public profile, e.g. /accounts/u/pratyush/
    path("u/<str:username>/", views.public_profile, name="public_profile"),
]
