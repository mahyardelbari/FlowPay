from django.contrib.auth import get_user_model

from .models import AuditLog
from apps.audit.choices import AuditAction
from common.actor import normalize_actor
from common.metadata import normalize_metadata
from common.request_context import (
    get_client_ip,
    get_user_agent,
    get_request_id,
)


class AuditService:

    @staticmethod
    def log(
        *,
        action,
        entity_type,
        entity_id="",
        actor=None,
        metadata=None,
        ip_address=None,
        user_agent="",
        request_id="",
    ):
        return AuditLog.objects.create(
            actor=normalize_actor(actor),
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            metadata=normalize_metadata(metadata),
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

    @staticmethod
    def log_failed_login(request):
        User = get_user_model()

        data = request.data if hasattr(request.data, "get") else {}

        email = str(
            data.get("email") or ""
        ).strip().lower()[:255]

        user = (
            User.objects.filter(email__iexact=email).first()
            if email
            else None
        )

        return AuditService.log(
            action=AuditAction.LOGIN_FAILED,
            actor=user,
            entity_type="User",
            entity_id=user.pk if user else "",
            metadata={"email": email},
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            request_id=get_request_id(request),
        )