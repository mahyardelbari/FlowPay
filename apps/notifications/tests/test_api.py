from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.transactions.services import TransactionService

from common.tests.helpers import make_user, make_wallet


class NotificationListEndpointTests(TestCase):

    def setUp(self):
        self.user_a = make_user("a@example.com")
        self.user_b = make_user("b@example.com")
        self.wallet_a = make_wallet(self.user_a, "1000.00")
        self.wallet_b = make_wallet(self.user_b)

        with self.captureOnCommitCallbacks(execute=True):
            TransactionService.transfer(
                requested_by=self.user_a,
                receiver_wallet_id=self.wallet_b.pk,
                amount=Decimal("100.00"),
                idempotency_key="list-test",
            )

        self.url = reverse("notification-list")

    def test_user_sees_own_notification(self):
        response = auth_client(self.user_a).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_other_user_does_not_see_it(self):
        response = auth_client(self.user_b).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_unauthenticated_request_is_rejected(self):
        from rest_framework.test import APIClient
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))