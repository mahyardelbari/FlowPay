
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.audit.services import AuditAction

from common.tests.helpers import (
    make_user,

)



LOGIN_URL = "/api/v1/auth/login/"


# ---------------------------------------------------------------------
# Login Audit Tests
# ---------------------------------------------------------------------

class LoginAuditTests(TestCase):

    def setUp(self):
        cache.clear()

        self.user = make_user("login@example.com")

    def test_failed_login_is_logged_without_password(self):
        response = APIClient().post(
            LOGIN_URL,
            {
                "email": "login@example.com",
                "password": "wrong-pass-xyz",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 401)

        log = AuditLog.objects.get(
            action=AuditAction.LOGIN_FAILED,
        )

        self.assertEqual(log.actor, self.user)
        self.assertEqual(
            log.metadata["email"],
            "login@example.com",
        )
        self.assertEqual(log.ip_address, "127.0.0.1")

        self.assertNotIn(
            "wrong-pass-xyz",
            str(log.metadata),
        )

    def test_failed_login_for_unknown_email_is_logged_without_actor(self):
        response = APIClient().post(
            LOGIN_URL,
            {
                "email": "ghost@example.com",
                "password": "whatever123",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 401)

        log = AuditLog.objects.get(
            action=AuditAction.LOGIN_FAILED,
        )

        self.assertIsNone(log.actor)
        self.assertEqual(log.entity_id, "")

    def test_successful_login_is_not_logged_as_failed(self):
        response = APIClient().post(
            LOGIN_URL,
            {
                "email": "login@example.com",
                "password": "StrongPassword123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            AuditLog.objects.filter(
                action=AuditAction.LOGIN_FAILED,
            ).exists()
        )
