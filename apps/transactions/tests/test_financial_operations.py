from decimal import Decimal

from django.test import TestCase
from django.core.exceptions import ValidationError

from apps.users.models import User
from apps.wallets.models import Wallet
from apps.transactions.models import Transaction, LedgerEntry
from apps.transactions.services import (
    TransactionService,
    InsufficientFunds,
    WalletUnavailable,
    IdempotencyConflict,
)


class FinancialOperationTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="sender@example.com",
            password="StrongPassword123!",
        )

        self.receiver_user = User.objects.create_user(
            email="receiver@example.com",
            password="StrongPassword123!",
        )

        self.sender = Wallet.objects.create(
            user=self.user,
            balance=Decimal("1000.00"),
        )

        self.receiver = Wallet.objects.create(
            user=self.receiver_user,
            balance=Decimal("0.00"),
        )

    def test_deposit_increases_balance_and_creates_credit(self):
        tx = TransactionService.deposit(
            requested_by=self.user,
            amount=Decimal("200.00"),
            idempotency_key="deposit-001",
        )

        self.sender.refresh_from_db()

        self.assertEqual(tx.status, Transaction.Status.SUCCESS)
        self.assertEqual(self.sender.balance, Decimal("1200.00"))

        entry = LedgerEntry.objects.get(transaction=tx)

        self.assertEqual(entry.entry_type, LedgerEntry.EntryType.CREDIT)
        self.assertEqual(entry.amount, Decimal("200.00"))

    def test_withdrawal_decreases_balance_and_creates_debit(self):
        tx = TransactionService.withdraw(
            requested_by=self.user,
            amount=Decimal("300.00"),
            idempotency_key="withdraw-001",
        )

        self.sender.refresh_from_db()

        self.assertEqual(tx.status, Transaction.Status.SUCCESS)
        self.assertEqual(self.sender.balance, Decimal("700.00"))

        entry = LedgerEntry.objects.get(transaction=tx)

        self.assertEqual(entry.entry_type, LedgerEntry.EntryType.DEBIT)
        self.assertEqual(entry.amount, Decimal("-300.00"))

    def test_insufficient_funds_does_not_change_balance(self):
        with self.assertRaises(InsufficientFunds):
            TransactionService.withdraw(
                requested_by=self.user,
                amount=Decimal("1500.00"),
                idempotency_key="withdraw-insufficient",
            )

        self.sender.refresh_from_db()

        self.assertEqual(self.sender.balance, Decimal("1000.00"))
        self.assertEqual(LedgerEntry.objects.count(), 0)

    def test_zero_and_negative_amount_are_rejected(self):
        for amount in (
            Decimal("0.00"),
            Decimal("-10.00"),
        ):
            with self.subTest(amount=amount):
                with self.assertRaises(ValidationError):
                    TransactionService.withdraw(
                        requested_by=self.user,
                        amount=amount,
                    )

        self.sender.refresh_from_db()
        self.assertEqual(self.sender.balance, Decimal("1000.00"))

    def test_frozen_wallet_cannot_withdraw(self):
        self.sender.status = Wallet.Status.FROZEN
        self.sender.save(update_fields=["status"])

        with self.assertRaises(WalletUnavailable):
            TransactionService.withdraw(
                requested_by=self.user,
                amount=Decimal("100.00"),
                idempotency_key="frozen-withdraw",
            )

        self.sender.refresh_from_db()
        self.assertEqual(self.sender.balance, Decimal("1000.00"))

    def test_transfer_to_self_is_rejected(self):
        with self.assertRaises(ValidationError):
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.sender.pk,
                amount=Decimal("100.00"),
                idempotency_key="self-transfer",
            )

        self.sender.refresh_from_db()
        self.assertEqual(self.sender.balance, Decimal("1000.00"))

    def test_transfer_creates_debit_and_credit(self):
        tx = TransactionService.transfer(
            requested_by=self.user,
            receiver_wallet_id=self.receiver.pk,
            amount=Decimal("250.00"),
            idempotency_key="transfer-001",
        )

        self.sender.refresh_from_db()
        self.receiver.refresh_from_db()

        self.assertEqual(tx.status, Transaction.Status.SUCCESS)
        self.assertEqual(self.sender.balance, Decimal("750.00"))
        self.assertEqual(self.receiver.balance, Decimal("250.00"))

        entries = LedgerEntry.objects.filter(
            transaction=tx
        ).order_by("entry_type")

        self.assertEqual(entries.count(), 2)

        debit = entries.get(entry_type=LedgerEntry.EntryType.DEBIT)
        credit = entries.get(entry_type=LedgerEntry.EntryType.CREDIT)

        self.assertEqual(debit.amount, Decimal("-250.00"))
        self.assertEqual(credit.amount, Decimal("250.00"))

    def test_duplicate_request_does_not_debit_twice(self):
        first = TransactionService.transfer(
            requested_by=self.user,
            receiver_wallet_id=self.receiver.pk,
            amount=Decimal("200.00"),
            idempotency_key="duplicate-transfer",
        )

        second = TransactionService.transfer(
            requested_by=self.user,
            receiver_wallet_id=self.receiver.pk,
            amount=Decimal("200.00"),
            idempotency_key="duplicate-transfer",
        )

        self.sender.refresh_from_db()
        self.receiver.refresh_from_db()

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(self.sender.balance, Decimal("800.00"))
        self.assertEqual(self.receiver.balance, Decimal("200.00"))
        self.assertEqual(
            LedgerEntry.objects.filter(transaction=first).count(),
            2,
        )

    def test_same_key_with_different_amount_is_rejected(self):
        TransactionService.transfer(
            requested_by=self.user,
            receiver_wallet_id=self.receiver.pk,
            amount=Decimal("100.00"),
            idempotency_key="conflicting-key",
        )

        with self.assertRaises(IdempotencyConflict):
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("200.00"),
                idempotency_key="conflicting-key",
            )

        self.sender.refresh_from_db()
        self.assertEqual(self.sender.balance, Decimal("900.00"))

    def test_failure_after_debit_rolls_back_everything(self):
        def force_failure():
            raise RuntimeError("Simulated failure after debit")

        with self.assertRaises(RuntimeError):
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("300.00"),
                idempotency_key="atomicity-test",
                after_debit=force_failure,
            )

        self.sender.refresh_from_db()
        self.receiver.refresh_from_db()

        tx = Transaction.objects.get(
            requested_by=self.user,
            idempotency_key="atomicity-test",
        )

        self.assertEqual(self.sender.balance, Decimal("1000.00"))
        self.assertEqual(self.receiver.balance, Decimal("0.00"))
        self.assertEqual(tx.status, Transaction.Status.FAILED)
        self.assertEqual(
            LedgerEntry.objects.filter(transaction=tx).count(),
            0,
        )