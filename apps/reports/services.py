from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Sum, Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.transactions.models import Transaction

ZERO = Decimal("0.00")


class ReportService:
    """
    All reports are scoped to Transaction.requested_by — i.e. volume
    and counts are attributed to the user who initiated the
    transaction, not the receiving wallet's owner. A transfer is
    counted once, under the sender.
    """

    @staticmethod
    def _date_range(date_from=None, date_to=None):
        start = None
        end = None

        if date_from:
            start = timezone.make_aware(
                datetime.combine(date_from, time.min)
            )

        if date_to:
            end = timezone.make_aware(
                datetime.combine(date_to, time.min) + timedelta(days=1)
            )

        return start, end

    @classmethod
    def _base_queryset(cls, date_from=None, date_to=None):
        start, end = cls._date_range(date_from, date_to)
        queryset = Transaction.objects.all()

        if start:
            queryset = queryset.filter(created_at__gte=start)
        if end:
            queryset = queryset.filter(created_at__lt=end)

        return queryset

    @classmethod
    def summary(cls, date_from=None, date_to=None):
        queryset = cls._base_queryset(date_from, date_to)

        totals = queryset.aggregate(
            total_deposits=Sum(
                "amount",
                filter=Q(
                    transaction_type=Transaction.Type.DEPOSIT,
                    status=Transaction.Status.SUCCESS,
                ),
            ),
            total_withdrawals=Sum(
                "amount",
                filter=Q(
                    transaction_type=Transaction.Type.WITHDRAWAL,
                    status=Transaction.Status.SUCCESS,
                ),
            ),
            total_transferred=Sum(
                "amount",
                filter=Q(
                    transaction_type=Transaction.Type.TRANSFER,
                    status=Transaction.Status.SUCCESS,
                ),
            ),
            successful_count=Count(
                "id", filter=Q(status=Transaction.Status.SUCCESS)
            ),
            failed_count=Count(
                "id", filter=Q(status=Transaction.Status.FAILED)
            ),
            pending_count=Count(
                "id",
                filter=Q(status__in=[
                    Transaction.Status.PENDING,
                    Transaction.Status.PROCESSING,
                ]),
            ),
        )

        for key in (
            "total_deposits", "total_withdrawals", "total_transferred"
        ):
            totals[key] = totals[key] or ZERO

        return totals

    @classmethod
    def daily_transfer_volume(cls, date_from=None, date_to=None):
        queryset = cls._base_queryset(date_from, date_to).filter(
            transaction_type=Transaction.Type.TRANSFER,
            status=Transaction.Status.SUCCESS,
        )

        return list(
            queryset
            .annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(
                total_amount=Sum("amount"),
                transaction_count=Count("id"),
            )
            .order_by("day")
        )

    @classmethod
    def top_users_by_volume(cls, date_from=None, date_to=None, limit=10):
        queryset = cls._base_queryset(date_from, date_to).filter(
            status=Transaction.Status.SUCCESS,
        )

        return list(
            queryset
            .values("requested_by_id", "requested_by__email")
            .annotate(
                total_volume=Sum("amount"),
                transaction_count=Count("id"),
            )
            .order_by("-total_volume")[:limit]
        )

    @classmethod
    def full_report(cls, date_from=None, date_to=None):
        return {
            "date_from": date_from,
            "date_to": date_to,
            "summary": cls.summary(date_from, date_to),
            "daily_transfer_volume": cls.daily_transfer_volume(
                date_from, date_to
            ),
            "top_users": cls.top_users_by_volume(date_from, date_to),
        }