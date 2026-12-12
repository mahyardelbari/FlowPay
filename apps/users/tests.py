
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser

from rest_framework import status
from rest_framework.test import APITestCase, APIRequestFactory

from common.permissions import (
    IsAdminRole,
    IsSupportOrAdmin,
    IsReadOnlySupport,
)


User = get_user_model()


class AuthenticationTests(APITestCase):

    def setUp(self):
        self.email = "test@example.com"
        self.password = "StrongPassword123!"

        self.user = User.objects.create_user(
            email=self.email,
            password=self.password,
            first_name="Test",
            last_name="User",
        )

        self.login_url = "/api/v1/auth/login/"
        self.register_url = "/api/v1/auth/register/"
        self.profile_url = "/api/v1/auth/me/"
        self.change_password_url = "/api/v1/auth/change-password/"
        self.refresh_url = "/api/v1/auth/refresh/"

    def authenticate(self):
        self.client.force_authenticate(user=self.user)

    # Registration

    def test_user_registration(self):

        response = self.client.post(
            self.register_url,
            {
                "email": "newuser@example.com",
                "first_name": "New",
                "last_name": "User",
                "password": self.password,
                "password_confirm": self.password,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        user = User.objects.get(
            email="newuser@example.com"
        )

        self.assertEqual(user.role, User.Role.USER)
        self.assertTrue(user.check_password(self.password))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_registration_cannot_assign_admin_role(self):

        response = self.client.post(
            self.register_url,
            {
                "email": "attacker@example.com",
                "first_name": "Attacker",
                "last_name": "User",
                "password": self.password,
                "password_confirm": self.password,
                "role": "ADMIN",
                "is_staff": True,
                "is_superuser": True,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        user = User.objects.get(
            email="attacker@example.com"
        )

        self.assertEqual(user.role, User.Role.USER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_registration_with_existing_email_fails(self):

        response = self.client.post(
            self.register_url,
            {
                "email": self.email,
                "first_name": "Duplicate",
                "last_name": "User",
                "password": self.password,
                "password_confirm": self.password,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    # Login

    def test_user_login(self):

        response = self.client.post(
            self.login_url,
            {
                "email": self.email,
                "password": self.password,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_login_with_wrong_password_fails(self):

        response = self.client.post(
            self.login_url,
            {
                "email": self.email,
                "password": "WrongPassword123!",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    # Profile

    def test_profile_requires_authentication(self):

        response = self.client.get(self.profile_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_authenticated_user_can_get_own_profile(self):

        self.authenticate()

        response = self.client.get(self.profile_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data["email"],
            self.email,
        )

        self.assertEqual(
            response.data["role"],
            User.Role.USER,
        )

    def test_user_can_update_own_profile(self):

        self.authenticate()

        response = self.client.patch(
            self.profile_url,
            {
                "first_name": "Updated",
                "last_name": "Account",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.user.refresh_from_db()

        self.assertEqual(self.user.first_name, "Updated")
        self.assertEqual(self.user.last_name, "Account")

    def test_user_cannot_change_own_role(self):

        self.authenticate()

        response = self.client.patch(
            self.profile_url,
            {
                "role": "ADMIN",
            },
            format="json",
        )

        self.user.refresh_from_db()

        self.assertNotEqual(
            self.user.role,
            User.Role.ADMIN,
        )

    # Change Password

    def test_user_can_change_password(self):

        self.authenticate()

        response = self.client.post(
            self.change_password_url,
            {
                "old_password": self.password,
                "new_password": "NewStrongPassword456!",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.check_password(
                "NewStrongPassword456!"
            )
        )

    def test_change_password_with_wrong_old_password_fails(self):

        self.authenticate()

        response = self.client.post(
            self.change_password_url,
            {
                "old_password": "WrongPassword123!",
                "new_password": "NewStrongPassword456!",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.user.refresh_from_db()

        self.assertTrue(
            self.user.check_password(self.password)
        )

    # Refresh Token

    def test_refresh_token(self):

        login_response = self.client.post(
            self.login_url,
            {
                "email": self.email,
                "password": self.password,
            },
            format="json",
        )

        refresh_token = login_response.data["refresh"]

        response = self.client.post(
            self.refresh_url,
            {
                "refresh": refresh_token,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn("access", response.data)

    def test_refresh_without_token_fails(self):

        response = self.client.post(
            self.refresh_url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )


class UserModelTests(APITestCase):

    def test_default_user_role(self):

        user = User.objects.create_user(
            email="default@example.com",
            password="StrongPassword123!",
        )

        self.assertEqual(
            user.role,
            User.Role.USER,
        )

    def test_create_user_normalizes_email(self):

        user = User.objects.create_user(
            email="Test@Example.COM",
            password="StrongPassword123!",
        )

        self.assertEqual(
            user.email,
            "test@example.com",
        )

    def test_create_superuser(self):

        admin = User.objects.create_superuser(
            email="admin@example.com",
            password="StrongPassword123!",
        )

        self.assertEqual(admin.role, User.Role.ADMIN)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_active)

    def test_user_password_is_hashed(self):

        user = User.objects.create_user(
            email="password@example.com",
            password="StrongPassword123!",
        )

        self.assertNotEqual(
            user.password,
            "StrongPassword123!",
        )

        self.assertTrue(
            user.check_password("StrongPassword123!")
        )

    def test_user_full_name(self):

        user = User.objects.create_user(
            email="fullname@example.com",
            password="StrongPassword123!",
            first_name="Test",
            last_name="User",
        )

        self.assertEqual(user.full_name, "Test User")


class PermissionTests(APITestCase):

    def setUp(self):

        self.factory = APIRequestFactory()

        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="StrongPassword123!",
            role=User.Role.ADMIN,
        )

        self.support = User.objects.create_user(
            email="support@example.com",
            password="StrongPassword123!",
            role=User.Role.SUPPORT,
        )

        self.user = User.objects.create_user(
            email="user@example.com",
            password="StrongPassword123!",
            role=User.Role.USER,
        )

    def check_permission(self, permission_class, user, method="GET"):

        request = getattr(self.factory, method.lower())("/")
        request.user = user

        permission = permission_class()

        return permission.has_permission(request, None)

    # IsAdminRole

    def test_admin_can_access_admin_permission(self):

        self.assertTrue(
            self.check_permission(
                IsAdminRole,
                self.admin,
            )
        )

    def test_support_cannot_access_admin_permission(self):

        self.assertFalse(
            self.check_permission(
                IsAdminRole,
                self.support,
            )
        )

    def test_user_cannot_access_admin_permission(self):

        self.assertFalse(
            self.check_permission(
                IsAdminRole,
                self.user,
            )
        )

    def test_anonymous_user_cannot_access_admin_permission(self):

        self.assertFalse(
            self.check_permission(
                IsAdminRole,
                AnonymousUser(),
            )
        )

    # IsSupportOrAdmin

    def test_admin_can_access_support_or_admin_permission(self):

        self.assertTrue(
            self.check_permission(
                IsSupportOrAdmin,
                self.admin,
            )
        )

    def test_support_can_access_support_or_admin_permission(self):

        self.assertTrue(
            self.check_permission(
                IsSupportOrAdmin,
                self.support,
            )
        )

    def test_normal_user_cannot_access_support_or_admin_permission(self):

        self.assertFalse(
            self.check_permission(
                IsSupportOrAdmin,
                self.user,
            )
        )

    # IsReadOnlySupport

    def test_admin_can_access_read_only_support_permission(self):

        self.assertTrue(
            self.check_permission(
                IsReadOnlySupport,
                self.admin,
                "POST",
            )
        )

    def test_support_can_read_using_read_only_permission(self):

        for method in ["GET", "HEAD", "OPTIONS"]:

            with self.subTest(method=method):

                self.assertTrue(
                    self.check_permission(
                        IsReadOnlySupport,
                        self.support,
                        method,
                    )
                )

    def test_support_cannot_write_using_read_only_permission(self):

        for method in ["POST", "PUT", "PATCH", "DELETE"]:

            with self.subTest(method=method):

                self.assertFalse(
                    self.check_permission(
                        IsReadOnlySupport,
                        self.support,
                        method,
                    )
                )

    def test_normal_user_cannot_access_read_only_support_permission(self):

        self.assertFalse(
            self.check_permission(
                IsReadOnlySupport,
                self.user,
            )
        )

    def test_anonymous_user_cannot_access_read_only_support_permission(self):

        self.assertFalse(
            self.check_permission(
                IsReadOnlySupport,
                AnonymousUser(),
            )
        )
