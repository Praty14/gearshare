from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

from core.images import process_avatar


def avatar_path(instance, filename):
    return f"avatars/user_{instance.user_id}/{filename}"


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    avatar = models.ImageField(upload_to=avatar_path, blank=True)
    bio = models.CharField(max_length=280, blank=True)
    program = models.CharField("Program / faculty", max_length=120, blank=True)
    pickup_spot = models.CharField("Usual pickup spot", max_length=120, blank=True)
    github_id = models.CharField(max_length=40, blank=True, db_index=True)
    github_username = models.CharField(max_length=80, blank=True)
    email_notifications = models.BooleanField(default=True)

    def __str__(self):
        return f"Profile of {self.user}"

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.username

    @property
    def initials(self):
        name = self.display_name.split()
        return "".join(p[0] for p in name[:2]).upper() or "?"

    @property
    def rating(self):
        from gear.models import Review
        agg = Review.objects.filter(reviewee=self.user).aggregate(models.Avg("rating"), models.Count("id"))
        return (round(agg["rating__avg"] or 0, 1), agg["id__count"])

    def save(self, *args, **kwargs):
        new_avatar = self.avatar and not getattr(self.avatar, "_committed", True)
        if new_avatar:
            self.avatar = process_avatar(self.avatar)
        super().save(*args, **kwargs)


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.get_or_create(user=instance)


class LoginRecord(models.Model):
    """Authentication log — every sign-in attempt, good or bad."""

    class Method(models.TextChoices):
        PASSWORD = "password", "Password"
        GITHUB = "github", "GitHub"
        REGISTER = "register", "New account"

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
