"""
python manage.py seed            # demo data with real Unsplash photos (needs internet)
python manage.py seed --offline  # same data, generated placeholder images
python manage.py seed --fresh    # wipe existing demo data first
"""
import io
import random
import shutil
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from core.models import Activity, Notification
from core.utils import log_activity, notify
from gear.models import Category, Item, ItemImage, LoanRequest, Message, Review

User = get_user_model()
PASSWORD = "gearshare123"

CATEGORIES = [
    ("Cameras", "camera", "DSLRs, lenses, tripods"),
    ("Camping", "tent", "Tents, stoves, sleeping bags"),
    ("Tools", "drill", "Drills, toolkits, ladders"),
    ("Bikes", "bike", "Bikes, helmets, locks"),
    ("Music", "music", "Guitars, keyboards, amps"),
    ("AV & projectors", "screen", "Projectors, screens, cables"),
    ("Audio", "speaker", "Speakers, mics, headphones"),
    ("Sports", "ball", "Balls, rackets, gym gear"),
]

PEOPLE = [
    # username, first, last, program, pickup, bio
    ("pratyush", "Pratyush", "Sundaram", "MAC — Applied Computing", "Lambton Tower lobby", "Building GearShare. I lend my camera kit most weekends."),
    ("priya", "Priya", "Shah", "Environmental Science", "Erie Hall front desk", "Outdoorsy. Ask me about trails around Ojibway."),
    ("alex", "Alex", "Morgan", "Film & Media", "SoCA building", "Photo and video gear — handle with care, please!"),
    ("sam", "Sam", "Kowalski", "Mechanical Engineering", "CEI building entrance", "I fix things. Borrow my tools, return them clean."),
    ("jordan", "Jordan", "Taylor", "Business (Odette)", "Odette atrium", "Weekend camper, part-time DJ."),
    ("mei", "Mei", "Lin", "Computer Science", "Leddy Library", "Music + tech. Happy to lend for class projects."),
]

# (owner, category, title, condition, deposit, max_days, description, [unsplash photo ids])
ITEMS = [
    ("alex", "Cameras", "Canon EOS Rebel DSLR with 18–55mm lens", "good", 50, 5,
     "Great first DSLR for a class project or event. Comes with the kit lens, two batteries, a charger, a 64 GB SD card and a padded shoulder bag.\n\nPlease shoot in a dry place and keep the lens cap on when it's in the bag.",
     ["-GNm6Wvycbk", "04NBxFnIdcA"]),
    ("priya", "Camping", "Coleman 4-person dome tent", "good", 0, 7,
     "Fits four sleeping bags or two people plus packs. Rainfly, stakes and footprint included. Sets up in about 10 minutes — I'll show you at pickup.\n\nPlease dry it out before returning if it rained.",
     ["y8Ngwq34_Ak", "4nroX3oc5FY"]),
    ("sam", "Tools", "DeWalt 20V cordless drill + bit set", "like_new", 20, 4,
     "Drill/driver with two 20V batteries, charger and a 30-piece bit set. Perfect for move-in day, shelves and IKEA furniture.",
     ["CuDoRFyTkAQ", "ILBrHd6PFJA"]),
    ("jordan", "Camping", "2-person backpacking tent", "like_new", 25, 6,
     "Lightweight (1.8 kg) tent for overnight hikes. Packs down small enough for a day pack.",
     ["3QgsKWsFgEY"]),
    ("mei", "Bikes", "City bike with lock and lights", "good", 30, 7,
     "Comfortable 7-speed city bike. Comes with a U-lock, front and rear lights and a basket. Seat adjusts for 5'2\" to 6'0\".",
     ["F7OyKJqMTqg", "THS20jt569k"]),
    ("pratyush", "AV & projectors", "Portable 1080p projector", "good", 40, 3,
     "Bright enough for a dorm movie night or a club presentation. HDMI and USB-C inputs, built-in speaker. Comes with a 3 m HDMI cable.",
     ["iihXfbL342c"]),
    ("mei", "Music", "Yamaha acoustic guitar", "good", 0, 14,
     "Full-size steel-string acoustic, recently restrung. Soft case, capo and a few picks included. Good for beginners and campfires.",
     ["CC7avUChQNU"]),
    ("jordan", "Audio", "Portable Bluetooth speaker", "like_new", 0, 4,
     "Loud, waterproof, 12-hour battery. Great for a picnic, a club event or the beach at Sandpoint.",
     ["eeEsmrTVH7Q"]),
    ("sam", "Tools", "Household toolkit (hammer, screwdrivers, tape)", "good", 0, 7,
     "Everything for small fixes: hammer, screwdriver set, tape measure, level, pliers and an assortment of screws and wall anchors.",
     ["EJU7A__krX0"]),
    ("alex", "Cameras", "Canon EOS R mirrorless body", "like_new", 120, 3,
     "Full-frame mirrorless body for serious projects. Lenses not included — pair with your own RF lens or ask about mine.",
     ["04NBxFnIdcA"]),
]

PALETTE = [((15, 58, 90), (22, 77, 117)), ((46, 125, 91), (23, 80, 58)), ((122, 72, 20), (190, 120, 30)),
           ((60, 50, 110), (100, 80, 160)), ((150, 50, 40), (200, 90, 60))]


# Unsplash photo id -> image path on Unsplash's CDN (images.unsplash.com)
UNSPLASH_CDN = {
    "-GNm6Wvycbk": "photo-1516946870798-f970a32afc8c",
    "04NBxFnIdcA": "photo-1554369921-6035e1d53f63",
    "y8Ngwq34_Ak": "photo-1504280390367-361c6d9f38f4",
    "4nroX3oc5FY": "photo-1570430877436-255a2c39145c",
    "CuDoRFyTkAQ": "photo-1504148455328-c376907d081c",
    "ILBrHd6PFJA": "photo-1593307315564-c96172dc89dc",
    "3QgsKWsFgEY": "photo-1603084612224-a9c222bbe75b",
    "F7OyKJqMTqg": "photo-1724047314116-de588bcd8c8c",
    "THS20jt569k": "photo-1652423927192-e5737424bf6e",
    "iihXfbL342c": "photo-1728771175581-3cb1e21fac92",
    "CC7avUChQNU": "photo-1589471861110-1144cd568519",
    "eeEsmrTVH7Q": "photo-1549400854-b4300f444934",
    "EJU7A__krX0": "photo-1645651964715-d200ce0939cc",
}


def fetch_unsplash(photo_id, timeout=30):
    """Download a high-quality (2000px wide, q=90) JPEG straight from Unsplash's image CDN."""
    path = UNSPLASH_CDN[photo_id]
    url = f"https://images.unsplash.com/{path}?w=2000&q=90&fm=jpg&fit=max"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
        "Accept": "image/avif,image/webp,image/jpeg,image/*;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if len(data) < 10_000:
        raise ValueError("response too small to be a photo")
    return data


def placeholder(title, idx):
    """A clean generated image used when photos can't be downloaded."""
    w, h = 1600, 1200
    a, b = PALETTE[idx % len(PALETTE)]
    img = Image.new("RGB", (w, h), a)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    for i in range(0, w, 80):
        d.line([(i, 0), (i - 400, h)], fill=tuple(min(255, c + 10) for c in a), width=2)
    try:
        font = ImageFont.load_default(size=64)
        small = ImageFont.load_default(size=34)
    except TypeError:
        font = small = ImageFont.load_default()
    title = title.replace("\u2013", "-").encode("ascii", "ignore").decode()
    tw = d.textlength(title[:34], font=font)
    d.text(((w - tw) / 2, h / 2 - 40), title[:34], fill=(255, 255, 255), font=font)
    d.text((110, h - 150), "Demo image - run `manage.py seed --fresh` online for real photos", fill=(200, 215, 228), font=small)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


class Command(BaseCommand):
    help = "Load demo users, gear (with high-quality photos), loans, reviews and notifications."

    def add_arguments(self, parser):
        parser.add_argument("--offline", action="store_true", help="Don't download photos; generate placeholders.")
        parser.add_argument("--fresh", action="store_true", help="Delete existing items/loans/users (except superusers) first.")

    def handle(self, *args, offline=False, fresh=False, **kw):
        random.seed(12)
        if fresh:
            self.stdout.write("Clearing old demo data…")
            for img in ItemImage.objects.all():
                img.delete()
            Item.objects.all().delete()
            Notification.objects.all().delete()
            Activity.objects.all().delete()
            User.objects.filter(username__in=[p[0] for p in PEOPLE]).delete()
            shutil.rmtree(Path(settings.MEDIA_ROOT) / "items", ignore_errors=True)

        cats = {}
        for name, icon, blurb in CATEGORIES:
            from django.utils.text import slugify
            cats[name], _ = Category.objects.update_or_create(
                slug=slugify(name), defaults={"name": name, "icon": icon, "blurb": blurb})

        users = {}
        for username, first, last, program, pickup, bio in PEOPLE:
            u, created = User.objects.get_or_create(
                username=username, defaults={"first_name": first, "last_name": last, "email": f"{username}@uwindsor.ca"})
            if created:
                u.set_password(PASSWORD)
                if username == "pratyush":
                    u.is_staff = u.is_superuser = True
                u.save()
                u.date_joined = timezone.now() - timedelta(days=random.randint(30, 200))
                u.save(update_fields=["date_joined"])
            p = u.profile
            p.program, p.pickup_spot, p.bio = program, pickup, bio
            p.save()
            users[username] = u

        if Item.objects.exists() and not fresh:
            self.stdout.write(self.style.WARNING("Items already exist — run with --fresh to rebuild. Users updated."))
            return

        today = date.today()
        cache = {}
        items = []
        downloaded = failed = 0
        for idx, (owner, cat, title, cond, deposit, max_days, desc, photos) in enumerate(ITEMS):
            item = Item.objects.create(
                owner=users[owner], category=cats[cat], title=title, condition=cond, deposit=deposit,
                max_days=max_days, description=desc, pickup_location=users[owner].profile.pickup_spot,
                available_from=today - timedelta(days=20), available_to=today + timedelta(days=120),
                view_count=random.randint(8, 140),
            )
            for pos, pid in enumerate(photos):
                data = None
                if not offline:
                    if pid in cache:
                        data = cache[pid]
                    else:
                        try:
                            self.stdout.write(f"  downloading {pid} …", ending="")
                            data = fetch_unsplash(pid)
                            cache[pid] = data
                            downloaded += 1
                            self.stdout.write(self.style.SUCCESS(" ok"))
                        except Exception as e:
                            failed += 1
                            self.stdout.write(self.style.WARNING(f" failed ({e}); using placeholder"))
                data = data or placeholder(title, idx + pos)
                ItemImage.create_from_upload(item, SimpleUploadedFile(f"{item.slug}-{pos}.jpg", data, "image/jpeg"), position=pos)
            Item.objects.filter(pk=item.pk).update(created=timezone.now() - timedelta(days=len(ITEMS) - idx, hours=random.randint(0, 20)))
            log_activity(users[owner], Activity.Verb.LISTED, f"Listed “{title}”", target=item)
            items.append(item)

        # Login-page artwork: reuse the tent photo if we have it.
        art = Path(settings.BASE_DIR) / "static" / "img" / "auth.jpg"
        tent = cache.get("y8Ngwq34_Ak")
        if tent:
            im = Image.open(io.BytesIO(tent)).convert("RGB")
            im.thumbnail((1400, 1400), Image.LANCZOS)
            im.save(art, "JPEG", quality=86, progressive=True)

        self._loans(users, items, today)
        self.stdout.write(self.style.SUCCESS(
            f"\nSeeded {len(items)} items, {LoanRequest.objects.count()} loans, {Review.objects.count()} reviews."
            f" Photos downloaded: {downloaded}, placeholders: {failed if not offline else 'all'}."))
        self.stdout.write(f"Sign in as any of {', '.join(users)} with password “{PASSWORD}”. 'pratyush' is an admin.")

    def _loans(self, users, items, today):
        U = users
        cam, tent, drill, tent2, bike, proj, guitar, speaker, toolkit, eosr = items
        S = LoanRequest.Status
        now = timezone.now()

        def loan(item, who, start, days, status, msg=""):
            l = LoanRequest(item=item, borrower=U[who], start_date=today + timedelta(days=start),
                            end_date=today + timedelta(days=start + days - 1), status=status, message=msg)
            l.save()
            LoanRequest.objects.filter(pk=l.pk).update(created=now + timedelta(days=min(start, 0) - 2))
            if status != S.PENDING:
                l.decided_at = now + timedelta(days=min(start, 0) - 1)
            if status in (S.ACTIVE, S.RETURNED):
                l.picked_up_at = now + timedelta(days=start)
            if status == S.RETURNED:
                l.returned_at = now + timedelta(days=start + days)
            l.save()
            log_activity(U[who], Activity.Verb.REQUESTED, f"Requested “{item.title}”", target=l)
            if status in (S.APPROVED, S.ACTIVE, S.RETURNED):
                log_activity(item.owner, Activity.Verb.APPROVED, f"Approved {who}'s request for “{item.title}”", target=l)
            if status in (S.ACTIVE, S.RETURNED):
                log_activity(item.owner, Activity.Verb.PICKED_UP, f"Handed “{item.title}” to {who}", target=l)
            if status == S.RETURNED:
                log_activity(item.owner, Activity.Verb.RETURNED, f"Marked “{item.title}” returned", target=l)
            if msg:
                Message.objects.create(loan=l, sender=U[who], body=msg)
            return l

        # Past, returned + reviewed
        reviews = [
            (tent, "sam", -40, 3, 5, "Clean and easy pickup. Kept us dry through a rainy night at Point Pelee."),
            (tent, "jordan", -25, 2, 5, "Great for a weekend trip. Priya showed me how to set it up."),
            (cam, "mei", -30, 2, 5, "Battery lasted all day at the convocation shoot."),
            (drill, "priya", -18, 2, 4, "Worked perfectly for shelves. Bit set was missing one Phillips head."),
            (guitar, "pratyush", -50, 10, 5, "Lovely guitar, stayed in tune all week."),
            (bike, "alex", -14, 5, 4, "Smooth ride. Seat was a little stiff to adjust."),
            (speaker, "priya", -9, 2, 5, "Loud and lasted the whole picnic."),
        ]
        for item, who, start, days, rating, comment in reviews:
            l = loan(item, who, start, days, S.RETURNED)
            Review.objects.create(loan=l, item=item, reviewer=U[who], reviewee=item.owner, rating=rating, comment=comment)

        # Active loans
        a1 = loan(cam, "jordan", -2, 5, S.ACTIVE, "Need it for the Odette case-competition video. I'll keep it in the bag!")
        Message.objects.create(loan=a1, sender=U["alex"], body="Sure — SoCA building at 4 pm works.")
        Message.objects.create(loan=a1, sender=U["jordan"], body="Perfect, see you then!")
        loan(drill, "mei", -1, 3, S.ACTIVE, "Putting up shelves in my new apartment.")
        loan(toolkit, "pratyush", -6, 4, S.ACTIVE)  # overdue: ended yesterday

        # Approved, upcoming
        ap = loan(tent2, "pratyush", 3, 3, S.APPROVED, "Hiking at Rondeau this weekend.")
        Message.objects.create(loan=ap, sender=U["jordan"], body="Approved! Can you pick it up Friday at 5?")

        # Pending requests (some to pratyush so the demo dashboard has work)
        p1 = loan(proj, "alex", 4, 2, S.PENDING, "Hosting a film-club screening on Thursday. Can I pick it up Wednesday evening?")
        p2 = loan(proj, "mei", 10, 2, S.PENDING, "For our capstone presentation rehearsal.")
        loan(guitar, "jordan", 2, 5, S.PENDING, "Learning a few chords for a campfire.")
        loan(eosr, "priya", 6, 2, S.PENDING, "Wildlife photos at Ojibway Prairie.")

        # Declined + cancelled for variety
        loan(bike, "sam", 1, 7, S.DECLINED)
        loan(speaker, "pratyush", 8, 2, S.CANCELLED)

        # Notifications for the main demo account
        P = U["pratyush"]
        notify(P, "Alex Morgan wants to borrow Portable 1080p projector", body=f"{p1.start_date:%b} {p1.start_date.day} – {p1.end_date:%b} {p1.end_date.day}",
               url=p1.get_absolute_url(), kind=Notification.Kind.REQUEST, actor=U["alex"])
        notify(P, "Mei Lin wants to borrow Portable 1080p projector", body=f"{p2.start_date:%b} {p2.start_date.day} – {p2.end_date:%b} {p2.end_date.day}",
               url=p2.get_absolute_url(), kind=Notification.Kind.REQUEST, actor=U["mei"])
        notify(P, "Your request for 2-person backpacking tent was approved", body="Pick it up at Odette atrium.",
               url=ap.get_absolute_url(), kind=Notification.Kind.APPROVED, actor=U["jordan"])
        notify(P, "New message from Jordan Taylor", body="Approved! Can you pick it up Friday at 5?",
               url=ap.get_absolute_url(), kind=Notification.Kind.MESSAGE, actor=U["jordan"])
        n = notify(P, "Welcome to GearShare", body="Add a profile photo, then list something you'd lend.",
                   url="/accounts/profile/", kind=Notification.Kind.SYSTEM)
        n.is_read = True
        n.save()
