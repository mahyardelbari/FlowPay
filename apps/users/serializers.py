
from django.contrib.auth.password_validation import validate_password

from rest_framework import serializers

from .models import User
from django.db import transaction
from apps.wallets.services import WalletService
class RegisterSerializer(serializers.ModelSerializer):

    password = serializers.CharField(
        write_only=True,
        validators=[validate_password],
    )

    password_confirm = serializers.CharField(
        write_only=True,
    )

    class Meta:

        model = User

        fields = [
            "email",
            "first_name",
            "last_name",
            "password",
            "password_confirm",
        ]

    def validate_email(self, value):

        value = value.strip().lower()

        if User.objects.filter(email=value).exists():

            raise serializers.ValidationError(
                "This email is already registered."
            )

        return value

    def validate(self, attrs):

        if attrs["password"] != attrs["password_confirm"]:

            raise serializers.ValidationError({
                "password_confirm": "Passwords do not match."
            })

        return attrs

    @transaction.atomic
    def create(self, validated_data):
            validated_data.pop("password_confirm")
            password = validated_data.pop("password")

            user = User.objects.create_user(
                password=password,
                role=User.Role.USER,
                is_staff=False,
                is_superuser=False,
                **validated_data,
            )

            WalletService.get_user_wallet(user)

            return user




class UserSerializer(serializers.ModelSerializer):

    class Meta:

        model = User

        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "email",
            "role",
            "created_at",
        ]


class ChangePasswordSerializer(serializers.Serializer):

    old_password = serializers.CharField(
        write_only=True,
    )

    new_password = serializers.CharField(
        write_only=True,
        validators=[validate_password],
    )

    def validate_old_password(self, value):

        user = self.context["request"].user

        if not user.check_password(value):

            raise serializers.ValidationError(
                "Current password is incorrect."
            )

        return value

    def validate(self, attrs):

        if attrs["old_password"] == attrs["new_password"]:

            raise serializers.ValidationError(
                "New password must be different."
            )

        return attrs
