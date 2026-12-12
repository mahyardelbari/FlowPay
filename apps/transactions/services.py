
from decimal import Decimal, InvalidOperation

from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError, PermissionDenied
from django.db.models import F

from apps.wallets.models import Wallet
from apps.transactions.models import Transaction, LedgerEntry
from apps.audit.services import AuditService, AuditAction


CENT = Decimal("0.01")


class FinancialOperationError(Exception):
    pass


class InsufficientFunds(FinancialOperationError):
    pass


class WalletUnavailable(FinancialOperationError):
    pass


class IdempotencyConflict(FinancialOperationError):
    pass


def normalize_amount(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Invalid amount.")

    if not amount.is_finite():
        raise ValidationError("Amount must be finite.")

    if amount <= 0:
        raise ValidationError("Amount must be greater than zero.")

    if amount.quantize(CENT) != amount:
        raise ValidationError("Amount must have at most 2 decimal places.")

    if amount > Decimal("999999999999999999.99"):
        raise ValidationError("Amount is too large.")

    return amount.quantize(CENT)


class TransactionService:

    @staticmethod
    def _get_or_create_transaction(
        *,
        requested_by,
        transaction_type,
        amount,
        sender_wallet,
        receiver_wallet,
        idempotency_key,
        description="",
    ):
        defaults = {
            "transaction_type": transaction_type,
            "amount": amount,
            "sender_wallet": sender_wallet,
            "receiver_wallet": receiver_wallet,
            "description": description,
        }

        if not idempotency_key:
            return Transaction.objects.create(
                requested_by=requested_by,
                **defaults,
            ), True

        try:
            with transaction.atomic():
                obj, created = Transaction.objects.get_or_create(
                    requested_by=requested_by,
                    idempotency_key=idempotency_key,
                    defaults=defaults,
                )
        except IntegrityError:
            obj = Transaction.objects.get(
                requested_by=requested_by,
                idempotency_key=idempotency_key,
            )
            created = False

        if not created:
            same_request = (
                obj.transaction_type == transaction_type
                and obj.amount == amount
                and obj.sender_wallet_id == (
                    sender_wallet.pk if sender_wallet else None
                )
                and obj.receiver_wallet_id == (
                    receiver_wallet.pk if receiver_wallet else None
                )
            )

            if not same_request:
                raise IdempotencyConflict(
                    "This idempotency key was already used for another request."
                )

        return obj, created

    @staticmethod
    def _process(
        *,
        requested_by,
        transaction_type,
        amount,
        sender_wallet_id=None,
        receiver_wallet_id=None,
        idempotency_key=None,
        description="",
        after_debit=None,
    ):
        amount = normalize_amount(amount)

        sender = None
        receiver = None

        if sender_wallet_id is not None:
            sender = Wallet.objects.filter(
                pk=sender_wallet_id,
                user=requested_by,
            ).first()

            if sender is None:
                raise PermissionDenied("Sender wallet not found.")

        if receiver_wallet_id is not None:
            receiver = Wallet.objects.filter(
                pk=receiver_wallet_id,
            ).first()

            if receiver is None:
                raise ValidationError("Receiver wallet not found.")

        if transaction_type == Transaction.Type.TRANSFER:
            if sender.pk == receiver.pk:
                raise ValidationError("Cannot transfer to the same wallet.")

            if receiver.user_id == requested_by.pk:
                raise ValidationError("Cannot transfer to your own wallet.")

        tx, created = TransactionService._get_or_create_transaction(
            requested_by=requested_by,
            transaction_type=transaction_type,
            amount=amount,
            sender_wallet=sender,
            receiver_wallet=receiver,
            idempotency_key=idempotency_key,
            description=description,
        )
        if created:
            AuditService.log(
                action=AuditAction.TRANSACTION_CREATED,
                actor=requested_by,
                entity_type="Transaction",
                entity_id=tx.reference,
                metadata={
                    "type": tx.transaction_type,
                    "amount": tx.amount,
                    "status": tx.status,
                },
            )

        # Serialize duplicate requests by locking the transaction row.
        try:
            with transaction.atomic():
                tx = Transaction.objects.select_for_update().get(pk=tx.pk)

                if tx.status in (
                    Transaction.Status.SUCCESS,
                    Transaction.Status.FAILED,
                ):
                    return tx

                tx.status = Transaction.Status.PROCESSING
                tx.failure_reason = ""
                tx.save(update_fields=[
                    "status",
                    "failure_reason",
                    "updated_at",
                ])

                wallet_ids = sorted(
                    wallet_id
                    for wallet_id in (
                        sender_wallet_id,
                        receiver_wallet_id,
                    )
                    if wallet_id is not None
                )

                locked_wallets = {
                    wallet.pk: wallet
                    for wallet in Wallet.objects.select_for_update()
                    .filter(pk__in=wallet_ids)
                    .order_by("pk")
                }

                locked_sender = (
                    locked_wallets.get(sender_wallet_id)
                    if sender_wallet_id is not None
                    else None
                )

                locked_receiver = (
                    locked_wallets.get(receiver_wallet_id)
                    if receiver_wallet_id is not None
                    else None
                )

                # Validate wallets
                if locked_sender and locked_receiver:
                    if locked_sender.pk == locked_receiver.pk:
                        raise ValidationError(
                            "Sender and receiver wallets must be different."
                        )

                # Validate sender
                if locked_sender:
                    if locked_sender.status != Wallet.Status.ACTIVE:
                        raise WalletUnavailable(
                            "Sender wallet is not active."
                        )

                    if locked_sender.balance < amount:
                        raise InsufficientFunds(
                            "Insufficient wallet balance."
                        )

                # Validate receiver
                if locked_receiver:
                    if locked_receiver.status != Wallet.Status.ACTIVE:
                        raise WalletUnavailable(
                            "Receiver wallet is not active."
                        )

                # Debit sender
                if locked_sender:
                    updated = Wallet.objects.filter(
                        pk=locked_sender.pk,
                        balance__gte=amount,
                        status=Wallet.Status.ACTIVE,
                    ).update(
                        balance=F("balance") - amount
                    )

                    if updated != 1:
                        raise InsufficientFunds(
                            "Insufficient wallet balance."
                        )

                    LedgerEntry.objects.create(
                        wallet=locked_sender,
                        transaction=tx,
                        amount=-amount,
                        entry_type=LedgerEntry.EntryType.DEBIT,
                    )

                    if after_debit is not None:
                        after_debit()

                # Credit receiver
                if locked_receiver:
                    updated = Wallet.objects.filter(
                        pk=locked_receiver.pk,
                        status=Wallet.Status.ACTIVE,
                    ).update(
                        balance=F("balance") + amount
                    )

                    if updated != 1:
                        raise WalletUnavailable(
                            "Receiver wallet is not available."
                        )

                    LedgerEntry.objects.create(
                        wallet=locked_receiver,
                        transaction=tx,
                        amount=amount,
                        entry_type=LedgerEntry.EntryType.CREDIT,
                    )

                tx.status = Transaction.Status.SUCCESS
                tx.failure_reason = ""
                tx.save(update_fields=[
                    "status",
                    "failure_reason",
                    "updated_at",
                ])

                # Run notification and email tasks only after successful commit.
                def _after_commit(tx_id=tx.pk):
                    from apps.notifications.services import NotificationService
                    from apps.notifications.tasks import send_transaction_email

                    try:
                        NotificationService.create_notification_for_transaction(tx_id)
                    except Exception:
                        import logging
                        logging.getLogger(__name__).exception(
                            "Failed to create notification for transaction %s",
                            tx_id,
                        )

                    try:
                        send_transaction_email.delay(tx_id)
                    except Exception:
                        import logging
                        logging.getLogger(__name__).exception(
                            "Failed to enqueue transaction email for transaction %s",
                            tx_id,
                        )


                transaction.on_commit(_after_commit)
            return tx

        except Exception as exc:
            # Financial changes have been rolled back.
            # Record failure separately.
            with transaction.atomic():
                failed_tx = Transaction.objects.select_for_update().get(
                    pk=tx.pk
                )

                if failed_tx.status not in (
                    Transaction.Status.SUCCESS,
                    Transaction.Status.FAILED,
                ):
                    failed_tx.status = Transaction.Status.FAILED
                    failed_tx.failure_reason = str(exc)[:2000]
                    failed_tx.save(update_fields=[
                        "status",
                        "failure_reason",
                        "updated_at",
                    ])

                    AuditService.log(
                        action=AuditAction.TRANSACTION_FAILED,
                        actor=requested_by,
                        entity_type="Transaction",
                        entity_id=failed_tx.reference,
                        metadata={
                            "type": failed_tx.transaction_type,
                            "amount": failed_tx.amount,
                            "reason": failed_tx.failure_reason,
                        },
                    )

            raise

    @classmethod
    def deposit(
        cls,
        *,
        requested_by,
        amount,
        idempotency_key=None,
        description="",
    ):
        wallet = Wallet.objects.get(user=requested_by)

        return cls._process(
            requested_by=requested_by,
            transaction_type=Transaction.Type.DEPOSIT,
            amount=amount,
            receiver_wallet_id=wallet.pk,
            idempotency_key=idempotency_key,
            description=description,
        )

    @classmethod
    def withdraw(
        cls,
        *,
        requested_by,
        amount,
        idempotency_key=None,
        description="",
    ):
        wallet = Wallet.objects.get(user=requested_by)

        return cls._process(
            requested_by=requested_by,
            transaction_type=Transaction.Type.WITHDRAWAL,
            amount=amount,
            sender_wallet_id=wallet.pk,
            idempotency_key=idempotency_key,
            description=description,
        )

    @classmethod
    def transfer(
        cls,
        *,
        requested_by,
        receiver_wallet_id,
        amount,
        idempotency_key=None,
        description="",
        after_debit=None,
    ):
        sender_wallet = Wallet.objects.get(user=requested_by)

        return cls._process(
            requested_by=requested_by,
            transaction_type=Transaction.Type.TRANSFER,
            amount=amount,
            sender_wallet_id=sender_wallet.pk,
            receiver_wallet_id=receiver_wallet_id,
            idempotency_key=idempotency_key,
            description=description,
            after_debit=after_debit,
        )
