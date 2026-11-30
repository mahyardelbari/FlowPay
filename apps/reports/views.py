import csv

from django.http import HttpResponse

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions import IsAdminRole

from .serializers import ReportQuerySerializer
from .services import ReportService


class ReportSummaryView(APIView):

    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        query = ReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        data = query.validated_data

        report = ReportService.full_report(
            date_from=data.get("from_date"),
            date_to=data.get("to_date"),
        )

        return Response(report)


class ReportExportView(APIView):

    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        query = ReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        data = query.validated_data
        date_from = data.get("from_date")
        date_to = data.get("to_date")

        summary = ReportService.summary(date_from, date_to)
        daily = ReportService.daily_transfer_volume(date_from, date_to)

        response = HttpResponse(content_type="text/csv")
        filename = f"flowpay-report-{date_from or 'all'}_{date_to or 'all'}.csv"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'

        writer = csv.writer(response)

        writer.writerow(["FlowPay Transaction Report"])
        writer.writerow(["From", date_from or "-"])
        writer.writerow(["To", date_to or "-"])
        writer.writerow([])

        writer.writerow(["Metric", "Value"])
        for key, value in summary.items():
            writer.writerow([key, value])
        writer.writerow([])

        writer.writerow(["Day", "Total Transfer Amount", "Transaction Count"])
        for row in daily:
            writer.writerow([
                row["day"],
                row["total_amount"],
                row["transaction_count"],
            ])

        return response