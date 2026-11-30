from rest_framework import serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):

    actor_email = serializers.CharField(
        source="actor.email",
        read_only=True,
        default=None,
    )

    class Meta:
        model = AuditLog
        fields = (
            "id",
            "created_at",
            "actor",
            "actor_email",
            "action",
            "entity_type",
            "entity_id",
            "metadata",
            "ip_address",
        )
        read_only_fields = fields