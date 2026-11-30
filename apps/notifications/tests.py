from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.notifications.models import Notification
from apps.notifications.services import NotificationService
from apps.transactions.services import InsufficientFunds, TransactionService
from apps.users.models import User
from apps.wallets.models import Wallet


def make_user(email):
    return User.objects.create_user(
        email=email,
        password="StrongPassword123!",
    )


def make_wallet(user, balance="0.00"):
    return Wallet.objects.create(user=user, balance=Decimal(balance))


# Note: no @override_settings here. CELERY_TASK_ALWAYS_EAGER is turned
# on globally by settings.py whenever "test" is in sys.argv — see the
# TESTING flag in config/settings/base.py. Celery reads its config
# once at import time, so toggling it per-test via override_settings
# would have no effect.
class TransactionNotificationTests(TestCase):

    def setUp(self):
        self.user = make_user("sender@example.com")
        self.receiver_user = make_user("receiver@example.com")
        self.sender = make_wallet(self.user, "1000.00")
        self.receiver = make_wallet(self.receiver_user)

    def test_successful_transfer_creates_one_notification(self):
        with self.captureOnCommitCallbacks(execute=True):
            tx = TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("100.00"),
                idempotency_key="notif-success",
            )

        notification = Notification.objects.get(transaction=tx)

        self.assertEqual(notification.user, self.user)
        self.assertEqual(
            notification.email_status,
            Notification.EmailStatus.SENT,
        )
        self.assertIsNotNone(notification.email_sent_at)
        self.assertIn(str(tx.reference), notification.message)

    def test_failed_transaction_does_not_create_notification(self):
        with self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(InsufficientFunds):
                TransactionService.withdraw(
                    requested_by=self.user,
                    amount=Decimal("5000.00"),
                    idempotency_key="notif-fail",
                )

        self.assertEqual(Notification.objects.count(), 0)

    def test_calling_create_notification_twice_does_not_duplicate(self):
        with self.captureOnCommitCallbacks(execute=True):
            tx = TransactionService.deposit(
                requested_by=self.user,
                amount=Decimal("20.00"),
                idempotency_key="notif-dup",
            )

        NotificationService.create_notification_for_transaction(tx.pk)
        NotificationService.create_notification_for_transaction(tx.pk)

        self.assertEqual(
            Notification.objects.filter(transaction=tx).count(),
            1,
        )

    def test_duplicate_idempotent_request_does_not_duplicate_notification(self):
        with self.captureOnCommitCallbacks(execute=True):
            TransactionService.deposit(
                requested_by=self.user,
                amount=Decimal("10.00"),
                idempotency_key="notif-idempotent",
            )

        with self.captureOnCommitCallbacks(execute=True):
            TransactionService.deposit(
                requested_by=self.user,
                amount=Decimal("10.00"),
                idempotency_key="notif-idempotent",
            )

        self.assertEqual(Notification.objects.count(), 1)


class EmailDeliveryAttemptTests(TestCase):
    """
    Tests the Celery-agnostic retry decision logic directly (plain
    Python calls, no Celery involved at all). This is deliberately NOT
    tested through the Celery task: whether Celery actually requeues
    and re-executes a task after self.retry() is Celery's own,
    already-tested behavior — not something we need to re-verify.
    What IS ours to verify is: "once we've used up all allowed
    attempts, do we correctly give up and mark the notification as
    permanently failed, without touching the financial transaction?"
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

        self.sender.refresh_from_db() if hasattr(self, "sender") else None


class NotificationListEndpointTests(TestCase):

    def setUp(self):
        self.user_a = make_user("a@example.com")
        self.user_b = make_user("b@example.com")
        self.wallet_a = make_wallet(self.user_a, "1000.00")
        self.wallet_b = make_wallet(self.user_b)

        with self.captureOnCommitCallbacks(execute=True):
            TransactionService.transfer(
                requested_by=self.user_a,
                receiver_wallet_id=self.wallet_b.pk,
                amount=Decimal("100.00"),
                idempotency_key="list-test",
            )

        self.url = reverse("notification-list")

    def client_for(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def test_user_sees_own_notification(self):
        response = self.client_for(self.user_a).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_other_user_does_not_see_it(self):
        response = self.client_for(self.user_b).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_unauthenticated_request_is_rejected(self):
        response = self.client_for().get(self.url)
        self.assertIn(response.status_code, (401, 403))