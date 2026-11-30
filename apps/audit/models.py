
from django.db import models

from common.models import BaseModel


class AuditAction(models.TextChoices):
    WALLET_CREATED = "WALLET_CREATED", "Wallet Created"
    WALLET_BLOCKED = "WALLET_BLOCKED", "Wallet Blocked"
    WALLET_UNBLOCKED = "WALLET_UNBLOCKED", "Wallet Unblocked"
    TRANSACTION_CREATED = "TRANSACTION_CREATED", "Transaction Created"
    TRANSACTION_FAILED = "TRANSACTION_FAILED", "Transaction Failed"
    LOGIN_FAILED = "LOGIN_FAILED", "Login Failed"




class AuditLog(BaseModel):

    actor = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )

    action = models.CharField(
        max_length=100,
        db_index=True,
    )

    entity_type = models.CharField(
        max_length=100,
    )

    entity_id = models.CharField(
        max_length=100,
        blank=True,
    )

    metadata = models.JSONField(
        default=dict,
        blank=True,
    )

    ip_address = models.GenericIPAddressField(
        null=True,
        blank=True,
    )
    user_agent = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    request_id = models.CharField(
        max_length=64,
        blank=True,
        default="",
        db_index=True,
    )
    action = models.CharField(
        max_length=100,
        choices=AuditAction.choices,
        db_index=True,
    )
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Audit logs cannot be updated.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Audit logs cannot be deleted.")
    class Meta:

        db_table = "audit_logs"

        ordering = ["-created_at"]

        indexes = [

            models.Index(
                fields=["actor", "created_at"],
                name="audit_actor_date_idx",
            ),

            models.Index(
                fields=["entity_type", "entity_id"],
                name="audit_entity_idx",
            ),

        ]

    def __str__(self):

        return f"{self.action} - {self.entity_type}"
