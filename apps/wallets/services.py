
from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.audit.models import AuditAction
from apps.audit.services import AuditService
from common.roles import is_admin

from .models import Wallet


class WalletService:

    @staticmethod
    @transaction.atomic
    def get_user_wallet(user):
        wallet, created = Wallet.objects.get_or_create(
            user=user,
            defaults={
                "balance": 0,
                "currency": "IRR",
                "status": Wallet.Status.ACTIVE,
            },
        )

        if created:
            AuditService.log(
                action=AuditAction.WALLET_CREATED,
                actor=user,
                entity_type="Wallet",
                entity_id=wallet.pk,
                metadata={
                    "currency": wallet.currency,
                },
            )

        return wallet

    def _require_admin(admin_user):
        if not is_admin(admin_user):
            raise PermissionDenied("Admin access required.")
    @staticmethod
    @transaction.atomic
    def _change_wallet_status(
        *,
        wallet_id,
        admin_user,
        target_status,
        forbidden_status,
        error_message,
        audit_action,
        ip_address=None,
        request_id="",
    ):
        WalletService._require_admin(admin_user)

        wallet = Wallet.objects.select_for_update().get(
            pk=wallet_id
        )

        if wallet.status == forbidden_status:
            raise ValueError(error_message)

        # Idempotency: no duplicate audit log.
        if wallet.status == target_status:
            return wallet

        previous_status = wallet.status

        wallet.status = target_status
        wallet.save(update_fields=["status", "updated_at"])

        AuditService.log(
            action=audit_action,
            actor=admin_user,
            entity_type="Wallet",
            entity_id=wallet.pk,
            metadata={
                "previous_status": previous_status,
                "new_status": target_status,
                "owner_id": wallet.user_id,
            },
            ip_address=ip_address,
            request_id=request_id,
        )

        return wallet

    @staticmethod
    def freeze_wallet(
        wallet_id,
        admin_user,
        ip_address=None,
        request_id="",
    ):
        return WalletService._change_wallet_status(
            wallet_id=wallet_id,
            admin_user=admin_user,
            target_status=Wallet.Status.FROZEN,
            forbidden_status=Wallet.Status.CLOSED,
            error_message="Closed wallet cannot be frozen.",
            audit_action=AuditAction.WALLET_BLOCKED,
            ip_address=ip_address,
            request_id=request_id,
        )

    @staticmethod
    def unfreeze_wallet(
        wallet_id,
        admin_user,
        ip_address=None,
        request_id="",
    ):
        return WalletService._change_wallet_status(
            wallet_id=wallet_id,
            admin_user=admin_user,
            target_status=Wallet.Status.ACTIVE,
            forbidden_status=Wallet.Status.CLOSED,
            error_message="Closed wallet cannot be activated.",
            audit_action=AuditAction.WALLET_UNBLOCKED,
            ip_address=ip_address,
            request_id=request_id,
        )
