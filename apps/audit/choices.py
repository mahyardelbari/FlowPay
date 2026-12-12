from django.db import models


class AuditAction(models.TextChoices):
    WALLET_CREATED = "WALLET_CREATED", "Wallet Created"
    WALLET_BLOCKED = "WALLET_BLOCKED", "Wallet Blocked"
    WALLET_UNBLOCKED = "WALLET_UNBLOCKED", "Wallet Unblocked"
    TRANSACTION_CREATED = "TRANSACTION_CREATED", "Transaction Created"
    TRANSACTION_FAILED = "TRANSACTION_FAILED", "Transaction Failed"
    LOGIN_FAILED = "LOGIN_FAILED", "Login Failed"
