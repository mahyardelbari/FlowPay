
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from apps.users.models import User
from apps.audit.services import AuditService

from common.tests.helpers import (
    make_user,
    auth_client,
)



# ---------------------------------------------------------------------
# Audit Log Endpoint Tests
# ---------------------------------------------------------------------

class AuditLogEndpointTests(TestCase):

    def setUp(self):
        self.admin = make_user(
            "admin@example.com",
            User.Role.ADMIN,
        )

        self.user = make_user("user@example.com")

        self.url = reverse("admin-audit-logs")

        AuditService.log(
            action="A",
            entity_type="X",
            actor=self.user,
        )

        AuditService.log(
            action="B",
            entity_type="X",
            actor=self.user,
        )

    def test_admin_can_list_logs(self):
        response = auth_client(self.admin).get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)

    def test_admin_can_filter_by_action(self):
        response = auth_client(self.admin).get(
            self.url,
            {"action": "A"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_regular_user_cannot_list_logs(self):
        response = auth_client(self.user).get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_anonymous_cannot_list_logs(self):
        response = APIClient().get(self.url)

        self.assertIn(
            response.status_code,
            (401, 403),
        )
