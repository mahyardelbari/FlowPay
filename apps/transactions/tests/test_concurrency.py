
from decimal import Decimal
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor

from django.db import connections
from django.test import TransactionTestCase
from django.db import close_old_connections

from apps.users.models import User
from apps.wallets.models import Wallet
from apps.transactions.models import Transaction, LedgerEntry
from apps.transactions.services import (TransactionService, InsufficientFunds,)


class TransactionConcurrencyTests(TransactionTestCase):

    reset_sequences = True

    def setUp(self):
        self.user_a = User.objects.create_user(
            email="concurrent-a@example.com",
            password="StrongPassword123!",
        )

        self.user_b = User.objects.create_user(
            email="concurrent-b@example.com",
            password="StrongPassword123!",
        )

        self.user_c = User.objects.create_user(
            email="concurrent-c@example.com",
            password="StrongPassword123!",
        )

        self.wallet_a = Wallet.objects.create(
            user=self.user_a,
            balance=Decimal("1000.00"),
        )

        self.wallet_b = Wallet.objects.create(
            user=self.user_b,
            balance=Decimal("0.00"),
        )

        self.wallet_c = Wallet.objects.create(
            user=self.user_c,
            balance=Decimal("0.00"),
        )

    def run_transfer(
        self,
        user,
        receiver_wallet_id,
        amount,
        key,
        barrier,
    ):
        close_old_connections()

        try:
            barrier.wait(timeout=10)

            return TransactionService.transfer(
                requested_by=user,
                receiver_wallet_id=receiver_wallet_id,
                amount=amount,
                idempotency_key=key,
            )

        except InsufficientFunds as exc:
            return exc

        except Exception as exc:
            return exc

        finally:
            connections.close_all()

    def test_two_simultaneous_transfers_only_one_succeeds(self):
        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    self.run_transfer,
                    self.user_a,
                    self.wallet_b.pk,
                    Decimal("800.00"),
                    "concurrent-transfer-1",
                    barrier,
                ),
                executor.submit(
                    self.run_transfer,
                    self.user_a,
                    self.wallet_c.pk,
                    Decimal("800.00"),
                    "concurrent-transfer-2",
                    barrier,
                ),
            ]

            results = [
                future.result(timeout=20)
                for future in futures
            ]

        # Detect unexpected concurrency errors
        unexpected_errors = [
            result
            for result in results
            if isinstance(result, Exception)
            and not isinstance(result, InsufficientFunds)
        ]

        self.assertEqual(
            unexpected_errors,
            [],
            msg=f"Unexpected concurrency errors: {unexpected_errors}",
        )

        successes = [
            result
            for result in results
            if not isinstance(result, Exception)
        ]

        failures = [
            result
            for result in results
            if isinstance(result, InsufficientFunds)
        ]

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)

        self.wallet_a.refresh_from_db()

        self.assertEqual(
            self.wallet_a.balance,
            Decimal("200.00"),
        )

        total_ledger_debits = LedgerEntry.objects.filter(
            wallet=self.wallet_a,
            entry_type=LedgerEntry.EntryType.DEBIT,
        ).count()

        self.assertEqual(total_ledger_debits, 1)

    def test_simultaneous_opposite_transfers_do_not_deadlock(self):
        self.wallet_a.balance = Decimal("1000.00")
        self.wallet_a.save(update_fields=["balance"])

        self.wallet_b.balance = Decimal("1000.00")
        self.wallet_b.save(update_fields=["balance"])

        barrier = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_a = executor.submit(
                self.run_transfer,
                self.user_a,
                self.wallet_b.pk,
                Decimal("100.00"),
                "opposite-transfer-a",
                barrier,
            )

            future_b = executor.submit(
                self.run_transfer,
                self.user_b,
                self.wallet_a.pk,
                Decimal("100.00"),
                "opposite-transfer-b",
                barrier,
            )

            result_a = future_a.result(timeout=20)
            result_b = future_b.result(timeout=20)

        # Both transfers must complete successfully
        self.assertFalse(
            isinstance(result_a, Exception),
            msg=f"First transfer failed: {result_a}",
        )

        self.assertFalse(
            isinstance(result_b, Exception),
            msg=f"Second transfer failed: {result_b}",
        )

        self.wallet_a.refresh_from_db()
        self.wallet_b.refresh_from_db()

        self.assertEqual(
            self.wallet_a.balance,
            Decimal("1000.00"),
        )

        self.assertEqual(
            self.wallet_b.balance,
            Decimal("1000.00"),
        )
        


    def test_simultaneous_same_idempotency_key_processes_only_once(self):
        barrier = Barrier(2)

        idempotency_key = "same-concurrent-idempotency-key"

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    self.run_transfer,
                    self.user_a,
                    self.wallet_b.pk,
                    Decimal("800.00"),
                    idempotency_key,
                    barrier,
                )
                for _ in range(2)
            ]

            results = [
                future.result(timeout=20)
                for future in futures
            ]

        # No unexpected errors
        unexpected_errors = [
            result
            for result in results
            if isinstance(result, Exception)
        ]

        self.assertEqual(
            unexpected_errors,
            [],
            msg=f"Concurrent idempotency errors: {unexpected_errors}",
        )

        # Both requests must return the same transaction
        self.assertIsInstance(results[0], Transaction)
        self.assertIsInstance(results[1], Transaction)

        self.assertEqual(
            results[0].pk,
            results[1].pk,
            "Both requests must return the same transaction.",
        )

        self.assertEqual(
            results[0].status,
            Transaction.Status.SUCCESS,
        )

        # Exactly one transaction must exist
        transactions_count = Transaction.objects.filter(
            requested_by=self.user_a,
            idempotency_key=idempotency_key,
        ).count()

        self.assertEqual(transactions_count, 1)

        # Refresh wallet balances
        self.wallet_a.refresh_from_db()
        self.wallet_b.refresh_from_db()

        self.assertEqual(
            self.wallet_a.balance,
            Decimal("200.00"),
        )

        self.assertEqual(
            self.wallet_b.balance,
            Decimal("800.00"),
        )

        # Exactly one debit
        debit_count = LedgerEntry.objects.filter(
            wallet=self.wallet_a,
            entry_type=LedgerEntry.EntryType.DEBIT,
        ).count()

        self.assertEqual(debit_count, 1)

        # Exactly one credit
        credit_count = LedgerEntry.objects.filter(
            wallet=self.wallet_b,
            entry_type=LedgerEntry.EntryType.CREDIT,
        ).count()

        self.assertEqual(credit_count, 1)
