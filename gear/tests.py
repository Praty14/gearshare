"""
Run with:  python manage.py test
Covers each feature: register, login (username/email, remember me), forgot password,
GitHub button, sessions/cookies, guest mode, file upload + image quality,
loans, notifications, history tracking, dropdown pages.
"""
import io
import shutil
import tempfile
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import LoginRecord, UserSession
from core.models import Activity, Notification
from gear.models import Category, Item, ItemImage, LoanRequest, SavedItem

User = get_user_model()
MEDIA = tempfile.mkdtemp()


def jpeg(w=1200, h=900, color=(30, 90, 140), fmt="JPEG"):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, fmt)
    return SimpleUploadedFile(f"photo.{fmt.lower()}", buf.getvalue(), content_type=f"image/{fmt.lower()}")


@override_settings(MEDIA_ROOT=MEDIA, GEARSHARE_IMAGE_MAX_EDGE=1000)
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.owner = User.objects.create_user("owner", "owner@uwindsor.ca", "Str0ng-pass!", first_name="Olive")
        self.borrower = User.objects.create_user("bob", "bob@uwindsor.ca", "Str0ng-pass!", first_name="Bob")
        self.cat = Category.objects.create(name="Cameras", slug="cameras", icon="camera")
        self.item = Item.objects.create(
            owner=self.owner, category=self.cat, title="Test camera", description="A camera",
            pickup_location="Library", available_from=date.today(), available_to=date.today() + timedelta(days=30),
        )
        ItemImage.create_from_upload(self.item, jpeg())

    def login(self, user):
        self.client.post(reverse("accounts:login"), {"username": user.username, "password": "Str0ng-pass!", "remember_me": "on"})


class AuthTests(Base):
    def test_register_creates_account_logs_in_and_notifies(self):
        r = self.client.post(reverse("accounts:register"), {
            "first_name": "Ann", "last_name": "Lee", "username": "ann", "email": "ann@uwindsor.ca",
            "password1": "Gear-Share-2026", "password2": "Gear-Share-2026",
        })
        self.assertRedirects(r, reverse("gear:dashboard"))
        ann = User.objects.get(username="ann")
        self.assertTrue(Notification.objects.filter(recipient=ann, title__icontains="Welcome").exists())
        self.assertTrue(Activity.objects.filter(user=ann, verb="signed_up").exists())

    def test_register_rejects_duplicate_email(self):
        r = self.client.post(reverse("accounts:register"), {
            "first_name": "X", "username": "x2", "email": "BOB@uwindsor.ca",
            "password1": "Gear-Share-2026", "password2": "Gear-Share-2026",
        })
        self.assertContains(r, "already uses this email")

    def test_login_with_email_and_remember_me(self):
        r = self.client.post(reverse("accounts:login"), {"username": "bob@uwindsor.ca", "password": "Str0ng-pass!", "remember_me": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.assertTrue(UserSession.objects.filter(user=self.borrower).exists())
        self.assertTrue(LoginRecord.objects.filter(user=self.borrower, success=True).exists())

    def test_login_without_remember_me_expires_at_close(self):
        self.client.post(reverse("accounts:login"), {"username": "bob", "password": "Str0ng-pass!"})
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_failed_login_is_logged(self):
        self.client.post(reverse("accounts:login"), {"username": "bob", "password": "wrong"})
        self.assertTrue(LoginRecord.objects.filter(user=self.borrower, success=False).exists())

    def test_forgot_password_sends_email_and_link_works(self):
        r = self.client.post(reverse("accounts:password_reset"), {"email": "bob@uwindsor.ca"})
        self.assertRedirects(r, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        link = [l for l in mail.outbox[0].body.splitlines() if "/accounts/password/reset/" in l][0].strip()
        path = link.split("testserver")[1]
        r = self.client.get(path, follow=True)
        r = self.client.post(r.redirect_chain[-1][0], {"new_password1": "Brand-New-2026", "new_password2": "Brand-New-2026"})
        self.assertRedirects(r, reverse("accounts:password_reset_complete"))
        self.assertTrue(User.objects.get(pk=self.borrower.pk).check_password("Brand-New-2026"))

    def test_github_button_explains_when_not_configured(self):
        r = self.client.get(reverse("accounts:github_login"), follow=True)
        self.assertContains(r, "GitHub sign-in isn")

    @override_settings(GITHUB_CLIENT_ID="abc", GITHUB_CLIENT_SECRET="xyz")
    def test_github_redirects_with_state(self):
        r = self.client.get(reverse("accounts:github_login"))
        self.assertTrue(r["Location"].startswith("https://github.com/login/oauth/authorize"))
        self.assertIn("state=", r["Location"])

    def test_end_other_sessions(self):
        other = self.client_class()
        other.post(reverse("accounts:login"), {"username": "bob", "password": "Str0ng-pass!"})
        self.login(self.borrower)
        self.assertEqual(UserSession.objects.filter(user=self.borrower).count(), 2)
        self.client.post(reverse("accounts:end_other_sessions"))
        self.assertEqual(UserSession.objects.filter(user=self.borrower).count(), 1)
        self.assertEqual(other.get(reverse("gear:dashboard")).status_code, 302)  # bounced to login

    def test_avatar_upload_is_cropped_square(self):
        self.login(self.borrower)
        self.client.post(reverse("accounts:profile"), {
            "u-first_name": "Bob", "u-last_name": "", "u-email": "bob@uwindsor.ca",
            "p-avatar": jpeg(1000, 600), "p-bio": "", "p-program": "", "p-pickup_spot": "",
        })
        self.borrower.profile.refresh_from_db()
        self.assertEqual(Image.open(self.borrower.profile.avatar.path).size, (480, 480))


class GuestAndCookieTests(Base):
    def test_guest_can_browse_and_save_then_merge_on_login(self):
        self.client.get(reverse("accounts:guest"))
        self.assertEqual(self.client.get(reverse("gear:browse")).status_code, 200)
        self.assertEqual(self.client.get(self.item.get_absolute_url()).status_code, 200)
        self.client.post(reverse("gear:toggle_save", args=[self.item.pk]))
        self.assertIn(self.item.pk, self.client.session["guest_saved"])
        self.assertContains(self.client.get(reverse("gear:home")), "browsing as a guest")
        self.login(self.borrower)
        self.assertTrue(SavedItem.objects.filter(user=self.borrower, item=self.item).exists())

    def test_guest_cannot_request(self):
        r = self.client.get(self.item.get_absolute_url())
        self.assertContains(r, "Sign in to request")

    def test_recently_viewed_in_session(self):
        self.client.get(self.item.get_absolute_url())
        self.assertEqual(self.client.session["recently_viewed"], [self.item.pk])

    def test_theme_and_visit_cookies(self):
        r = self.client.post(reverse("core:set_theme"), {"theme": "dark"})
        self.assertEqual(r.cookies["gs_theme"].value, "dark")
        r = self.client.get(reverse("gear:home"))
        self.assertIn("gs_visit", r.cookies)


class UploadTests(Base):
    def test_create_listing_with_photos_processes_quality(self):
        self.login(self.owner)
        r = self.client.post(reverse("gear:item_create"), {
            "title": "Tent", "category": self.cat.pk, "description": "Big tent", "condition": "good",
            "pickup_location": "Erie Hall", "deposit": "0", "available_from": date.today(),
            "available_to": date.today() + timedelta(days=10), "max_days": 5, "is_active": "on",
            "photos": [jpeg(3000, 2000), jpeg(800, 600, fmt="PNG")],
        })
        item = Item.objects.get(title="Tent")
        self.assertRedirects(r, item.get_absolute_url())
        imgs = list(item.images.all())
        self.assertEqual(len(imgs), 2)
        self.assertEqual(max(imgs[0].width, imgs[0].height), 1000)   # downsized to the max edge
        self.assertEqual(Image.open(imgs[0].thumbnail.path).size, (900, 675))
        self.assertEqual(Image.open(imgs[1].image.path).format, "JPEG")
        self.assertTrue(Activity.objects.filter(user=self.owner, verb="listed").exists())

    def test_rejects_tiny_or_fake_images(self):
        self.login(self.owner)
        data = {"title": "X", "category": self.cat.pk, "description": "x", "condition": "good", "pickup_location": "x",
                "deposit": 0, "available_from": date.today(), "available_to": date.today() + timedelta(days=3), "max_days": 3}
        r = self.client.post(reverse("gear:item_create"), {**data, "photos": [jpeg(200, 200)]})
        self.assertContains(r, "at least 400px")
        r = self.client.post(reverse("gear:item_create"), {**data, "photos": [SimpleUploadedFile("a.jpg", b"not an image")]})
        self.assertContains(r, "isn&#x27;t an image")


class LoanFlowTests(Base):
    def request(self, start=1, days=3):
        s = date.today() + timedelta(days=start)
        return self.client.post(reverse("gear:request_loan", args=[self.item.slug]), {
            "start_date": s, "end_date": s + timedelta(days=days - 1), "message": "Please!"})

    def test_full_flow_with_notifications_and_history(self):
        self.login(self.borrower)
        self.request()
        loan = LoanRequest.objects.get()
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind="request").exists())

        self.client.force_login(self.owner, backend="accounts.backends.UsernameOrEmailBackend")
        for action, status in [("approve", "approved"), ("pickup", "active"), ("return", "returned")]:
            self.client.post(reverse("gear:loan_action", args=[loan.pk, action]))
            loan.refresh_from_db()
            self.assertEqual(loan.status, status)
        self.assertTrue(Notification.objects.filter(recipient=self.borrower, kind="approved").exists())
        self.assertTrue(Notification.objects.filter(recipient=self.borrower, kind="returned").exists())

        self.client.force_login(self.borrower, backend="accounts.backends.UsernameOrEmailBackend")
        self.client.post(reverse("gear:leave_review", args=[loan.pk]), {"rating": 5, "comment": "Great"})
        self.assertEqual(loan.review.rating, 5)
        verbs = set(Activity.objects.filter(object_id=loan.pk).values_list("verb", flat=True))
        self.assertTrue({"requested", "approved", "picked_up", "returned", "reviewed"} <= verbs)
        self.assertContains(self.client.get(reverse("core:history")), "Rated")

    def test_overlapping_request_is_rejected_after_approval(self):
        self.login(self.borrower)
        self.request(1, 3)
        LoanRequest.objects.update(status="approved")
        r = self.request(2, 2)
        self.assertEqual(LoanRequest.objects.count(), 1)

    def test_cannot_borrow_own_item(self):
        self.login(self.owner)
        self.request()
        self.assertEqual(LoanRequest.objects.count(), 0)

    def test_strangers_cannot_see_loan(self):
        self.login(self.borrower)
        self.request()
        User.objects.create_user("eve", "eve@x.ca", "Str0ng-pass!")
        self.client.post(reverse("accounts:logout"))
        self.client.post(reverse("accounts:login"), {"username": "eve", "password": "Str0ng-pass!"})
        r = self.client.get(reverse("gear:loan_detail", args=[LoanRequest.objects.get().pk]))
        self.assertEqual(r.status_code, 403)

    def test_message_with_attachment_notifies(self):
        self.login(self.borrower)
        self.request()
        loan = LoanRequest.objects.get()
        self.client.post(reverse("gear:send_message", args=[loan.pk]), {"body": "Hi", "attachment": jpeg()})
        self.assertTrue(loan.messages.filter(attachment__isnull=False).exclude(attachment="").exists())
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind="message").exists())


class NotificationTests(Base):
    def test_poll_and_mark_all(self):
        Notification.objects.create(recipient=self.borrower, title="Hello")
        self.login(self.borrower)
        data = self.client.get(reverse("core:notifications_poll")).json()
        self.assertGreaterEqual(data["unread"], 1)
        self.client.post(reverse("core:notifications_mark_all"))
        self.assertFalse(Notification.objects.filter(recipient=self.borrower, is_read=False).exists())


class PageSmokeTests(Base):
    def test_pages_render(self):
        public = ["gear:home", "gear:browse", "gear:saved", "core:about", "core:cookies",
                  "accounts:login", "accounts:register", "accounts:password_reset"]
        for name in public:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.login(self.owner)
        for name in ["gear:dashboard", "gear:item_create", "core:history", "core:notifications",
                     "accounts:profile", "accounts:security", "accounts:password_change"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("gear:item_edit", args=[self.item.slug])).status_code, 200)

    def test_browse_filters_and_sort_dropdowns(self):
        r = self.client.get(reverse("gear:browse"), {"q": "camera", "category": "cameras", "sort": "popular"})
        self.assertContains(r, "Test camera")
        r = self.client.get(reverse("gear:browse"), {"category": "nope"})
        self.assertNotContains(r, "Test camera")
