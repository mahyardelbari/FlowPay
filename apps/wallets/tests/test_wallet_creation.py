from django.test import TestCase

from apps.users.models import User
from apps.users.serializers import RegisterSerializer
from apps.wallets.models import Wallet


class WalletCreationTests(TestCase):

    def test_registration_creates_one_irr_wallet(self):
        serializer = RegisterSerializer(data={
            "email": "wallet@example.com",
            "first_name": "Test",
            "last_name": "User",
            "password": "StrongPassword123!",
            "password_confirm": "StrongPassword123!",
        })

        self.assertTrue(serializer.is_valid(), serializer.errors)

        user = serializer.save()

        wallets = Wallet.objects.filter(user=user)

        self.assertEqual(wallets.count(), 1)

        wallet = wallets.get()

        self.assertEqual(wallet.balance, 0)
        self.assertEqual(wallet.currency, "IRR")
        self.assertEqual(wallet.status, Wallet.Status.ACTIVE)

    def test_wallet_service_does_not_create_duplicate_wallet(self):
        from apps.wallets.services import WalletService

        user = User.objects.create_user(
            email="duplicate@example.com",
            password="StrongPassword123!",
        )

        first = WalletService.get_user_wallet(user)
        second = WalletService.get_user_wallet(user)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            Wallet.objects.filter(user=user).count(),
            1,
        )