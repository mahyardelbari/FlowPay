import json

from django.contrib.auth import get_user_model
from django.core.serializers.json import DjangoJSONEncoder
from .models import AuditAction, AuditLog
from .models import AuditLog


class AuditAction:
    WALLET_CREATED = "WALLET_CREATED"
    WALLET_BLOCKED = "WALLET_BLOCKED"
    WALLET_UNBLOCKED = "WALLET_UNBLOCKED"
    TRANSACTION_CREATED = "TRANSACTION_CREATED"
    TRANSACTION_FAILED = "TRANSACTION_FAILED"
    LOGIN_FAILED = "LOGIN_FAILED"


def get_client_ip(request):
    # Behind Nginx, configure it to set REMOTE_ADDR properly (or parse
    # X-Forwarded-For only from trusted proxies). Never trust it blindly.
    return request.META.get("REMOTE_ADDR") or None
def get_user_agent(request):
    return request.META.get("HTTP_USER_AGENT", "")[:255]

def get_request_id(request):
    return getattr(request, "request_id", "")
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
        if actor is not None and not getattr(actor, "is_authenticated", False):
            actor = None

        clean_metadata = json.loads(
            json.dumps(metadata or {}, cls=DjangoJSONEncoder)
        )

        return AuditLog.objects.create(
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            metadata=clean_metadata,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

    @staticmethod
    def log_failed_login(request):
        User = get_user_model()

        data = request.data if hasattr(request.data, "get") else {}
        email = str(data.get("email") or "").strip().lower()[:255]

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