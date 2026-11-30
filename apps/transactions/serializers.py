
from decimal import Decimal

from rest_framework import serializers

from .models import Transaction


class MoneyInputSerializer(serializers.Serializer):

    amount = serializers.DecimalField(
        max_digits=20,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )

    description = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=1000,
    )


class TransferInputSerializer(MoneyInputSerializer):

    receiver_wallet_id = serializers.IntegerField(
        min_value=1,
    )


class TransactionSerializer(serializers.ModelSerializer):

    sender_wallet_id = serializers.IntegerField(
        read_only=True,
    )

    receiver_wallet_id = serializers.IntegerField(
        read_only=True,
    )

    class Meta:
        model = Transaction

        fields = (
            "reference",
            "transaction_type",
            "amount",
            "status",
            "sender_wallet_id",
            "receiver_wallet_id",
            "description",
            "failure_reason",
            "created_at",
        )

        read_only_fields = fields
