from django.contrib import admin

from .models import Activity, Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("created", "recipient", "kind", "title", "is_read")
    list_filter = ("kind", "is_read")
    search_fields = ("title", "recipient__username")


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ("created", "user", "verb", "description", "ip_address")
    list_filter = ("verb",)
    search_fields = ("description", "user__username")
    readonly_fields = [f.name for f in Activity._meta.fields]
