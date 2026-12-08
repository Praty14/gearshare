# FILE: accounts/models.py  (user-related database tables)
# PURPOSE: We use Django's built-in User for username/email/password, and add:
#   Profile     - extra details per user (photo, bio, program, pickup spot, linked GitHub
#                 account)
#   LoginRecord - authentication log: every sign-in attempt, successful or failed
#   UserSession - which browsers/devices a user is signed in on, so they can sign one out
#   remotely

from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

from core.images import process_avatar


# Profile photos are stored under media/avatars/user_<id>/.
def avatar_path(instance, filename):
    return f"avatars/user_{instance.user_id}/{filename}"


# One Profile per User (OneToOne). user.profile gives you the profile from a user.
class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    avatar = models.ImageField(upload_to=avatar_path, blank=True)
    bio = models.CharField(max_length=280, blank=True)
    program = models.CharField("Program / faculty", max_length=120, blank=True)
    pickup_spot = models.CharField("Usual pickup spot", max_length=120, blank=True)
    # Filled in when the user signs in with / links their GitHub account. db_index speeds up
    # 'find the user with this GitHub id'.
    github_id = models.CharField(max_length=40, blank=True, db_index=True)
    github_username = models.CharField(max_length=80, blank=True)
    email_notifications = models.BooleanField(default=True)

    def __str__(self):
        return f"Profile of {self.user}"

    # Full name if we have it, otherwise the username.
    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.username

    # Two-letter initials, shown in the round avatar when there is no photo.
    @property
    def initials(self):
        name = self.display_name.split()
        return "".join(p[0] for p in name[:2]).upper() or "?"

    # Average star rating this user received as a lender, and how many reviews. Returns (4.5,
    # 12).
    @property
    def rating(self):
        from gear.models import Review
        agg = Review.objects.filter(reviewee=self.user).aggregate(models.Avg("rating"), models.Count("id"))
        return (round(agg["rating__avg"] or 0, 1), agg["id__count"])

    # When a NEW photo is uploaded (not yet committed to storage), crop and resize it to a
    # 480x480 avatar first.
    def save(self, *args, **kwargs):
        new_avatar = self.avatar and not getattr(self.avatar, "_committed", True)
        if new_avatar:
            self.avatar = process_avatar(self.avatar)
        super().save(*args, **kwargs)


# Signal: whenever a new User is created (sign-up, GitHub, admin, seed script), automatically
# create their Profile so user.profile always exists.
@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.get_or_create(user=instance)


# Shown on the 'Sign-ins & sessions' page and in the admin as an audit trail.
class LoginRecord(models.Model):
    """Authentication log — every sign-in attempt, good or bad."""

    class Method(models.TextChoices):
        PASSWORD = "password", "Password"
        GITHUB = "github", "GitHub"
        REGISTER = "register", "New account"

    # user is empty when someone tries a username that doesn't exist; username_attempted keeps
    # what they typed.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="login_records"
    )
    username_attempted = models.CharField(max_length=150, blank=True)
    success = models.BooleanField(default=True)
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.PASSWORD)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        state = "ok" if self.success else "failed"
        return f"{self.username_attempted or self.user} {state} @ {self.created:%Y-%m-%d %H:%M}"

    @property
    def device(self):
        from core.utils import describe_agent
        return describe_agent(self.user_agent)


# Django stores sessions without saying whose they are. This table links each session key to
# its user plus device details, powering the 'Active sessions' list and 'Sign out other
# devices'.
class UserSession(models.Model):
    """Links Django's session rows to a user so people can see and end them."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="user_sessions")
    session_key = models.CharField(max_length=40, unique=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    remember_me = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_seen"]

    def __str__(self):
        return f"{self.user} · {self.device}"

    @property
    def device(self):
        from core.utils import describe_agent
        return describe_agent(self.user_agent)
