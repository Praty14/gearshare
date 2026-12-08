# FILE: accounts/forms.py
# PURPOSE: Forms for signing up, signing in, and editing your account. Django forms handle
# validation and error messages; templates just display them.

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from core.images import validate_image_file

from .models import Profile

User = get_user_model()


# Sign-up form. Django's UserCreationForm already handles username + password + confirm
# password and runs the password rules from settings; we add name and email.
class RegisterForm(UserCreationForm):
    first_name = forms.CharField(max_length=60)
    last_name = forms.CharField(max_length=60, required=False)
    email = forms.EmailField(help_text="Used for password resets and loan updates.")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("first_name", "last_name", "username", "email")

    # Emails must be unique (case-insensitive) because people can sign in and reset passwords
    # with them.
    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account already uses this email. Sign in or reset your password.")
        return email

    # Copy the extra fields onto the new User before saving.
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data.get("last_name", "")
        if commit:
            user.save()
        return user


# Sign-in form: one box that accepts a username OR an email (see accounts/backends.py), plus
# 'keep me signed in'.
class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Username or email",
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )
    remember_me = forms.BooleanField(
        required=False, initial=True, label="Keep me signed in for 30 days",
    )

    # Clear, friendly error text instead of Django's defaults.
    error_messages = {
        "invalid_login": "That username/email and password don't match. Check both and try again.",
        "inactive": "This account has been deactivated.",
    }


# Edit name and email on the profile page.
class UserForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email


# Edit photo, bio, program, pickup spot and email preference.
class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("avatar", "bio", "program", "pickup_spot", "email_notifications")
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3, "placeholder": "A line about you and what you lend."}),
            "avatar": forms.FileInput(attrs={"accept": "image/*"}),
        }
        labels = {"email_notifications": "Email me about loan requests and returns"}

    # Only check NEWLY uploaded photos (they have a content_type); the existing photo passes
    # through untouched.
    def clean_avatar(self):
        f = self.cleaned_data.get("avatar")
        if f and hasattr(f, "content_type"):
            validate_image_file(f)
        return f
