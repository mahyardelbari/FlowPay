import logging

from django.db import IntegrityError
from django.utils import timezone

from .models import Notification

logger = logging.getLogger("flowpay.notifications")


class SimulatedEmailDeliveryError(Exception):
    pass


class NotificationService:

    @staticmethod
    def _send_simulated_email(user, title, message):
        logger.info(
            "email.simulated_send",
            extra={"to": user.email, "title": title},
        )
        # Example of where a real provider failure would raise:
        # raise SimulatedEmailDeliveryError("SMTP timeout")

    @classmethod
    def create_notification_for_transaction(cls, transaction_id):
        from apps.transactions.models import Transaction

        try:
            tx = Transaction.objects.select_related("requested_by").get(
                pk=transaction_id
            )
        except Transaction.DoesNotExist:
            return None

        if tx.status != Transaction.Status.SUCCESS:
            return None

        try:
            notification, _ = Notification.objects.get_or_create(
                transaction=tx,
                defaults={
                    "user": tx.requested_by,
                    "title": "Transaction successful",
                    "message": cls._build_message(tx),
                },
            )
        except IntegrityError:
            notification = Notification.objects.get(transaction=tx)

        return notification

    @staticmethod
    def _build_message(tx):
        wallet = tx.sender_wallet or tx.receiver_wallet
        currency = wallet.currency if wallet else ""

        return (
            f"Your {tx.get_transaction_type_display().lower()} of "
            f"{tx.amount} {currency} was successful. "
            f"Reference: {tx.reference}."
        )

    @classmethod
    def send_email_for_transaction(cls, transaction_id):
        notification = Notification.objects.filter(
            transaction_id=transaction_id
        ).select_related("user").first()

        if notification is None:
            return

        cls._send_simulated_email(
            notification.user, notification.title, notification.message
        )

        notification.email_status = Notification.EmailStatus.SENT
        notification.email_sent_at = timezone.now()
        notification.save(
            update_fields=["email_status", "email_sent_at", "updated_at"]
        )

    @classmethod
    def handle_email_delivery_attempt(cls, transaction_id, current_retry, max_retries):
        """
        Celery-agnostic decision logic, kept separate from the task
        itself so it can be unit-tested directly and deterministically,
        without depending on Celery's own (version-sensitive) retry
        looping. Raises on failure so the caller (the Celery task)
        can decide whether to ask for another attempt.
        """
        try:
            cls.send_email_for_transaction(transaction_id)
        except Exception as exc:
            logger.warning(
                "notification.email_delivery_failed",
                extra={
                    "transaction_id": transaction_id,
                    "attempt": current_retry,
                    "error": str(exc),
                },
            )
            if current_retry >= max_retries:
                cls.mark_email_permanently_failed(transaction_id, reason=str(exc))
            raise

    @staticmethod
    def mark_email_permanently_failed(transaction_id, reason=""):
        Notification.objects.filter(transaction_id=transaction_id).update(
            email_status=Notification.EmailStatus.FAILED,
        )