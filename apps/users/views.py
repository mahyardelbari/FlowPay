
from django.utils.decorators import method_decorator

from django_ratelimit.decorators import ratelimit

from rest_framework import generics, status
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from rest_framework_simplejwt.views import TokenObtainPairView

from .models import User
from .serializers import (
    RegisterSerializer,
    UserSerializer,
    ChangePasswordSerializer,
)
from rest_framework.exceptions import AuthenticationFailed
from apps.audit.services import AuditService


class RegisterView(generics.CreateAPIView):

    queryset = User.objects.all()

    serializer_class = RegisterSerializer

    permission_classes = [AllowAny]


@method_decorator(
    ratelimit(key="ip", rate="5/m", block=True),
    name="dispatch",
)
class LoginView(TokenObtainPairView):

    permission_classes = [AllowAny]
    def post(self, request, *args, **kwargs):
        try:
            return super().post(request, *args, **kwargs)
        except AuthenticationFailed:
            AuditService.log_failed_login(request)
            raise

class MeView(generics.RetrieveUpdateAPIView):

    serializer_class = UserSerializer

    permission_classes = [IsAuthenticated]

    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):

        return self.request.user


class ChangePasswordView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = ChangePasswordSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        request.user.set_password(
            serializer.validated_data["new_password"]
        )

        request.user.save(update_fields=["password"])

        return Response(
            {
                "message": "Password changed successfully."
            },
            status=status.HTTP_200_OK,
        )
