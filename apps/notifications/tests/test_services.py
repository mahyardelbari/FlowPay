from decimal import Decimal

from django.test import TestCase

from apps.notifications.models import Notification
from apps.notifications.services import NotificationService
from apps.transactions.services import InsufficientFunds, TransactionService

from common.tests.helpers import make_user, make_wallet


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