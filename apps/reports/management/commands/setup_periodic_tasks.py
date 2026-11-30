from django.core.management.base import BaseCommand
from django_celery_beat.models import CrontabSchedule, PeriodicTask


class Command(BaseCommand):
    help = "Creates the daily report periodic task (idempotent)."

    def handle(self, *args, **options):
        schedule, _ = CrontabSchedule.objects.get_or_create(
            minute="5",
            hour="0",
            day_of_week="*",
            day_of_month="*",
            month_of_year="*",
        )

        _, created = PeriodicTask.objects.update_or_create(
            name="daily-report",
            defaults={
                "crontab": schedule,
                "task": "apps.reports.tasks.generate_daily_report",
                "enabled": True,
            },
        )

        if created:
            self.stdout.write(
                self.style.SUCCESS("Daily report task created.")
            )
        else:
            self.stdout.write(
                self.style.SUCCESS("Daily report task updated.")
            )