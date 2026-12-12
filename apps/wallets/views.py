

from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.views import APIView
from apps.audit.services import get_client_ip, get_request_id  # import جدید

from apps.audit.services import get_client_ip
from .models import Wallet
from .serializers import WalletSerializer
from .services import WalletService
from common.permissions import IsAdminRole

class MyWalletView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):
        wallet = WalletService.get_user_wallet(request.user)

        return Response(
            WalletSerializer(wallet).data,
            status=status.HTTP_200_OK,
        )


class AdminWalletStatusView(APIView):

    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, wallet_id):
        action = request.data.get("action")

        if action == "freeze":
            wallet = WalletService.freeze_wallet(
                wallet_id,
                request.user,
            )

        elif action == "unfreeze":
            wallet = WalletService.unfreeze_wallet(
                wallet_id,
                request.user,
            )

        else:
            return Response(
                {"detail": "Action must be freeze or unfreeze."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(WalletSerializer(wallet).data)


class BlockWalletView(APIView):

    permission_classes = [IsAdminRole]

    def post(self, request, wallet_id):
        try:
            wallet = WalletService.freeze_wallet(
                wallet_id,
                request.user,
                ip_address=get_client_ip(request),
                request_id=get_request_id(request),   # ← این خط جدید
            )
        except Wallet.DoesNotExist:
            raise NotFound("Wallet not found.")
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)})

        return Response(WalletSerializer(wallet).data)