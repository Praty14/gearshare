from datetime import date

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count, Q
from django.urls import reverse
from django.utils.text import slugify

from core.images import process_photo


class Category(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=60, unique=True)
    icon = models.CharField(max_length=30, default="box", help_text="Icon name from static/img/icons.svg")
    blurb = models.CharField(max_length=140, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("gear:browse") + f"?category={self.slug}"


class ItemQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def with_stats(self):
        return self.annotate(
            avg_rating=Avg("reviews__rating"),
            review_count=Count("reviews", distinct=True),
        )

    def available_between(self, start, end):
        busy = LoanRequest.objects.filter(
            status__in=LoanRequest.BLOCKING, start_date__lte=end, end_date__gte=start
        ).values("item_id")
        return self.filter(available_from__lte=start, available_to__gte=end).exclude(pk__in=busy)


class Item(models.Model):
    class Condition(models.TextChoices):
        LIKE_NEW = "like_new", "Like new"
        GOOD = "good", "Good"
        FAIR = "fair", "Fair — shows wear"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="items")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="items")
    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    description = models.TextField()
    condition = models.CharField(max_length=20, choices=Condition.choices, default=Condition.GOOD)
    pickup_location = models.CharField(max_length=120)
    deposit = models.DecimalField(
        max_digits=7, decimal_places=2, default=0, validators=[MinValueValidator(0)],
        help_text="Refundable deposit in CAD. Leave 0 for none.",
    )
    available_from = models.DateField(default=date.today)
    available_to = models.DateField()
    max_days = models.PositiveSmallIntegerField(
        default=7, validators=[MinValueValidator(1), MaxValueValidator(60)],
        help_text="Longest single loan you're comfortable with.",
    )
    is_active = models.BooleanField(default=True, help_text="Untick to hide the listing without deleting it.")
    view_count = models.PositiveIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    objects = ItemQuerySet.as_manager()

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.title

    def clean(self):
        if self.available_to and self.available_from and self.available_to < self.available_from:
            raise ValidationError({"available_to": "The last available day has to be after the first."})

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:120] or "item"
            slug, n = base, 2
            while Item.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("gear:item_detail", args=[self.slug])

    @property
    def cover(self):
        imgs = list(self.images.all())
        return imgs[0] if imgs else None

    def busy_ranges(self):
        return self.loans.filter(status__in=LoanRequest.BLOCKING, end_date__gte=date.today()).order_by("start_date")

    @property
    def current_loan(self):
        today = date.today()
        return self.loans.filter(
            status__in=[LoanRequest.Status.APPROVED, LoanRequest.Status.ACTIVE],
            start_date__lte=today, end_date__gte=today,
        ).first() or self.loans.filter(status=LoanRequest.Status.ACTIVE).first()

    @property
    def status_label(self):
        today = date.today()
        if not self.is_active:
            return ("hidden", "Hidden")
        if self.current_loan:
            return ("out", f"Out until {self.current_loan.end_date:%b} {self.current_loan.end_date.day}")
        if self.available_to < today:
            return ("ended", "No longer available")
        if self.available_from > today:
            return ("soon", f"From {self.available_from:%b} {self.available_from.day}")
        return ("free", "Available now")


def item_photo_path(instance, filename):
    return f"items/{instance.item_id}/{filename}"


class ItemImage(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to=item_photo_path, width_field="width", height_field="height")
    thumbnail = models.ImageField(upload_to=item_photo_path, blank=True)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    alt_text = models.CharField(max_length=140, blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    uploaded = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"Photo of {self.item}"

    @classmethod
    def create_from_upload(cls, item, upload, position=0):
        full, thumb, _ = process_photo(upload, upload.name)
        obj = cls(item=item, position=position, alt_text=item.title)
        obj.image.save(full.name, full, save=False)
        obj.thumbnail.save(thumb.name, thumb, save=False)
        obj.save()
        return obj

    def delete(self, *args, **kwargs):
        storage_files = [self.image, self.thumbnail]
        super().delete(*args, **kwargs)
        for f in storage_files:
            if f:
                f.storage.delete(f.name)

    @property
    def thumb_url(self):
        return (self.thumbnail or self.image).url


class SavedItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_items")
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="saved_by")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "item")
        ordering = ["-created"]


class LoanRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for owner"
        APPROVED = "approved", "Approved"
        ACTIVE = "active", "Borrowed"
        RETURNED = "returned", "Returned"
        DECLINED = "declined", "Declined"
        CANCELLED = "cancelled", "Cancelled"

    BLOCKING = ["approved", "active"]
    OPEN = ["pending", "approved", "active"]

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="loans")
    borrower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="loans")
    start_date = models.DateField()
    end_date = models.DateField()
    message = models.TextField("Note to the owner", max_length=600, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    owner_note = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.borrower} → {self.item} ({self.start_date}–{self.end_date})"

    def get_absolute_url(self):
        return reverse("gear:loan_detail", args=[self.pk])

    @property
    def owner(self):
        return self.item.owner

    @property
    def days(self):
        return (self.end_date - self.start_date).days + 1

    @property
    def is_overdue(self):
        return self.status == self.Status.ACTIVE and self.end_date < date.today()

    @property
    def days_left(self):
        return (self.end_date - date.today()).days

    def overlaps(self):
        return LoanRequest.objects.filter(
            item=self.item, status__in=self.BLOCKING,
            start_date__lte=self.end_date, end_date__gte=self.start_date,
        ).exclude(pk=self.pk)

    def clean(self):
        errors = {}
        if self.start_date and self.end_date:
            if self.end_date < self.start_date:
                errors["end_date"] = "Pick a return date on or after the start date."
            elif self.start_date < date.today() and self._state.adding:
                errors["start_date"] = "The start date can't be in the past."
            elif self.item_id:
                item = self.item
                if self.start_date < item.available_from or self.end_date > item.available_to:
                    errors["start_date"] = (
                        f"This item is only available {item.available_from:%b} {item.available_from.day} – {item.available_to:%b} {item.available_to.day}, {item.available_to.year}."
                    )
                elif self.days > item.max_days:
                    errors["end_date"] = f"The owner lends this for up to {item.max_days} days at a time."
                elif self.overlaps().exists():
                    errors["start_date"] = "Someone has already booked part of those dates. Try different days."
        if self.item_id and self.borrower_id and self.item.owner_id == self.borrower_id:
            errors["__all__"] = "You can't borrow your own item."
        if errors:
            raise ValidationError(errors)

    @property
    def can_review(self):
        return self.status == self.Status.RETURNED and not hasattr(self, "review")


class Review(models.Model):
    loan = models.OneToOneField(LoanRequest, on_delete=models.CASCADE, related_name="review")
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews_written")
    reviewee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews_received")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.CharField(max_length=500, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.rating}★ for {self.item} by {self.reviewer}"


class Message(models.Model):
    loan = models.ForeignKey(LoanRequest, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.TextField(max_length=1000)
    attachment = models.FileField(upload_to="messages/%Y/%m/", blank=True)
    created = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created"]

    def __str__(self):
        return f"{self.sender}: {self.body[:40]}"

    @property
    def attachment_name(self):
        import os
        return os.path.basename(self.attachment.name) if self.attachment else ""


def open_loans_q(user):
    return Q(borrower=user) | Q(item__owner=user)
