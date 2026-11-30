
import uuid

from django.db import models
from django.db.models import Q, F

from common.models import BaseModel

class ImmutableTransactionError(ValueError):
    pass

class Transaction(BaseModel):

    class Type(models.TextChoices):
        DEPOSIT = "DEPOSIT", "Deposit"
        WITHDRAWAL = "WITHDRAWAL", "Withdrawal"
        TRANSFER = "TRANSFER", "Transfer"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PROCESSING = "PROCESSING", "Processing"
        SUCCESS = "SUCCESS", "Success"
        FAILED = "FAILED", "Failed"

    reference = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )

    requested_by = models.ForeignKey(
        "users.User",
        on_delete=models.PROTECT,
        related_name="requested_transactions",
    )

    idempotency_key = models.CharField(
        max_length=128,
        null=True,
        blank=True,
    )

    sender_wallet = models.ForeignKey(
        "wallets.Wallet",
        on_delete=models.PROTECT,
        related_name="outgoing_transactions",
        null=True,
        blank=True,
    )

    receiver_wallet = models.ForeignKey(
        "wallets.Wallet",
        on_delete=models.PROTECT,
        related_name="incoming_transactions",
        null=True,
        blank=True,
    )

    amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=Type.choices,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    description = models.TextField(blank=True)

    failure_reason = models.TextField(
        blank=True,
        default="",
    )
    FINAL_STATUSES = (Status.SUCCESS, Status.FAILED)
    def save(self, *args, **kwargs):
        if not self._state.adding:
            current_status = (
                Transaction.objects
                .filter(pk=self.pk)
                .values_list("status", flat=True)
                .first()
            )
            if current_status in self.FINAL_STATUSES:
                raise ImmutableTransactionError(
                    "Finalized transactions cannot be modified."
                )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableTransactionError("Transactions cannot be deleted.")

    class Meta:
        db_table = "transactions"
        ordering = ["-created_at"]

        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="transaction_amount_positive",
            ),

            models.CheckConstraint(
                condition=(
                    Q(
                        transaction_type="DEPOSIT",
                        sender_wallet__isnull=True,
                        receiver_wallet__isnull=False,
                    )
                    |
                    Q(
                        transaction_type="WITHDRAWAL",
                        sender_wallet__isnull=False,
                        receiver_wallet__isnull=True,
                    )
                    |
                    (
                        Q(
                            transaction_type="TRANSFER",
                            sender_wallet__isnull=False,
                            receiver_wallet__isnull=False,
                        )
                        & ~Q(sender_wallet=F("receiver_wallet"))
                    )
                ),
                name="transaction_wallet_roles_valid",
            ),

            models.UniqueConstraint(
                fields=["requested_by", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="unique_user_idempotency_key",
            ),
        ]

        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="transaction_status_date_idx",
            ),
            models.Index(
                fields=["transaction_type", "status", "created_at"],
                name="tx_type_status_date_idx"
            ),
            models.Index(
                fields=["requested_by", "created_at"],
                name="transaction_user_date_idx",
            ),
        ]

    def __str__(self):
        return str(self.reference)


class LedgerEntry(BaseModel):

    class EntryType(models.TextChoices):
        DEBIT = "DEBIT", "Debit"
        CREDIT = "CREDIT", "Credit"

    wallet = models.ForeignKey(
        "wallets.Wallet",
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )

    transaction = models.ForeignKey(
        "transactions.Transaction",
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )

    amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
    )

    entry_type = models.CharField(
        max_length=10,
        choices=EntryType.choices,
    )

    class Meta:
        db_table = "ledger_entries"
        ordering = ["-created_at"]

        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(entry_type="DEBIT", amount__lt=0)
                    |
                    Q(entry_type="CREDIT", amount__gt=0)
                ),
                name="ledger_entry_sign_valid",
            ),

            models.UniqueConstraint(
                fields=["transaction", "wallet"],
                name="unique_transaction_wallet_entry",
            ),
        ]

        indexes = [
            models.Index(
                fields=["wallet", "created_at"],
                name="ledger_wallet_date_idx",
            ),
            models.Index(
                fields=["transaction", "entry_type"],
                name="ledger_transaction_type_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Ledger entries cannot be updated.")

        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Ledger entries cannot be deleted.")

    def __str__(self):
        return f"{self.wallet_id} - {self.amount}"
