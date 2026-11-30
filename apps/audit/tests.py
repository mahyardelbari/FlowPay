
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.audit.services import AuditAction, AuditService
from apps.transactions.services import (
    InsufficientFunds,
    TransactionService,
    WalletUnavailable,
)
from apps.users.models import User
from apps.users.serializers import RegisterSerializer
from apps.wallets.models import Wallet
from apps.wallets.services import WalletService


LOGIN_URL = "/api/v1/auth/login/"


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------

def make_user(email, role=None):
    user = User.objects.create_user(
        email=email,
        password="StrongPassword123!",
    )

    if role:
        user.role = role
        user.save(update_fields=["role"])

    return user


def make_wallet(user, balance="0.00"):
    return Wallet.objects.create(
        user=user,
        balance=Decimal(balance),
    )


def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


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


# ---------------------------------------------------------------------
# Wallet Block Audit Tests
# ---------------------------------------------------------------------

class WalletBlockAuditTests(TestCase):

    def setUp(self):
        self.admin = make_user(
            "admin@example.com",
            User.Role.ADMIN,
        )

        self.user = make_user("user@example.com")
        self.wallet = make_wallet(self.user, "100.00")

        self.url = reverse(
            "admin-wallet-block",
            kwargs={"wallet_id": self.wallet.pk},
        )

    def test_admin_can_block_wallet_and_it_is_logged(self):
        response = auth_client(self.admin).post(self.url)

        self.assertEqual(response.status_code, 200)

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.status,
            Wallet.Status.FROZEN,
        )

        log = AuditLog.objects.get(
            action=AuditAction.WALLET_BLOCKED,
        )

        self.assertEqual(log.actor, self.admin)
        self.assertEqual(log.entity_id, str(self.wallet.pk))
        self.assertEqual(log.ip_address, "127.0.0.1")

    def test_blocking_twice_logs_once(self):
        client = auth_client(self.admin)

        client.post(self.url)
        client.post(self.url)

        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditAction.WALLET_BLOCKED,
            ).count(),
            1,
        )

    def test_regular_user_cannot_block_wallet(self):
        response = auth_client(self.user).post(self.url)

        self.assertEqual(response.status_code, 403)

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.status,
            Wallet.Status.ACTIVE,
        )

        self.assertFalse(
            AuditLog.objects.filter(
                action=AuditAction.WALLET_BLOCKED,
            ).exists()
        )

    def test_blocked_wallet_cannot_send_money(self):
        auth_client(self.admin).post(self.url)

        other = make_wallet(
            make_user("o@example.com")
        )

        with self.assertRaises(WalletUnavailable):
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=other.pk,
                amount=Decimal("10.00"),
                idempotency_key="blocked-send",
            )

    def test_block_unknown_wallet_returns_404(self):
        url = reverse(
            "admin-wallet-block",
            kwargs={"wallet_id": 999999},
        )

        response = auth_client(self.admin).post(url)

        self.assertEqual(response.status_code, 404)


# ---------------------------------------------------------------------
# Login Audit Tests
# ---------------------------------------------------------------------

class LoginAuditTests(TestCase):

    def setUp(self):
        cache.clear()

        self.user = make_user("login@example.com")

    def test_failed_login_is_logged_without_password(self):
        response = APIClient().post(
            LOGIN_URL,
            {
                "email": "login@example.com",
                "password": "wrong-pass-xyz",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 401)

        log = AuditLog.objects.get(
            action=AuditAction.LOGIN_FAILED,
        )

        self.assertEqual(log.actor, self.user)
        self.assertEqual(
            log.metadata["email"],
            "login@example.com",
        )
        self.assertEqual(log.ip_address, "127.0.0.1")

        self.assertNotIn(
            "wrong-pass-xyz",
            str(log.metadata),
        )

    def test_failed_login_for_unknown_email_is_logged_without_actor(self):
        response = APIClient().post(
            LOGIN_URL,
            {
                "email": "ghost@example.com",
                "password": "whatever123",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 401)

        log = AuditLog.objects.get(
            action=AuditAction.LOGIN_FAILED,
        )

        self.assertIsNone(log.actor)
        self.assertEqual(log.entity_id, "")

    def test_successful_login_is_not_logged_as_failed(self):
        response = APIClient().post(
            LOGIN_URL,
            {
                "email": "login@example.com",
                "password": "StrongPassword123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            AuditLog.objects.filter(
                action=AuditAction.LOGIN_FAILED,
            ).exists()
        )


# ---------------------------------------------------------------------
# Audit Log Endpoint Tests
# ---------------------------------------------------------------------

class AuditLogEndpointTests(TestCase):

    def setUp(self):
        self.admin = make_user(
            "admin@example.com",
            User.Role.ADMIN,
        )

        self.user = make_user("user@example.com")

        self.url = reverse("admin-audit-logs")

        AuditService.log(
            action="A",
            entity_type="X",
            actor=self.user,
        )

        AuditService.log(
            action="B",
            entity_type="X",
            actor=self.user,
        )

    def test_admin_can_list_logs(self):
        response = auth_client(self.admin).get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)

    def test_admin_can_filter_by_action(self):
        response = auth_client(self.admin).get(
            self.url,
            {"action": "A"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_regular_user_cannot_list_logs(self):
        response = auth_client(self.user).get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_anonymous_cannot_list_logs(self):
        response = APIClient().get(self.url)

        self.assertIn(
            response.status_code,
            (401, 403),
        )


# ---------------------------------------------------------------------
# Audit Log Immutability Tests
# ---------------------------------------------------------------------

class AuditLogImmutabilityTests(TestCase):

    def test_audit_log_cannot_be_updated_or_deleted(self):
        log = AuditService.log(
            action="A",
            entity_type="X",
        )

        log.action = "TAMPERED"

        with self.assertRaises(ValueError):
            log.save()

        with self.assertRaises(ValueError):
            log.delete()

        log.refresh_from_db()

        self.assertEqual(log.action, "A")
