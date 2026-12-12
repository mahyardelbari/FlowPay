from rest_framework.permissions import BasePermission


class IsAdminRole(BasePermission):

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.role == "ADMIN"
        )
        
        

class IsSupportOrAdmin(BasePermission):

    def has_permission(self, request, view):

        return (
            request.user
            and request.user.is_authenticated
            and request.user.role in ["ADMIN", "SUPPORT"]
        )


class IsReadOnlySupport(BasePermission):

    def has_permission(self, request, view):

        if not request.user.is_authenticated:
            return False

        if request.user.role == "ADMIN":
            return True

        if request.user.role == "SUPPORT":
            return request.method in ["GET", "HEAD", "OPTIONS"]

        return False
