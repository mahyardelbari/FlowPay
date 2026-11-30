
from django.db import models

from django.contrib.auth.models import (
    AbstractBaseUser,
    PermissionsMixin,
)

from common.models import BaseModel
from .managers import CustomUserManager


class User(AbstractBaseUser, PermissionsMixin, BaseModel):

    class Role(models.TextChoices):

        USER = "USER", "User"

        ADMIN = "ADMIN", "Admin"

        SUPPORT = "SUPPORT", "Support"


    email = models.EmailField(
        unique=True,
        max_length=255,
    )

    first_name = models.CharField(
        max_length=100,
        blank=True,
    )

    last_name = models.CharField(
        max_length=100,
        blank=True,
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.USER,
        db_index=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    is_staff = models.BooleanField(
        default=False,
    )

    objects = CustomUserManager()

    USERNAME_FIELD = "email"

    REQUIRED_FIELDS = [
        "first_name",
        "last_name",
    ]

    class Meta:

        db_table = "users"

        ordering = ["-created_at"]

        indexes = [

            models.Index(
                fields=["email"],
                name="user_email_idx",
            ),

            models.Index(
                fields=["role", "is_active"],
                name="user_role_active_idx",
            ),

        ]

    def __str__(self):

        return self.email

    @property
    def full_name(self):

        return f"{self.first_name} {self.last_name}".strip()
