from rest_framework import generics
from rest_framework.pagination import PageNumberPagination

from common.permissions import IsAdminRole

from ...models import AuditLog
from .serializers import AuditLogSerializer


class AuditLogPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class AuditLogListView(generics.ListAPIView):

    serializer_class = AuditLogSerializer
    permission_classes = [IsAdminRole]
    pagination_class = AuditLogPagination

    def get_queryset(self):
        queryset = AuditLog.objects.select_related("actor")
        params = self.request.query_params

        for param, lookup in (
            ("action", "action"),
            ("actor_id", "actor_id"),
            ("entity_type", "entity_type"),
            ("entity_id", "entity_id"),
        ):
            value = params.get(param)
            if value:
                queryset = queryset.filter(**{lookup: value})

        return queryset.order_by("-created_at")