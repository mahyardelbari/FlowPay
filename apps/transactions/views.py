
from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework import generics, status
from rest_framework.exceptions import ValidationError, APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination

from .models import Transaction
from .serializers import (
    MoneyInputSerializer,
    TransferInputSerializer,
    TransactionSerializer,
)
from .services import (
    TransactionService,
    FinancialOperationError,
    InsufficientFunds,
    WalletUnavailable,
    IdempotencyConflict,
)
from django.db.models import Q

class Conflict(APIException):
    status_code = 409
    default_detail = "Request conflicts with an existing operation."
    default_code = "conflict"


def execute_operation(operation):
    try:
        return operation()

    except IdempotencyConflict as exc:
        raise Conflict(str(exc))

    except (InsufficientFunds, WalletUnavailable) as exc:
        raise ValidationError({"detail": str(exc)})

    except DjangoValidationError as exc:
        raise ValidationError({"detail": exc.messages})

    except FinancialOperationError as exc:
        raise ValidationError({"detail": str(exc)})


class TransactionPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class DepositView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = MoneyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        tx = execute_operation(
            lambda: TransactionService.deposit(
                requested_by=request.user,
                amount=data["amount"],
                idempotency_key=request.headers.get(
                    "Idempotency-Key"
                ),
                description=data.get("description", ""),
            )
        )

        return Response(
            TransactionSerializer(tx).data,
            status=status.HTTP_200_OK if tx.status == Transaction.Status.SUCCESS
            else status.HTTP_202_ACCEPTED,
        )


class WithdrawalView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = MoneyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        tx = execute_operation(
            lambda: TransactionService.withdraw(
                requested_by=request.user,
                amount=data["amount"],
                idempotency_key=request.headers.get(
                    "Idempotency-Key"
                ),
                description=data.get("description", ""),
            )
        )

        return Response(TransactionSerializer(tx).data)


class TransferView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = TransferInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        tx = execute_operation(
            lambda: TransactionService.transfer(
                requested_by=request.user,
                receiver_wallet_id=data["receiver_wallet_id"],
                amount=data["amount"],
                idempotency_key=request.headers.get(
                    "Idempotency-Key"
                ),
                description=data.get("description", ""),
            )
        )

        return Response(TransactionSerializer(tx).data)


class TransactionListView(generics.ListAPIView):

    serializer_class = TransactionSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = TransactionPagination


    def get_queryset(self):
        user = self.request.user

        queryset = Transaction.objects.filter(
            Q(requested_by=user)
            | Q(sender_wallet__user=user)
            | Q(receiver_wallet__user=user)
        ).select_related(
            "sender_wallet",
            "receiver_wallet",
        ).distinct()

        status_filter = self.request.query_params.get("status")
        type_filter = self.request.query_params.get("type")
        date_from = self.request.query_params.get("from_date")
        date_to = self.request.query_params.get("to_date")

        if status_filter:
            if status_filter not in Transaction.Status.values:
                raise ValidationError({"status": "Invalid status."})
            queryset = queryset.filter(status=status_filter)

        if type_filter:
            if type_filter not in Transaction.Type.values:
                raise ValidationError({"type": "Invalid type."})
            queryset = queryset.filter(transaction_type=type_filter)

        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)

        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)

        return queryset.order_by("-created_at")



class TransactionDetailView(generics.RetrieveAPIView):

    serializer_class = TransactionSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "reference"

    def get_queryset(self):
        user = self.request.user
        return Transaction.objects.filter(
            Q(requested_by=user)
            | Q(sender_wallet__user=user)
            | Q(receiver_wallet__user=user)
        ).select_related("sender_wallet", "receiver_wallet").distinct()
