from datetime import date, datetime

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import ListView

from core.models import Activity, Notification
from core.utils import log_activity, notify

from .forms import ItemForm, LoanRequestForm, MessageForm, ReviewForm
from .models import Category, Item, ItemImage, LoanRequest, Message, Review, SavedItem

S = LoanRequest.Status
RECENT_KEY = "recently_viewed"
GUEST_SAVED_KEY = "guest_saved"


# ----- Session helpers -------------------------------------------------------

def remember_view(request, item):
    """Session: keep the last 8 items a visitor opened (works for guests too)."""
    recent = [pk for pk in request.session.get(RECENT_KEY, []) if pk != item.pk]
    request.session[RECENT_KEY] = [item.pk] + recent[:7]
    seen = set(request.session.get("counted_views", []))
    if item.pk not in seen:
        Item.objects.filter(pk=item.pk).update(view_count=F("view_count") + 1)
        request.session["counted_views"] = list(seen | {item.pk})[-200:]


def recently_viewed(request, exclude=None):
    ids = [pk for pk in request.session.get(RECENT_KEY, []) if pk != exclude]
    items = {i.pk: i for i in Item.objects.active().filter(pk__in=ids).prefetch_related("images")}
    return [items[pk] for pk in ids if pk in items]


def saved_ids(request):
    if request.user.is_authenticated:
        return set(SavedItem.objects.filter(user=request.user).values_list("item_id", flat=True))
    return set(request.session.get(GUEST_SAVED_KEY, []))


def merge_guest_saves(request, user):
    """Called on sign-in: items a guest saved move into their account."""
    ids = request.session.pop(GUEST_SAVED_KEY, [])
    for item in Item.objects.filter(pk__in=ids):
        SavedItem.objects.get_or_create(user=user, item=item)
    request.session.pop("guest", None)


# ----- Public pages ------------------------------------------------------------

def home(request):
    items = Item.objects.active().select_related("category", "owner").prefetch_related("images")
    cats = Category.objects.annotate(n=Count("items", filter=Q(items__is_active=True)))
    stats = {
        "items": Item.objects.active().count(),
        "lenders": Item.objects.active().values("owner").distinct().count(),
        "loans": LoanRequest.objects.filter(status__in=[S.ACTIVE, S.RETURNED]).count(),
    }
    return render(request, "gear/home.html", {
        "latest": items[:8], "categories": cats, "stats": stats,
        "recent": recently_viewed(request)[:4], "saved_ids": saved_ids(request),
    })


SORTS = {
    "new": ("Newest first", ["-created"]),
    "popular": ("Most viewed", ["-view_count", "-created"]),
    "rating": ("Best rated", [F("avg_rating").desc(nulls_last=True), "-created"]),
    "deposit": ("Lowest deposit", ["deposit", "-created"]),
}


class BrowseView(ListView):
    """Search, filter by category / condition / dates, sort. Open to guests."""
    template_name = "gear/browse.html"
    context_object_name = "items"
    paginate_by = 12

    def get_filters(self):
        g = self.request.GET
        if not g and self.request.session.get("last_search") and "reset" not in g:
            return dict(self.request.session["last_search"])
        f = {k: g.get(k, "").strip() for k in ("q", "category", "condition", "start", "end", "sort", "free")}
        if "reset" in g:
            f = {k: "" for k in f}
        self.request.session["last_search"] = f
        return f

    def get_queryset(self):
        self.filters = f = self.get_filters()
        qs = Item.objects.active().with_stats().select_related("category", "owner", "owner__profile").prefetch_related("images")
        if f.get("q"):
            for word in f["q"].split():
                qs = qs.filter(Q(title__icontains=word) | Q(description__icontains=word) | Q(category__name__icontains=word))
        if f.get("category"):
            qs = qs.filter(category__slug=f["category"])
        if f.get("condition"):
            qs = qs.filter(condition=f["condition"])
        if f.get("free"):
            qs = qs.filter(deposit=0)
        self.date_error = ""
        try:
            start = date.fromisoformat(f["start"]) if f.get("start") else None
            end = date.fromisoformat(f["end"]) if f.get("end") else None
        except ValueError:
            start = end = None
        if start or end:
            start, end = start or end, end or start
            if end < start:
                self.date_error = "The end date is before the start date, so dates were ignored."
            else:
                qs = qs.available_between(start, end)
        else:
            qs = qs.filter(available_to__gte=date.today())
        sort = f.get("sort") if f.get("sort") in SORTS else "new"
        return qs.order_by(*SORTS[sort][1])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        f = self.filters
        params = {k: v for k, v in f.items() if v}
        current_cat = Category.objects.filter(slug=f.get("category")).first()
        ctx.update(
            filters=f, sorts={k: v[0] for k, v in SORTS.items()},
            sort_label=SORTS.get(f.get("sort") or "new", SORTS["new"])[0],
            categories=Category.objects.annotate(n=Count("items", filter=Q(items__is_active=True))),
            current_cat=current_cat, conditions=Item.Condition.choices,
            condition_label=dict(Item.Condition.choices).get(f.get("condition"), ""),
            date_error=self.date_error, has_filters=any(params.get(k) for k in ("q", "category", "condition", "start", "end", "free")),
            querystring="&".join(f"{k}={v}" for k, v in params.items()),
            saved_ids=saved_ids(self.request),
        )
        return ctx


def item_detail(request, slug):
    item = get_object_or_404(
        Item.objects.select_related("owner", "owner__profile", "category").prefetch_related("images"), slug=slug
    )
    if not item.is_active and item.owner != request.user:
        messages.info(request, "That listing is hidden by its owner right now.")
        return redirect("gear:browse")
    remember_view(request, item)
    form = None
    my_open = None
    if request.user.is_authenticated and request.user != item.owner:
        form = LoanRequestForm(item=item, borrower=request.user)
        my_open = item.loans.filter(borrower=request.user, status__in=LoanRequest.OPEN).first()
    reviews = item.reviews.select_related("reviewer", "reviewer__profile")
    agg = reviews.aggregate(n=Count("id"))
    avg = round(sum(r.rating for r in reviews) / agg["n"], 1) if agg["n"] else None
    similar = (Item.objects.active().filter(category=item.category).exclude(pk=item.pk)
               .prefetch_related("images")[:4])
    return render(request, "gear/item_detail.html", {
        "item": item, "form": form, "my_open": my_open, "reviews": reviews, "avg": avg,
        "busy": item.busy_ranges(), "similar": similar, "saved_ids": saved_ids(request),
        "recent": recently_viewed(request, exclude=item.pk)[:4],
        "pending_count": item.loans.filter(status=S.PENDING).count() if request.user == item.owner else 0,
    })


@require_POST
def toggle_save(request, pk):
    item = get_object_or_404(Item, pk=pk, is_active=True)
    if request.user.is_authenticated:
        obj, created = SavedItem.objects.get_or_create(user=request.user, item=item)
        if not created:
            obj.delete()
        saved = created
        if saved:
            log_activity(request.user, Activity.Verb.SAVED, f"Saved “{item.title}”", target=item, request=request)
    else:
        ids = request.session.get(GUEST_SAVED_KEY, [])
        saved = item.pk not in ids
        ids = ids + [item.pk] if saved else [i for i in ids if i != item.pk]
        request.session[GUEST_SAVED_KEY] = ids
        request.session["guest"] = True
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"saved": saved, "count": len(saved_ids(request))})
    messages.success(request, "Saved." if saved else "Removed from saved.")
    return redirect(request.POST.get("next") or item.get_absolute_url())


def saved_list(request):
    ids = saved_ids(request)
    items = Item.objects.active().filter(pk__in=ids).prefetch_related("images").select_related("category")
    return render(request, "gear/saved.html", {"items": items, "saved_ids": ids})


# ----- Listings (owner) ------------------------------------------------------

@login_required
def item_create(request):
    form = ItemForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.owner = request.user
        item.save()
        for i, f in enumerate(form.cleaned_data["photos"]):
            ItemImage.create_from_upload(item, f, position=i)
        log_activity(request.user, Activity.Verb.LISTED, f"Listed “{item.title}”", target=item, request=request)
        messages.success(request, f"“{item.title}” is live. Share the link or wait for requests.")
        return redirect(item)
    return render(request, "gear/item_form.html", {"form": form, "creating": True})


@login_required
def item_edit(request, slug):
    item = get_object_or_404(Item, slug=slug, owner=request.user)
    form = ItemForm(request.POST or None, request.FILES or None, instance=item, existing_count=item.images.count())
    if request.method == "POST" and form.is_valid():
        changed = [form.fields[n].label or n for n in form.changed_data if n != "photos"]
        item = form.save()
        start = item.images.count()
        photos = form.cleaned_data["photos"]
        for i, f in enumerate(photos):
            ItemImage.create_from_upload(item, f, position=start + i)
        if changed:
            log_activity(request.user, Activity.Verb.EDITED,
                         f"Edited “{item.title}”: {', '.join(str(c).lower() for c in changed)}", target=item, request=request)
        if photos:
            log_activity(request.user, Activity.Verb.UPLOADED,
                         f"Added {len(photos)} photo{'s' if len(photos) > 1 else ''} to “{item.title}”", target=item, request=request)
        messages.success(request, "Listing saved.")
        return redirect(item)
    return render(request, "gear/item_form.html", {"form": form, "item": item, "creating": False})


@login_required
@require_POST
def item_delete(request, slug):
    item = get_object_or_404(Item, slug=slug, owner=request.user)
    if item.loans.filter(status__in=[S.APPROVED, S.ACTIVE]).exists():
        messages.error(request, "This item has an approved or active loan. Finish that loan before deleting.")
        return redirect(item)
    title = item.title
    for img in item.images.all():
        img.delete()
    log_activity(request.user, Activity.Verb.REMOVED, f"Deleted the listing “{title}”", request=request)
    item.delete()
    messages.success(request, f"Deleted “{title}”.")
    return redirect("gear:dashboard")


@login_required
@require_POST
def image_action(request, pk):
    img = get_object_or_404(ItemImage, pk=pk, item__owner=request.user)
    item = img.item
    if request.POST.get("action") == "cover":
        others = list(item.images.exclude(pk=img.pk))
        img.position = 0
        img.save(update_fields=["position"])
        for i, o in enumerate(others, start=1):
            ItemImage.objects.filter(pk=o.pk).update(position=i)
        messages.success(request, "Cover photo updated.")
    elif request.POST.get("action") == "delete":
        if item.images.count() <= 1:
            messages.error(request, "A listing needs at least one photo. Upload another before removing this one.")
        else:
            img.delete()
            messages.success(request, "Photo removed.")
    return redirect("gear:item_edit", slug=item.slug)


# ----- Loans -----------------------------------------------------------------

@login_required
@require_POST
def request_loan(request, slug):
    item = get_object_or_404(Item, slug=slug, is_active=True)
    if item.owner == request.user:
        messages.error(request, "You can't borrow your own item.")
        return redirect(item)
    if item.loans.filter(borrower=request.user, status=S.PENDING).exists():
        messages.info(request, "You already have a request waiting on this item.")
        return redirect(item)
    form = LoanRequestForm(request.POST, item=item, borrower=request.user)
    if form.is_valid():
        loan = form.save()
        url = loan.get_absolute_url()
        log_activity(request.user, Activity.Verb.REQUESTED,
                     f"Requested “{item.title}” for {loan.start_date:%b} {loan.start_date.day}–{loan.end_date:%b} {loan.end_date.day}", target=loan, request=request)
        notify(item.owner, f"{request.user.get_full_name() or request.user.username} wants to borrow {item.title}",
               body=f"{loan.start_date:%b} {loan.start_date.day} – {loan.end_date:%b} {loan.end_date.day} ({loan.days} days)", url=url,
               kind=Notification.Kind.REQUEST, actor=request.user)
        if loan.message:
            Message.objects.create(loan=loan, sender=request.user, body=loan.message)
        messages.success(request, "Request sent. You'll get a notification when the owner replies.")
        return redirect(loan)
    for field, errs in form.errors.items():
        for e in errs:
            messages.error(request, e)
    return redirect(item.get_absolute_url() + "#request")


def _loan_for(request, pk):
    loan = get_object_or_404(LoanRequest.objects.select_related("item", "item__owner", "borrower"), pk=pk)
    if request.user not in (loan.borrower, loan.item.owner) and not request.user.is_staff:
        raise PermissionDenied
    return loan


@login_required
def loan_detail(request, pk):
    loan = _loan_for(request, pk)
    is_owner = request.user == loan.item.owner
    other = loan.borrower if is_owner else loan.item.owner
    loan.messages.exclude(sender=request.user).filter(read_at__isnull=True).update(read_at=timezone.now())
    Notification.objects.filter(recipient=request.user, url=loan.get_absolute_url(), is_read=False).update(is_read=True)
    timeline = Activity.objects.filter(
        content_type=ContentType.objects.get_for_model(LoanRequest), object_id=loan.pk
    ).select_related("user").order_by("created")
    return render(request, "gear/loan_detail.html", {
        "loan": loan, "is_owner": is_owner, "other": other, "timeline": timeline,
        "thread": loan.messages.select_related("sender", "sender__profile"),
        "message_form": MessageForm(), "review_form": ReviewForm() if (not is_owner and loan.can_review) else None,
    })


TRANSITIONS = {
    # action: (allowed from, new status, who, activity verb)
    "approve": ([S.PENDING], S.APPROVED, "owner", Activity.Verb.APPROVED),
    "decline": ([S.PENDING], S.DECLINED, "owner", Activity.Verb.DECLINED),
    "pickup": ([S.APPROVED], S.ACTIVE, "owner", Activity.Verb.PICKED_UP),
    "return": ([S.ACTIVE], S.RETURNED, "owner", Activity.Verb.RETURNED),
    "cancel": ([S.PENDING, S.APPROVED], S.CANCELLED, "borrower", Activity.Verb.CANCELLED),
}


@login_required
@require_POST
def loan_action(request, pk, action):
    loan = _loan_for(request, pk)
    if action not in TRANSITIONS:
        raise PermissionDenied
    allowed, new, who, verb = TRANSITIONS[action]
    actor_ok = (who == "owner" and request.user == loan.item.owner) or (who == "borrower" and request.user == loan.borrower)
    if not actor_ok:
        raise PermissionDenied
    if loan.status not in allowed:
        messages.error(request, f"This request is already “{loan.get_status_display().lower()}”.")
        return redirect(loan)
    if action == "approve" and loan.overlaps().exists():
        messages.error(request, "Those dates now clash with another approved loan. Decline this one or ask for new dates.")
        return redirect(loan)

    now = timezone.now()
    loan.status = new
    loan.owner_note = request.POST.get("note", "")[:300] or loan.owner_note
    if action in ("approve", "decline"):
        loan.decided_at = now
    elif action == "pickup":
        loan.picked_up_at = now
    elif action == "return":
        loan.returned_at = now
    loan.save()

    item = loan.item
    lines = {
        "approve": (f"Approved {loan.borrower.username}'s request for “{item.title}”",
                    loan.borrower, f"Your request for {item.title} was approved", Notification.Kind.APPROVED,
                    f"Pick it up at {item.pickup_location} on {loan.start_date:%b} {loan.start_date.day}."),
        "decline": (f"Declined {loan.borrower.username}'s request for “{item.title}”",
                    loan.borrower, f"Your request for {item.title} was declined", Notification.Kind.DECLINED,
                    loan.owner_note or "Try other dates or a similar item."),
        "pickup": (f"Handed “{item.title}” to {loan.borrower.username}",
                   loan.borrower, f"Enjoy the {item.title}", Notification.Kind.SYSTEM,
                   f"Please return it by {loan.end_date:%a %b} {loan.end_date.day}."),
        "return": (f"Marked “{item.title}” returned by {loan.borrower.username}",
                   loan.borrower, f"{item.title} marked as returned", Notification.Kind.RETURNED,
                   "Thanks for borrowing responsibly. Leave a review for the owner."),
        "cancel": (f"Cancelled the request for “{item.title}”",
                   item.owner, f"{loan.borrower.username} cancelled their request for {item.title}",
                   Notification.Kind.DECLINED, ""),
    }
    desc, recipient, title, kind, body = lines[action]
    log_activity(request.user, verb, desc, target=loan, request=request)
    notify(recipient, title, body=body, url=loan.get_absolute_url(), kind=kind, actor=request.user)

    if action == "approve":
        # Any other pending requests for the same dates can't happen now.
        clashing = LoanRequest.objects.filter(
            item=item, status=S.PENDING, start_date__lte=loan.end_date, end_date__gte=loan.start_date,
        ).exclude(pk=loan.pk)
        for other in clashing:
            other.status, other.decided_at = S.DECLINED, now
            other.owner_note = "Those dates were booked by someone else."
            other.save()
            notify(other.borrower, f"Your request for {item.title} was declined",
                   body="Those dates were booked by someone else.", url=other.get_absolute_url(),
                   kind=Notification.Kind.DECLINED)

    messages.success(request, {
        "approve": "Request approved. The borrower has been notified.",
        "decline": "Request declined.",
        "pickup": "Marked as handed over. The loan is now active.",
        "return": "Marked as returned. Thanks for lending!",
        "cancel": "Request cancelled.",
    }[action])
    return redirect(loan)


@login_required
@require_POST
def send_message(request, pk):
    loan = _loan_for(request, pk)
    form = MessageForm(request.POST, request.FILES)
    if form.is_valid():
        msg = form.save(commit=False)
        msg.loan, msg.sender = loan, request.user
        msg.save()
        other = loan.borrower if request.user == loan.item.owner else loan.item.owner
        log_activity(request.user, Activity.Verb.MESSAGED, f"Messaged {other.username} about “{loan.item.title}”",
                     target=loan, request=request)
        notify(other, f"New message from {request.user.get_full_name() or request.user.username}",
               body=msg.body[:120], url=loan.get_absolute_url(), kind=Notification.Kind.MESSAGE, actor=request.user)
    else:
        for errs in form.errors.values():
            for e in errs:
                messages.error(request, e)
    return redirect(loan.get_absolute_url() + "#thread")


@login_required
@require_POST
def leave_review(request, pk):
    loan = _loan_for(request, pk)
    if request.user != loan.borrower or not loan.can_review:
        messages.error(request, "You can review a loan once the item has been returned.")
        return redirect(loan)
    form = ReviewForm(request.POST)
    if form.is_valid():
        r = form.save(commit=False)
        r.loan, r.item, r.reviewer, r.reviewee = loan, loan.item, request.user, loan.item.owner
        r.save()
        log_activity(request.user, Activity.Verb.REVIEWED, f"Rated “{loan.item.title}” {r.rating}/5", target=loan, request=request)
        notify(loan.item.owner, f"{request.user.username} left a {r.rating}-star review",
               body=r.comment[:120], url=loan.item.get_absolute_url() + "#reviews",
               kind=Notification.Kind.REVIEW, actor=request.user)
        messages.success(request, "Thanks — your review is posted.")
    return redirect(loan)


# ----- Dashboard -------------------------------------------------------------

@login_required
def dashboard(request):
    u = request.user
    incoming = (LoanRequest.objects.filter(item__owner=u, status=S.PENDING)
                .select_related("item", "borrower", "borrower__profile").prefetch_related("item__images"))
    lending = (LoanRequest.objects.filter(item__owner=u, status__in=[S.APPROVED, S.ACTIVE])
               .select_related("item", "borrower").prefetch_related("item__images").order_by("end_date"))
    borrowing = (LoanRequest.objects.filter(borrower=u, status__in=LoanRequest.OPEN)
                 .select_related("item", "item__owner").prefetch_related("item__images").order_by("start_date"))
    to_review = (LoanRequest.objects.filter(borrower=u, status=S.RETURNED, review__isnull=True)
                 .select_related("item")[:3])
    listings = (Item.objects.filter(owner=u).with_stats().select_related("category")
                .prefetch_related("images").annotate(pending=Count("loans", filter=Q(loans__status=S.PENDING))))
    unread_threads = (Message.objects.filter(read_at__isnull=True).exclude(sender=u)
                      .filter(Q(loan__borrower=u) | Q(loan__item__owner=u)).values("loan").distinct().count())

    last_visit = None
    raw = request.COOKIES.get("gs_last_visit")
    if raw:
        try:
            last_visit = datetime.fromisoformat(raw)
        except ValueError:
            pass

    return render(request, "gear/dashboard.html", {
        "incoming": incoming, "lending": lending, "borrowing": borrowing, "listings": listings,
        "to_review": to_review, "unread_threads": unread_threads, "last_visit": last_visit,
        "recent": recently_viewed(request)[:4],
        "lent_total": LoanRequest.objects.filter(item__owner=u, status=S.RETURNED).count(),
    })
