from rest_framework.permissions import BasePermission

from .roles import is_admin, is_support_or_admin


class IsAdminRole(BasePermission):

    def has_permission(self, request, view):
        return is_admin(request.user)


class IsSupportOrAdmin(BasePermission):

    def has_permission(self, request, view):
        return is_support_or_admin(request.user)


class IsReadOnlySupport(BasePermission):

    def has_permission(self, request, view):
        user = request.user

        if is_admin(user):
            return True

        if is_support_or_admin(user):
            return request.method in ("GET", "HEAD", "OPTIONS")

        return False