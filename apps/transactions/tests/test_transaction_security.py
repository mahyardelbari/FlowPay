from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.users.models import User
from apps.wallets.models import Wallet
from apps.transactions.models import Transaction, LedgerEntry
from apps.transactions.services import (
    TransactionService,
    InsufficientFunds,
    WalletUnavailable,
)


def make_user(email):
    return User.objects.create_user(
        email=email,
        password="StrongPassword123!",
    )


def make_wallet(user, balance="0.00"):
    return Wallet.objects.create(user=user, balance=Decimal(balance))


# ---------------------------------------------------------------------
# 1. Access control (API)
# ---------------------------------------------------------------------
class TransactionAccessTests(TestCase):

    def setUp(self):
        self.user_a = make_user("a@example.com")
        self.user_b = make_user("b@example.com")
        self.user_c = make_user("c@example.com")  # stranger

        self.wallet_a = make_wallet(self.user_a, "1000.00")
        self.wallet_b = make_wallet(self.user_b)
        self.wallet_c = make_wallet(self.user_c)

        # Transfer A -> B
        self.tx = TransactionService.transfer(
            requested_by=self.user_a,
            receiver_wallet_id=self.wallet_b.pk,
            amount=Decimal("100.00"),
            idempotency_key="access-test-1",
        )

        self.url = reverse(
            "transaction-detail",
            kwargs={"reference": self.tx.reference},
        )

    def client_for(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def test_owner_can_view_own_transaction(self):
        response = self.client_for(self.user_a).get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_receiver_can_view_incoming_transaction(self):
        response = self.client_for(self.user_b).get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_stranger_cannot_view_other_users_transaction(self):
        response = self.client_for(self.user_c).get(self.url)
        self.assertIn(response.status_code, (403, 404))

    def test_stranger_does_not_see_it_in_list(self):
        response = self.client_for(self.user_c).get(
            reverse("transaction-list")
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_list_only_contains_own_transactions(self):
        response = self.client_for(self.user_a).get(
            reverse("transaction-list")
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_unauthenticated_request_is_rejected(self):
        response = self.client_for().get(self.url)
        self.assertIn(response.status_code, (401, 403))

    def test_transaction_cannot_be_modified_via_api(self):
        client = self.client_for(self.user_a)

        for method in ("put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(client, method)(self.url, {})
                self.assertEqual(response.status_code, 405)

        self.tx.refresh_from_db()
        self.assertEqual(self.tx.amount, Decimal("100.00"))
        self.assertEqual(self.tx.status, Transaction.Status.SUCCESS)


# ---------------------------------------------------------------------
# 2. Immutability of finalized transactions
# ---------------------------------------------------------------------
class FinalizedTransactionImmutabilityTests(TestCase):

    def setUp(self):
        self.user = make_user("sender@example.com")
        self.receiver_user = make_user("receiver@example.com")
        self.sender = make_wallet(self.user, "1000.00")
        self.receiver = make_wallet(self.receiver_user)

    def make_failed_tx(self):
        with self.assertRaises(InsufficientFunds):
            TransactionService.withdraw(
                requested_by=self.user,
                amount=Decimal("5000.00"),
                idempotency_key="immutable-failed",
            )
        return Transaction.objects.get(
            requested_by=self.user,
            idempotency_key="immutable-failed",
        )

    def test_success_transaction_cannot_be_modified(self):
        tx = TransactionService.transfer(
            requested_by=self.user,
            receiver_wallet_id=self.receiver.pk,
            amount=Decimal("100.00"),
            idempotency_key="immutable-success",
        )
        self.assertEqual(tx.status, Transaction.Status.SUCCESS)

        tx.status = Transaction.Status.FAILED
        tx.amount = Decimal("999.00")

        with self.assertRaises(ValueError):
            tx.save()

        tx.refresh_from_db()
        self.assertEqual(tx.status, Transaction.Status.SUCCESS)
        self.assertEqual(tx.amount, Decimal("100.00"))

    def test_failed_transaction_cannot_be_modified(self):
        tx = self.make_failed_tx()
        self.assertEqual(tx.status, Transaction.Status.FAILED)

        tx.status = Transaction.Status.SUCCESS

        with self.assertRaises(ValueError):
            tx.save()

        tx.refresh_from_db()
        self.assertEqual(tx.status, Transaction.Status.FAILED)

    def test_finalized_transaction_cannot_be_deleted(self):
        tx = TransactionService.deposit(
            requested_by=self.user,
            amount=Decimal("50.00"),
            idempotency_key="immutable-delete",
        )

        with self.assertRaises(ValueError):
            tx.delete()

        self.assertTrue(Transaction.objects.filter(pk=tx.pk).exists())

    def test_retrying_failed_transaction_does_not_reprocess_it(self):
        failed = self.make_failed_tx()
        reason = failed.failure_reason

        # Even if the user later has enough money, the same key
        # must not re-run a finalized transaction.
        Wallet.objects.filter(pk=self.sender.pk).update(
            balance=Decimal("10000.00")
        )

        again = TransactionService.withdraw(
            requested_by=self.user,
            amount=Decimal("5000.00"),
            idempotency_key="immutable-failed",
        )

        self.assertEqual(again.pk, failed.pk)
        self.assertEqual(again.status, Transaction.Status.FAILED)
        self.assertEqual(again.failure_reason, reason)

        self.sender.refresh_from_db()
        self.assertEqual(self.sender.balance, Decimal("10000.00"))
        self.assertEqual(LedgerEntry.objects.count(), 0)


# ---------------------------------------------------------------------
# 3. Frozen wallets
# ---------------------------------------------------------------------
class FrozenWalletTransferTests(TestCase):

    def setUp(self):
        self.user = make_user("sender@example.com")
        self.receiver_user = make_user("receiver@example.com")
        self.sender = make_wallet(self.user, "1000.00")
        self.receiver = make_wallet(self.receiver_user, "50.00")

    def freeze(self, wallet):
        wallet.status = Wallet.Status.FROZEN
        wallet.save(update_fields=["status"])

    def assert_nothing_moved(self):
        self.sender.refresh_from_db()
        self.receiver.refresh_from_db()
        self.assertEqual(self.sender.balance, Decimal("1000.00"))
        self.assertEqual(self.receiver.balance, Decimal("50.00"))
        self.assertEqual(LedgerEntry.objects.count(), 0)

    def test_transfer_to_frozen_receiver_is_rejected(self):
        self.freeze(self.receiver)

        with self.assertRaises(WalletUnavailable):
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("100.00"),
                idempotency_key="frozen-receiver",
            )

        self.assert_nothing_moved()

        tx = Transaction.objects.get(
            requested_by=self.user,
            idempotency_key="frozen-receiver",
        )
        self.assertEqual(tx.status, Transaction.Status.FAILED)
        self.assertIn("Receiver", tx.failure_reason)

    def test_transfer_from_frozen_sender_is_rejected(self):
        self.freeze(self.sender)

        with self.assertRaises(WalletUnavailable):
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("100.00"),
                idempotency_key="frozen-sender",
            )

        self.assert_nothing_moved()

        tx = Transaction.objects.get(
            requested_by=self.user,
            idempotency_key="frozen-sender",
        )
        self.assertEqual(tx.status, Transaction.Status.FAILED)
        self.assertIn("Sender", tx.failure_reason)

    def test_deposit_to_frozen_wallet_is_rejected(self):
        self.freeze(self.sender)

        with self.assertRaises(WalletUnavailable):
            TransactionService.deposit(
                requested_by=self.user,
                amount=Decimal("100.00"),
                idempotency_key="frozen-deposit",
            )

        self.sender.refresh_from_db()
        self.assertEqual(self.sender.balance, Decimal("1000.00"))
        self.assertEqual(LedgerEntry.objects.count(), 0)


# ---------------------------------------------------------------------
# 4. failure_reason
# ---------------------------------------------------------------------
class FailureReasonTests(TestCase):

    def setUp(self):
        self.user = make_user("sender@example.com")
        self.receiver_user = make_user("receiver@example.com")
        self.sender = make_wallet(self.user, "1000.00")
        self.receiver = make_wallet(self.receiver_user)

    def get_tx(self, key):
        return Transaction.objects.get(
            requested_by=self.user,
            idempotency_key=key,
        )

    def test_insufficient_funds_records_failure_reason(self):
        with self.assertRaises(InsufficientFunds):
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("5000.00"),
                idempotency_key="reason-insufficient",
            )

        tx = self.get_tx("reason-insufficient")

        self.assertEqual(tx.status, Transaction.Status.FAILED)
        self.assertIn("Insufficient", tx.failure_reason)

    def test_unexpected_error_records_failure_reason(self):
        def boom():
            raise RuntimeError("Simulated failure after debit")

        with self.assertRaises(RuntimeError):
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("300.00"),
                idempotency_key="reason-runtime",
                after_debit=boom,
            )

        tx = self.get_tx("reason-runtime")

        self.assertEqual(tx.status, Transaction.Status.FAILED)
        self.assertEqual(
            tx.failure_reason,
            "Simulated failure after debit",
        )

    def test_successful_transaction_has_empty_failure_reason(self):
        tx = TransactionService.transfer(
            requested_by=self.user,
            receiver_wallet_id=self.receiver.pk,
            amount=Decimal("100.00"),
            idempotency_key="reason-success",
        )

        self.assertEqual(tx.status, Transaction.Status.SUCCESS)
        self.assertEqual(tx.failure_reason, "")