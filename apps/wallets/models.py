
from django.db import models
from django.db.models import Q

from common.models import BaseModel


class Wallet(BaseModel):

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        FROZEN = "FROZEN", "Frozen"
        CLOSED = "CLOSED", "Closed"

    user = models.ForeignKey(
        "users.User",
        on_delete=models.PROTECT,
        related_name="wallets",
    )

    balance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0,
    )

    currency = models.CharField(
        max_length=3,
        default="IRR",
        editable=False,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    class Meta:
        db_table = "wallets"
        ordering = ["-created_at"]

        constraints = [
            models.CheckConstraint(
                condition=Q(balance__gte=0),
                name="wallet_balance_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(currency="IRR"),
                name="wallet_currency_irr_only",
            ),
            models.UniqueConstraint(
                fields=["user"],
                name="unique_wallet_per_user",
            ),
        ]

        indexes = [
            models.Index(
                fields=["user", "status"],
                name="wallet_user_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user.email} - {self.currency}"
