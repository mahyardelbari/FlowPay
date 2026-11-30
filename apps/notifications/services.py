import logging

from django.db import IntegrityError
from django.utils import timezone

from .models import Notification
logger = logging.getLogger("flowpay.notifications")




class SimulatedEmailDeliveryError(Exception):
    pass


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
        )# class NotificationService:

#     @staticmethod
#     def _send_simulated_email(user, title, message):
#         """
#         Stand-in for a real email provider (SES, SendGrid, ...).
#         Replace only this method later; nothing else needs to change.
#         In tests, patch this method to simulate a delivery failure.
#         """
#         logger.info(
#             "email.simulated_send",
#             extra={"to": user.email, "title": title},
#         )

#     @classmethod
#     def notify_transaction_success(cls, transaction_id):
#         """
#         Called via transaction.on_commit after a financial transaction
#         has already been committed as SUCCESS. Must NEVER raise: a
#         failure here must never be able to undo or mark the already
#         successful money movement as failed.
#         """
#         # Local import avoids a circular import with apps.transactions.
#         from apps.transactions.models import Transaction

#         try:
#             tx = Transaction.objects.select_related(
#                 "requested_by"
#             ).get(pk=transaction_id)

#             if tx.status != Transaction.Status.SUCCESS:
#                 return None

#             user = tx.requested_by
#             title = "Transaction successful"
#             message = cls._build_message(tx)

#             try:
#                 notification, created = Notification.objects.get_or_create(
#                     transaction=tx,
#                     defaults={
#                         "user": user,
#                         "title": title,
#                         "message": message,
#                         "email_status": Notification.EmailStatus.PENDING,
#                     },
#                 )
#             except IntegrityError:
#                 # Lost a race with a concurrent call for the same
#                 # transaction; the other call already created it.
#                 notification = Notification.objects.get(transaction=tx)
#                 created = False

#             if not created:
#                 return notification

#             try:
#                 cls._send_simulated_email(user, title, message)
#             except Exception as exc:
#                 logger.error(
#                     "email.send_failed",
#                     extra={
#                         "transaction_id": transaction_id,
#                         "error": str(exc),
#                     },
#                 )
#                 notification.email_status = Notification.EmailStatus.FAILED
#                 notification.save(
#                     update_fields=["email_status", "updated_at"]
#                 )
#                 return notification

#             notification.email_status = Notification.EmailStatus.SENT
#             notification.email_sent_at = timezone.now()
#             notification.save(
#                 update_fields=["email_status", "email_sent_at", "updated_at"]
#             )
#             return notification

#         except Exception:
#             # Absolute safety net: whatever goes wrong here must not
#             # propagate back into the request/response cycle, since
#             # the financial transaction has already succeeded.
#             logger.exception(
#                 "notification.post_commit_failed",
#                 extra={"transaction_id": transaction_id},
#             )
#             return None

#     @staticmethod
#     def _build_message(tx):
#         wallet = tx.sender_wallet or tx.receiver_wallet
#         currency = wallet.currency if wallet else ""

#         return (
#             f"Your {tx.get_transaction_type_display().lower()} of "
#             f"{tx.amount} {currency} was successful. "
#             f"Reference: {tx.reference}."
#         )