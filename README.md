# GearShare — Campus Equipment & Tool Lending

A Django website where University of Windsor students lend and borrow cameras, tents,
tools and other gear for short periods. Built for the Master of Applied Computing
Group 12 project proposal.

**Team:** Pratyush Sundaram · Jashleen Channey · Paramveer Singh · Ashwin Senthur Pandian · Varun Kumar Cheemalapati

---

## Quick start

```bash
# 1. Create a virtual environment
python -m venv .venv
# Windows:  .venv\Scripts\activate
source .venv/bin/activate

# 2. Install
pip install -r requirements.txt

# 3. Settings (optional for local use — defaults work)
cp .env.example .env

# 4. Database + demo data (downloads real high-quality photos from Unsplash)
python manage.py migrate
python manage.py seed            # add --offline if you have no internet

# 5. Run
python manage.py runserver
```

Open http://127.0.0.1:8000.
Demo accounts (password `gearshare123`): `pratyush` (admin), `priya`, `alex`, `sam`, `jordan`, `mei`.
Admin panel: http://127.0.0.1:8000/admin/

To rebuild the demo data from scratch: `python manage.py seed --fresh`.

---

## Features

| Feature | Where | How it works |
|---|---|---|
| **Register** | `/accounts/register/` | First/last name, username, unique email, password with live strength meter. Signs you in, sends a welcome notification. |
| **Authentication / log in** | `/accounts/login/` | Sign in with **username or email** (custom backend `accounts/backends.py`). Show/hide password. |
| **Forgot password** | `/accounts/password/forgot/` | Django's token-based reset with custom pages and an HTML email. Link is single-use and expires in 3 hours. After a reset, all other sessions are signed out. In development the email prints in the `runserver` terminal. |
| **GitHub** | "Continue with GitHub" button, Profile → Link GitHub | Dependency-free OAuth 2.0 flow (`accounts/github.py`) with CSRF `state`. Creates or links an account by verified email. Plus a GitHub Actions workflow (`.github/workflows/tests.yml`) that runs the tests on every push. |
| **User sessions & cookies** | `/accounts/security/`, `/cookies/` | "Keep me signed in" (30-day cookie vs. browser-session cookie). Every login is tracked in `UserSession`; you can see devices and sign out other devices. Session stores recently viewed items, guest saves and last search filters. Cookies: `gs_theme` (dark mode), `gs_visit` / `gs_last_visit` ("Welcome back, last visit 3 days ago"), `gs_cookie_consent` (banner). |
| **Authentication log** | `/accounts/security/` + admin | Every sign-in attempt (success or wrong password), method, device and IP. Alerts on new device and on 3 failed attempts. |
| **History tracking** | `/history/` | `Activity` model records sign-ins, listing edits (which fields changed), photo uploads, requests, approvals, returns, reviews, messages. Grouped by day, searchable, filterable. Each loan page shows its own timeline. |
| **Notifications** | Bell in the header, `/notifications/` | Loan requests, approvals, declines, messages, returns, reviews, security alerts, due-date reminders. Unread badge refreshes every 30 s without a reload. Mark one / all as read, filter by type. Daily reminders: `python manage.py send_due_reminders` (schedule with cron / Task Scheduler). |
| **Dropdowns** | Header and browse page | Accessible dropdown component (click, Esc, arrow keys, outside-click): Browse categories, notifications, account menu, and Category / Dates / Condition / Sort filters. |
| **Guest interface** | "Continue as guest" on sign-in and home | Browse, search, view items and save favourites without an account. A banner invites guests to register; their saved items move into the account on sign-in. Borrowing asks them to sign in and returns them to the item. |
| **File upload** | Lend an item, Profile, loan messages | Drag-and-drop multi-photo upload with previews (up to 6 photos, 12 MB each), validation of real image type and minimum size. Avatar upload. PDF/image attachments in loan messages. |
| **Good-quality pictures** | `core/images.py` | Photos are auto-rotated from EXIF, converted to RGB, resized with Lanczos to max 2000 px, saved as progressive JPEG at quality 90 with 4:4:4 chroma, plus a sharpened 900×675 card thumbnail. Full-size lightbox on item pages. Demo data uses real Unsplash photos. |
| **Design** | `static/css/gearshare.css` | Custom design system (no CSS framework): river-blue + checkout-tag yellow palette, Bricolage Grotesque + Atkinson Hyperlegible type, light/dark themes, responsive down to mobile, visible keyboard focus, reduced-motion support. |

Core features from the proposal are also here: models with foreign keys (Item, Category,
LoanRequest, Review, Profile…), search & filtering by keyword/category/date range,
loan approval workflow with clash detection, reviews, messaging, and Django admin moderation
(bulk hide/show listings).

---

## Project layout

```
gearshare/      settings, root URLs
accounts/       register, login, password reset, GitHub OAuth, profiles, sessions, auth log
gear/           items, photos, loans, reviews, messages, browse/search, dashboard, seed command
core/           notifications, history (Activity), cookies, theme, image pipeline, middleware
templates/      base layout, partials, error pages
static/         css/gearshare.css, js/gearshare.js, img/
```

## Running the tests

```bash
python manage.py test
```
24 tests cover registration, login by email, remember-me, forgot password end-to-end,
GitHub redirect, ending sessions, guest saves merging on login, cookies, photo upload and
resizing, invalid uploads, the full loan flow with notifications and history, permissions,
and every page rendering.

## Turning on GitHub sign-in

1. Go to https://github.com/settings/developers → **New OAuth App**.
2. Homepage URL `http://127.0.0.1:8000`, callback URL `http://127.0.0.1:8000/accounts/github/callback/`.
3. Put the Client ID and a generated Client Secret in `.env` as `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET`.
4. Restart `runserver`. The GitHub buttons become active.

## Pushing to GitHub

```bash
git init && git add . && git commit -m "GearShare"
git branch -M main
git remote add origin https://github.com/<you>/gearshare.git
git push -u origin main
```
`.gitignore` already excludes `.env`, the database and uploaded media. The Actions workflow
runs the test suite on every push.

## Deployment notes

Set `DJANGO_DEBUG=False`, a real `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and email
settings in the environment, then `python manage.py collectstatic`. Session and CSRF cookies
are marked `Secure` automatically when debug is off. Serve `media/` from your web server
or object storage.

Photo credits: demo images from [Unsplash](https://unsplash.com) contributors under the Unsplash License.
