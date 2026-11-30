import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger("flowpay.reports")


@shared_task(bind=True, max_retries=3)
def generate_daily_report(self, target_date=None):
    from .services import ReportService

    if target_date is None:
        target_date = (timezone.localtime() - timedelta(days=1)).date()
    else:
        target_date = timezone.datetime.fromisoformat(target_date).date()

    try:
        report = ReportService.full_report(
            date_from=target_date, date_to=target_date
        )
    except Exception as exc:
        logger.warning(
            "daily_report.generation_failed",
            extra={"date": str(target_date), "attempt": self.request.retries},
        )
        raise self.retry(exc=exc, countdown=2 ** self.request.retries)

    logger.info(
        "daily_report.generated",
        extra={"date": str(target_date), "summary": report["summary"]},
    )

    # The report itself is already generated and considered complete
    # at this point. A failure to notify admins must never make this
    # task fail or retry — so the protection lives HERE, at the call
    # site, not inside _notify_admins_simulated (which tests may
    # replace wholesale with a mock, bypassing any internal guard).
    try:
        _notify_admins_simulated(target_date, report)
    except Exception:
        logger.exception(
            "daily_report.email_simulated_send_failed",
            extra={"date": str(target_date)},
        )

    return {"date": str(target_date), "summary": report["summary"]}


def _notify_admins_simulated(target_date, report):
    logger.info(
        "daily_report.email_simulated_send",
        extra={"date": str(target_date)},
    )