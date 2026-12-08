"""
Run daily (cron / Task Scheduler):  python manage.py send_due_reminders
Notifies borrowers whose loan is due tomorrow, and both sides when a loan is overdue.
"""
from datetime import date, timedelta

from django.core.mail import send_mail
from django.core.management.base import BaseCommand

from core.models import Notification
from core.utils import notify
from gear.models import LoanRequest


class Command(BaseCommand):
    help = "Send due-tomorrow and overdue notifications."

    def handle(self, *args, **kwargs):
        today = date.today()
        sent = 0
        for loan in LoanRequest.objects.filter(status=LoanRequest.Status.ACTIVE).select_related("item", "borrower", "item__owner"):
            if loan.end_date == today + timedelta(days=1):
                title = f"{loan.item.title} is due back tomorrow"
                body = f"Return it to {loan.item.owner.first_name or loan.item.owner.username} at {loan.item.pickup_location}."
                recipients = [loan.borrower]
            elif loan.end_date < today:
                title = f"{loan.item.title} is overdue"
                body = f"It was due {loan.end_date:%b} {loan.end_date.day}. Use the loan thread to agree a return time."
                recipients = [loan.borrower, loan.item.owner]
            else:
                continue
            for r in recipients:
                already = Notification.objects.filter(recipient=r, title=title, created__date=today).exists()
                if already:
                    continue
                notify(r, title, body=body, url=loan.get_absolute_url(), kind=Notification.Kind.REMINDER)
                if r.email and r.profile.email_notifications:
                    send_mail(title, body, None, [r.email], fail_silently=True)
                sent += 1
        self.stdout.write(self.style.SUCCESS(f"Sent {sent} reminder(s)."))
