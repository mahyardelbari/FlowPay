
from django.contrib import admin

from .models import Transaction, LedgerEntry


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):

    list_display = (
        "reference",
        "requested_by",
        "transaction_type",
        "amount",
        "status",
        "created_at",
    )

    list_filter = (
        "transaction_type",
        "status",
        "created_at",
    )

    search_fields = (
        "reference",
        "requested_by__email",
        "idempotency_key",
    )

    readonly_fields = (
        "reference",
        "requested_by",
        "idempotency_key",
        "sender_wallet",
        "receiver_wallet",
        "amount",
        "transaction_type",
        "status",
        "description",
        "failure_reason",
        "created_at",
        "updated_at",
    )

    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LedgerEntry)
class LedgerEntryAdmin(admin.ModelAdmin):

    list_display = (
        "wallet",
        "transaction",
        "amount",
        "entry_type",
        "created_at",
    )

    list_filter = (
        "entry_type",
        "created_at",
    )

    search_fields = (
        "wallet__user__email",
        "transaction__reference",
    )

    readonly_fields = (
        "wallet",
        "transaction",
        "amount",
        "entry_type",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
