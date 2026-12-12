
from django.db import transaction
from django.core.exceptions import PermissionDenied
from apps.audit.services import AuditService, AuditAction
from .models import Wallet


class WalletService:
    @staticmethod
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
                metadata={"currency": wallet.currency},
            )

        return wallet

    @staticmethod
    @transaction.atomic
    def freeze_wallet(wallet_id, admin_user, ip_address=None):
        if not admin_user.is_authenticated:
            raise PermissionDenied("Authentication required.")

        if admin_user.role != "ADMIN":
            raise PermissionDenied("Admin access required.")

        wallet = Wallet.objects.select_for_update().get(pk=wallet_id)

        if wallet.status == Wallet.Status.CLOSED:
            raise ValueError("Closed wallet cannot be frozen.")

        # Idempotent: blocking an already blocked wallet logs nothing.
        if wallet.status == Wallet.Status.FROZEN:
            return wallet

        previous_status = wallet.status
        wallet.status = Wallet.Status.FROZEN
        wallet.save(update_fields=["status", "updated_at"])

        AuditService.log(
            action=AuditAction.WALLET_BLOCKED,
            actor=admin_user,
            entity_type="Wallet",
            entity_id=wallet.pk,
            metadata={
                "previous_status": previous_status,
                "owner_id": wallet.user_id,
            },
            ip_address=ip_address,
        )

        return wallet

    @staticmethod
    @transaction.atomic
    def freeze_wallet(wallet_id, admin_user, ip_address=None, request_id=""):
        if not admin_user.is_authenticated:
            raise PermissionDenied("Authentication required.")

        if admin_user.role != "ADMIN":
            raise PermissionDenied("Admin access required.")

        wallet = Wallet.objects.select_for_update().get(pk=wallet_id)

        if wallet.status == Wallet.Status.CLOSED:
            raise ValueError("Closed wallet cannot be frozen.")

        if wallet.status == Wallet.Status.FROZEN:
            return wallet

        previous_status = wallet.status
        wallet.status = Wallet.Status.FROZEN
        wallet.save(update_fields=["status", "updated_at"])

        AuditService.log(
            action=AuditAction.WALLET_BLOCKED,
            actor=admin_user,
            entity_type="Wallet",
            entity_id=wallet.pk,
            metadata={
                "previous_status": previous_status,
                "owner_id": wallet.user_id,
            },
            ip_address=ip_address,
            request_id=request_id,   # ← این خط جدید
        )

        return wallet