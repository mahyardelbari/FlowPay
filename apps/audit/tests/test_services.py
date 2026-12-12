from decimal import Decimal

from django.test import TestCase

from apps.audit.models import AuditLog
from apps.audit.services import AuditAction
from apps.transactions.services import (
    InsufficientFunds,
    TransactionService,
)
from apps.users.serializers import RegisterSerializer
from apps.wallets.models import Wallet
from apps.wallets.services import WalletService

from common.tests.helpers import (
    make_user,
    make_wallet,
)


# ---------------------------------------------------------------------
# Wallet Audit Tests
# ---------------------------------------------------------------------

class WalletAuditTests(TestCase):

    def test_get_user_wallet_logs_creation_only_once(self):
        user = make_user("w@example.com")

        wallet1 = WalletService.get_user_wallet(user)
        wallet2 = WalletService.get_user_wallet(user)

        self.assertEqual(wallet1.pk, wallet2.pk)

        logs = AuditLog.objects.filter(
            action=AuditAction.WALLET_CREATED,
            actor=user,
        )

        self.assertEqual(logs.count(), 1)

    def test_registration_logs_wallet_creation(self):
        serializer = RegisterSerializer(
            data={
                "email": "reg@example.com",
                "first_name": "Test",
                "last_name": "User",
                "password": "StrongPassword123!",
                "password_confirm": "StrongPassword123!",
            }
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

        user = serializer.save()

        self.assertTrue(
            Wallet.objects.filter(user=user).exists()
        )

        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditAction.WALLET_CREATED,
                actor=user,
            ).count(),
            1,
        )

        wallet = Wallet.objects.get(user=user)

        log = AuditLog.objects.get(
            action=AuditAction.WALLET_CREATED,
            actor=user,
        )

        self.assertEqual(log.entity_type, "Wallet")
        self.assertEqual(log.entity_id, str(wallet.pk))


# ---------------------------------------------------------------------
# Transaction Audit Tests
# ---------------------------------------------------------------------

class TransactionAuditTests(TestCase):

    def setUp(self):
        self.user = make_user("sender@example.com")
        self.receiver_user = make_user("receiver@example.com")

        self.sender = make_wallet(self.user, "1000.00")
        self.receiver = make_wallet(self.receiver_user)

    def test_transfer_creation_is_logged_once_even_if_retried(self):
        for _ in range(2):
            tx = TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("100.00"),
                idempotency_key="audit-dup",
            )

        logs = AuditLog.objects.filter(
            action=AuditAction.TRANSACTION_CREATED,
        )

        self.assertEqual(logs.count(), 1)

        log = logs.get()

        self.assertEqual(log.actor, self.user)
        self.assertEqual(log.entity_id, str(tx.reference))
        self.assertEqual(log.metadata["amount"], "100.00")

    def test_failed_transaction_is_logged_with_reason(self):
        with self.assertRaises(InsufficientFunds):
            TransactionService.withdraw(
                requested_by=self.user,
                amount=Decimal("5000.00"),
                idempotency_key="audit-fail",
            )

        log = AuditLog.objects.get(
            action=AuditAction.TRANSACTION_FAILED,
        )

        self.assertEqual(log.actor, self.user)
        self.assertIn("Insufficient", log.metadata["reason"])

        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditAction.TRANSACTION_CREATED,
            ).count(),
            1,
        )

    def test_success_does_not_create_failed_log(self):
        TransactionService.deposit(
            requested_by=self.user,
            amount=Decimal("10.00"),
            idempotency_key="audit-ok",
        )

        self.assertFalse(
            AuditLog.objects.filter(
                action=AuditAction.TRANSACTION_FAILED,
            ).exists()
        )