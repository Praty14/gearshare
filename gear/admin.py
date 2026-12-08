from django.contrib import admin
from django.utils.html import format_html

from .models import Category, Item, ItemImage, LoanRequest, Message, Review, SavedItem


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "icon")
    prepopulated_fields = {"slug": ("name",)}


class ItemImageInline(admin.TabularInline):
    model = ItemImage
    extra = 0
    fields = ("preview", "image", "position", "alt_text")
    readonly_fields = ("preview",)

    @admin.display(description="Preview")
    def preview(self, obj):
        return format_html('<img src="{}" style="height:60px;border-radius:4px">', obj.thumb_url) if obj.pk else ""


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "category", "condition", "is_active", "available_from", "available_to", "view_count")
    list_filter = ("is_active", "category", "condition")
    search_fields = ("title", "description", "owner__username")
    prepopulated_fields = {"slug": ("title",)}
    inlines = [ItemImageInline]
    actions = ["hide", "show"]

    @admin.action(description="Hide selected listings (moderation)")
    def hide(self, request, qs):
        qs.update(is_active=False)

    @admin.action(description="Show selected listings")
    def show(self, request, qs):
        qs.update(is_active=True)


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0


@admin.register(LoanRequest)
class LoanRequestAdmin(admin.ModelAdmin):
    list_display = ("item", "borrower", "start_date", "end_date", "status", "created")
    list_filter = ("status",)
    search_fields = ("item__title", "borrower__username")
    inlines = [MessageInline]


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("item", "reviewer", "reviewee", "rating", "created")
    list_filter = ("rating",)


admin.site.register(SavedItem)
