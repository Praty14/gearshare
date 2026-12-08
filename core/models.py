# FILE: core/models.py  (shared database tables)
# PURPOSE: Two tables used by the whole site:
#   Notification - the messages shown under the bell icon (request received, approved, new
#   message...)
#   Activity     - the history log: one row for every meaningful action a user takes

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


# One notification for one user. Created by core.utils.notify() from other apps.
class Notification(models.Model):
    # The type of notification; used for the icon and for filtering on the notifications page.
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

    # Who receives it, and (optionally) who caused it. Deleting a user deletes their
    # notifications.
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.SYSTEM)
    title = models.CharField(max_length=140)
    body = models.CharField(max_length=300, blank=True)
    # Page to open when the notification is clicked, and whether it has been read yet.
    url = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    # Newest first; the index makes 'count my unread notifications' fast because it runs on
    # every page.
    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return f"{self.recipient} · {self.title}"


# The activity / history log shown on the History page and in the Django admin.
class Activity(models.Model):
    """History tracking: one row per meaningful thing a person did."""

    # Every kind of action we record, with the wording shown to the user.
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

    # Who did it, what kind of action, a readable description, a link and the IP address it
    # came from.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="activities")
    verb = models.CharField(max_length=20, choices=Verb.choices)
    description = models.CharField(max_length=255)
    url = models.CharField(max_length=300, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    # Generic foreign key: lets one Activity row point at ANY model (an Item, a LoanRequest, a
    # Review...) without a separate column for each type. content_type says which table,
    # object_id says which row.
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

    # Sorts an activity into one of the three filter groups on the History page.
    @property
    def group(self):
        """Used by the history filter dropdown."""
        if self.verb in {"signed_up", "signed_in", "signed_out", "password", "profile"}:
            return "account"
        if self.verb in {"listed", "edited", "removed", "uploaded"}:
            return "listings"
        return "loans"
