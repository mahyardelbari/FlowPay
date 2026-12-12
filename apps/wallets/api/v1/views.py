from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.views import APIView

from common.permissions import IsAdminRole
from common.request_context import get_client_ip, get_request_id

from apps.wallets.models import Wallet
from apps.wallets.services import WalletService

from .serializers import WalletSerializer


class MyWalletView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):
        wallet = WalletService.get_user_wallet(request.user)

        return Response(
            WalletSerializer(wallet).data,
            status=status.HTTP_200_OK,
        )


class AdminWalletStatusView(APIView):
    """
    Single admin endpoint for changing a wallet's status.
    Body: {"action": "freeze" | "unfreeze"}
    Replaces the earlier separate BlockWalletView, keeping one
    consistent path for admin actions with full audit logging.
    """

    permission_classes = [IsAuthenticated, IsAdminRole]

    ACTIONS = {
        "freeze": WalletService.freeze_wallet,
        "unfreeze": WalletService.unfreeze_wallet,
    }

    def post(self, request, wallet_id):
        action = request.data.get("action")
        handler = self.ACTIONS.get(action)

        if handler is None:
            return Response(
                {"detail": "Action must be 'freeze' or 'unfreeze'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            wallet = handler(
                wallet_id,
                request.user,
                ip_address=get_client_ip(request),
                request_id=get_request_id(request),
            )
        except Wallet.DoesNotExist:
            raise NotFound("Wallet not found.")
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)})

        return Response(WalletSerializer(wallet).data)