from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class Notification(models.Model):
    class Kind(models.TextChoices):
        REQUEST = "request", "Loan request"
        APPROVED = "approved", "Request approved"
        DECLINED = "declined", "Request declined"
        MESSAGE = "message", "New message"
        RETURNED = "returned", "Item returned"
        REVIEW = "review", "New review"
        REMINDER = "reminder", "Due-date reminder"
        SECURITY = "security", "Account & security"
        SYSTEM = "system", "GearShare"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.SYSTEM)
    title = models.CharField(max_length=140)
    body = models.CharField(max_length=300, blank=True)
    url = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return f"{self.recipient} · {self.title}"


class Activity(models.Model):
    """History tracking: one row per meaningful thing a person did."""

    class Verb(models.TextChoices):
        SIGNED_UP = "signed_up", "Created an account"
        SIGNED_IN = "signed_in", "Signed in"
        SIGNED_OUT = "signed_out", "Signed out"
        PASSWORD = "password", "Changed password"
        PROFILE = "profile", "Updated profile"
        LISTED = "listed", "Listed an item"
        EDITED = "edited", "Edited a listing"
        REMOVED = "removed", "Removed a listing"
        REQUESTED = "requested", "Requested to borrow"
        APPROVED = "approved", "Approved a request"
        DECLINED = "declined", "Declined a request"
        CANCELLED = "cancelled", "Cancelled a request"
        PICKED_UP = "picked_up", "Handed over an item"
        RETURNED = "returned", "Marked an item returned"
        REVIEWED = "reviewed", "Left a review"
        MESSAGED = "messaged", "Sent a message"
        SAVED = "saved", "Saved an item"
        UPLOADED = "uploaded", "Uploaded photos"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="activities")
    verb = models.CharField(max_length=20, choices=Verb.choices)
    description = models.CharField(max_length=255)
    url = models.CharField(max_length=300, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    content_type = models.ForeignKey(ContentType, null=True, blank=True, on_delete=models.SET_NULL)
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    target = GenericForeignKey("content_type", "object_id")

    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        verbose_name_plural = "activities"
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return f"{self.user} {self.get_verb_display().lower()}"

    @property
    def group(self):
        """Used by the history filter dropdown."""
        if self.verb in {"signed_up", "signed_in", "signed_out", "password", "profile"}:
            return "account"
        if self.verb in {"listed", "edited", "removed", "uploaded"}:
            return "listings"
        return "loans"
