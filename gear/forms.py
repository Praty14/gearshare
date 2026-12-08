# Author: Paramveer Singh
from datetime import date, timedelta

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from core.images import validate_image_file

from .models import Item, LoanRequest, Message, Review


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    widget = MultipleFileInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            files = [single(d, initial) for d in data if d]
        else:
            files = [single(data, initial)] if data else []
        for f in files:
            validate_image_file(f)
        return files


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class ItemForm(forms.ModelForm):
    photos = MultipleImageField(
        label="Photos",
        help_text="Up to 6 photos, JPG/PNG/WebP, at least 400px. The first one becomes the cover.",
        widget=MultipleFileInput(attrs={"accept": "image/jpeg,image/png,image/webp", "data-dropzone": ""}),
    )

    class Meta:
        model = Item
        fields = (
            "title", "category", "description", "condition", "pickup_location",
            "deposit", "available_from", "available_to", "max_days", "is_active",
        )
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Canon EOS Rebel T7 with 18–55mm lens"}),
            "description": forms.Textarea(attrs={"rows": 5, "placeholder": "What's included, how to use it, anything to watch out for."}),
            "pickup_location": forms.TextInput(attrs={"placeholder": "e.g. Lambton Tower lobby"}),
            "available_from": DateInput(),
            "available_to": DateInput(),
        }

    def __init__(self, *args, **kwargs):
        self.existing_count = kwargs.pop("existing_count", 0)
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields["available_to"].initial = date.today() + timedelta(days=60)
        self.fields["category"].empty_label = "Choose a category"

    def clean(self):
        data = super().clean()
        photos = data.get("photos") or []
        limit = settings.GEARSHARE_MAX_IMAGES_PER_ITEM
        if self.existing_count + len(photos) > limit:
            self.add_error("photos", f"A listing can have {limit} photos. Remove some first.")
        if not self.instance.pk and not photos:
            self.add_error("photos", "Add at least one photo so borrowers can see the item.")
        return data


class LoanRequestForm(forms.ModelForm):
    class Meta:
        model = LoanRequest
        fields = ("start_date", "end_date", "message")
        widgets = {
            "start_date": DateInput(),
            "end_date": DateInput(),
            "message": forms.Textarea(attrs={"rows": 3, "placeholder": "Hi! I'd like it for a weekend trip. Can I pick it up Friday afternoon?"}),
        }

    def __init__(self, *args, item=None, borrower=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.item = item
        self.instance.borrower = borrower
        if item:
            first = max(item.available_from, date.today())
            self.fields["start_date"].widget.attrs.update(min=first.isoformat(), max=item.available_to.isoformat())
            self.fields["end_date"].widget.attrs.update(min=first.isoformat(), max=item.available_to.isoformat())


class ReviewForm(forms.ModelForm):
    rating = forms.TypedChoiceField(
        choices=[(i, f"{i} star{'s' if i > 1 else ''}") for i in range(5, 0, -1)],
        coerce=int, widget=forms.RadioSelect,
    )

    class Meta:
        model = Review
        fields = ("rating", "comment")
        widgets = {"comment": forms.Textarea(attrs={"rows": 3, "placeholder": "How was the item and the handover?"})}


class MessageForm(forms.ModelForm):
    class Meta:
        model = Message
        fields = ("body", "attachment")
        widgets = {"body": forms.Textarea(attrs={"rows": 2, "placeholder": "Write a message…"})}
        labels = {"body": "", "attachment": "Attach a file"}

    def clean_attachment(self):
        f = self.cleaned_data.get("attachment")
        if f and f.size > 8 * 1024 * 1024:
            raise ValidationError("Attachments can be up to 8 MB.")
        if f:
            ext = f.name.rsplit(".", 1)[-1].lower()
            if ext not in {"jpg", "jpeg", "png", "webp", "pdf", "txt"}:
                raise ValidationError("Attach a JPG, PNG, WebP, PDF or TXT file.")
        return f
