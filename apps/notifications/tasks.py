import logging

from celery import shared_task

logger = logging.getLogger("flowpay.notifications")


@shared_task(bind=True, max_retries=3)
def send_transaction_email(self, transaction_id):
    from .services import NotificationService

    try:
        NotificationService.handle_email_delivery_attempt(
            transaction_id,
            current_retry=self.request.retries,
            max_retries=self.max_retries,
        )
    except Exception as exc:
        if self.request.retries >= self.max_retries:
            # Already marked FAILED by handle_email_delivery_attempt;
            # give up instead of asking Celery to retry again.
            raise
        raise self.retry(exc=exc, countdown=2 ** self.request.retries)