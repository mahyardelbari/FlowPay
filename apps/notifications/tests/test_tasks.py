from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from apps.notifications.models import Notification
from apps.notifications.services import NotificationService
from apps.transactions.services import TransactionService

from common.tests.helpers import make_user, make_wallet


class EmailDeliveryAttemptTests(TestCase):
    """
    Tests the Celery-agnostic retry decision logic directly (plain
    Python calls, no Celery involved at all). Whether Celery actually
    requeues and re-executes a task after self.retry() is Celery's
    own, already-tested behavior — not something we re-verify here.
    """

    def setUp(self):
        self.user = make_user("sender2@example.com")
        self.receiver_user = make_user("receiver2@example.com")
        make_wallet(self.user, "1000.00")
        make_wallet(self.receiver_user)

        self.tx = TransactionService.deposit(
            requested_by=self.user,
            amount=Decimal("50.00"),
            idempotency_key="attempt-test-1",
        )
        self.notification = NotificationService.create_notification_for_transaction(
            self.tx.pk
        )

    @patch("apps.notifications.services.NotificationService._send_simulated_email")
    def test_success_marks_notification_sent(self, mock_send):
        NotificationService.handle_email_delivery_attempt(
            self.tx.pk, current_retry=0, max_retries=3
        )

        self.notification.refresh_from_db()
        self.assertEqual(
            self.notification.email_status, Notification.EmailStatus.SENT
        )
        mock_send.assert_called_once()

    @patch("apps.notifications.services.NotificationService._send_simulated_email")
    def test_failure_before_last_attempt_does_not_mark_failed(self, mock_send):
        mock_send.side_effect = RuntimeError("SMTP timeout")

        with self.assertRaises(RuntimeError):
            NotificationService.handle_email_delivery_attempt(
                self.tx.pk, current_retry=0, max_retries=3
            )

        self.notification.refresh_from_db()
        self.assertEqual(
            self.notification.email_status, Notification.EmailStatus.PENDING
        )

    @patch("apps.notifications.services.NotificationService._send_simulated_email")
    def test_failure_on_last_attempt_marks_notification_failed(self, mock_send):
        mock_send.side_effect = RuntimeError("SMTP down")

        with self.assertRaises(RuntimeError):
            NotificationService.handle_email_delivery_attempt(
                self.tx.pk, current_retry=3, max_retries=3
            )

        self.notification.refresh_from_db()
        self.assertEqual(
            self.notification.email_status, Notification.EmailStatus.FAILED
        )

    @patch("apps.notifications.services.NotificationService._send_simulated_email")
    def test_email_failure_never_affects_the_financial_transaction(self, mock_send):
        mock_send.side_effect = RuntimeError("SMTP down")

        with self.assertRaises(RuntimeError):
            NotificationService.handle_email_delivery_attempt(
                self.tx.pk, current_retry=3, max_retries=3
            )

        self.tx.refresh_from_db()
        self.assertEqual(self.tx.status, self.tx.Status.SUCCESS)