
from decimal import Decimal

from rest_framework.test import APIClient

from apps.users.models import User
from apps.wallets.models import Wallet


def make_user(email, role=None):
    user = User.objects.create_user(
        email=email,
        password="StrongPassword123!",
    )

    if role:
        user.role = role
        user.save(update_fields=["role"])

    return user


def make_wallet(user, balance="0.00"):
    return Wallet.objects.create(
        user=user,
        balance=Decimal(balance),
    )


def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client
