from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditAction, AuditLog
from apps.users.models import User
from apps.wallets.models import Wallet
from unittest.mock import patch
from common.tests.helpers import (
    make_user,
    make_wallet,
    auth_client,
)


class AdminWalletStatusViewTests(TestCase):

    def setUp(self):
        self.admin = make_user("admin@example.com", User.Role.ADMIN)
        self.user = make_user("user@example.com")
        self.wallet = make_wallet(self.user, "100.00")
        self.url = reverse(
            "admin-wallet-status", kwargs={"wallet_id": self.wallet.pk}
        )

    def test_admin_can_freeze_wallet(self):
        response = auth_client(self.admin).post(
            self.url, {"action": "freeze"}, format="json"
        )
        self.assertEqual(response.status_code, 200)

        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.status, Wallet.Status.FROZEN)

        log = AuditLog.objects.get(action=AuditAction.WALLET_BLOCKED)
        self.assertEqual(log.actor, self.admin)
        self.assertEqual(log.entity_id, str(self.wallet.pk))

    def test_admin_can_unfreeze_wallet(self):
        self.wallet.status = Wallet.Status.FROZEN
        self.wallet.save(update_fields=["status"])

        response = auth_client(self.admin).post(
            self.url, {"action": "unfreeze"}, format="json"
        )
        self.assertEqual(response.status_code, 200)

        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.status, Wallet.Status.ACTIVE)

        log = AuditLog.objects.get(action=AuditAction.WALLET_UNBLOCKED)
        self.assertEqual(log.actor, self.admin)

    def test_invalid_action_returns_400(self):
        response = auth_client(self.admin).post(
            self.url, {"action": "delete"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_freezing_twice_logs_only_once(self):
        client = auth_client(self.admin)
        client.post(self.url, {"action": "freeze"}, format="json")
        client.post(self.url, {"action": "freeze"}, format="json")

        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditAction.WALLET_BLOCKED
            ).count(),
            1,
        )

    def test_regular_user_cannot_change_wallet_status(self):
        response = auth_client(self.user).post(
            self.url, {"action": "freeze"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_cannot_change_wallet_status(self):
        response = APIClient().post(
            self.url, {"action": "freeze"}, format="json"
        )
        self.assertIn(response.status_code, (401, 403))

    def test_closed_wallet_cannot_be_frozen(self):
        self.wallet.status = Wallet.Status.CLOSED
        self.wallet.save(update_fields=["status"])

        response = auth_client(self.admin).post(
            self.url, {"action": "freeze"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_unknown_wallet_returns_404(self):
        url = reverse("admin-wallet-status", kwargs={"wallet_id": 999999})
        response = auth_client(self.admin).post(
            url, {"action": "freeze"}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        
    def test_unfreezing_twice_logs_only_once(self):
        self.wallet.status = Wallet.Status.FROZEN
        self.wallet.save(update_fields=["status"])

        client = auth_client(self.admin)

        client.post(
            self.url,
            {"action": "unfreeze"},
            format="json",
        )

        client.post(
            self.url,
            {"action": "unfreeze"},
            format="json",
        )

        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditAction.WALLET_UNBLOCKED
            ).count(),
            1,
        )
        
    def test_closed_wallet_cannot_be_unfrozen(self):
        self.wallet.status = Wallet.Status.CLOSED
        self.wallet.save(update_fields=["status"])

        response = auth_client(self.admin).post(
            self.url,
            {"action": "unfreeze"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.status,
            Wallet.Status.CLOSED,
        )

        self.assertFalse(
            AuditLog.objects.filter(
                entity_id=str(self.wallet.pk),
            ).exists()
        )
        

    def test_freeze_audit_contains_correct_metadata(self):
        previous_status = self.wallet.status

        auth_client(self.admin).post(
            self.url,
            {"action": "freeze"},
            format="json",
        )

        log = AuditLog.objects.get(
            action=AuditAction.WALLET_BLOCKED
        )

        self.assertEqual(
            log.metadata["previous_status"],
            previous_status,
        )

        self.assertEqual(
            log.metadata["new_status"],
            Wallet.Status.FROZEN,
        )

        self.assertEqual(
            log.metadata["owner_id"],
            self.user.pk,
        )
        

    def test_freeze_rollbacks_if_audit_fails(self):
        with patch(
            "apps.wallets.services.AuditService.log",
            side_effect=RuntimeError("Audit failed"),
        ):
            with self.assertRaises(RuntimeError):
                auth_client(self.admin).post(
                    self.url,
                    {"action": "freeze"},
                    format="json",
                )

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.status,
            Wallet.Status.ACTIVE,
        )