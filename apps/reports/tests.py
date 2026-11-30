from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django_celery_beat.models import CrontabSchedule, PeriodicTask
from rest_framework.test import APIClient

from apps.reports.tasks import generate_daily_report
from apps.transactions.services import InsufficientFunds, TransactionService
from apps.users.models import User
from apps.wallets.models import Wallet


def make_user(email, role=None):
    user = User.objects.create_user(
        email=email, password="StrongPassword123!",
    )
    if role:
        user.role = role
        user.save(update_fields=["role"])
    return user


def make_wallet(user, balance="0.00"):
    return Wallet.objects.create(user=user, balance=Decimal(balance))


def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class ReportSummaryTests(TestCase):

    def setUp(self):
        self.admin = make_user("admin@example.com", User.Role.ADMIN)
        self.user = make_user("u@example.com")
        self.receiver_user = make_user("r@example.com")
        self.sender = make_wallet(self.user, "1000.00")
        self.receiver = make_wallet(self.receiver_user)

        with self.captureOnCommitCallbacks(execute=True):
            TransactionService.deposit(
                requested_by=self.user,
                amount=Decimal("200.00"),
                idempotency_key="rep-dep-1",
            )
            TransactionService.transfer(
                requested_by=self.user,
                receiver_wallet_id=self.receiver.pk,
                amount=Decimal("100.00"),
                idempotency_key="rep-tr-1",
            )
            with self.assertRaises(InsufficientFunds):
                TransactionService.withdraw(
                    requested_by=self.user,
                    amount=Decimal("99999.00"),
                    idempotency_key="rep-fail-1",
                )

        self.url = reverse("report-summary")

    def test_admin_gets_correct_totals(self):
        response = auth_client(self.admin).get(self.url)
        self.assertEqual(response.status_code, 200)

        summary = response.data["summary"]
        self.assertEqual(summary["total_deposits"], Decimal("200.00"))
        self.assertEqual(summary["total_transferred"], Decimal("100.00"))
        self.assertEqual(summary["successful_count"], 2)
        self.assertEqual(summary["failed_count"], 1)
        
                
    def test_top_users_contains_the_active_user(self):
        response = auth_client(self.admin).get(self.url)
        top_users = response.data["top_users"]

        self.assertTrue(
            any(u["requested_by_id"] == self.user.pk for u in top_users)
        )

    def test_date_filter_excludes_out_of_range(self):
        response = auth_client(self.admin).get(
            self.url, {"from_date": "2099-01-01"}
        )
        summary = response.data["summary"]
        self.assertEqual(summary["successful_count"], 0)

    def test_invalid_date_range_is_rejected(self):
        response = auth_client(self.admin).get(
            self.url,
            {"from_date": "2026-05-01", "to_date": "2026-01-01"},
        )
        self.assertEqual(response.status_code, 400)

    def test_regular_user_cannot_access_report(self):
        response = auth_client(self.user).get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_cannot_access_report(self):
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))


class ReportExportTests(TestCase):

    def setUp(self):
        self.admin = make_user("admin2@example.com", User.Role.ADMIN)
        self.user = make_user("u2@example.com")
        make_wallet(self.user, "500.00")

        with self.captureOnCommitCallbacks(execute=True):
            TransactionService.deposit(
                requested_by=self.user,
                amount=Decimal("50.00"),
                idempotency_key="rep-csv-1",
            )

        self.url = reverse("report-export")

    def test_export_returns_csv(self):
        response = auth_client(self.admin).get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("attachment", response["Content-Disposition"])

        content = response.content.decode("utf-8")
        self.assertIn("total_deposits", content)
        self.assertIn("50.00", content)

    def test_regular_user_cannot_export(self):
        response = auth_client(self.user).get(self.url)
        self.assertEqual(response.status_code, 403)


class GenerateDailyReportTaskTests(TestCase):

    def setUp(self):
        self.user = make_user("daily@example.com")
        make_wallet(self.user, "1000.00")

    def test_generates_report_for_explicit_date(self):
        with self.captureOnCommitCallbacks(execute=True):
            tx = TransactionService.deposit(
                requested_by=self.user,
                amount=Decimal("75.00"),
                idempotency_key="daily-report-1",
            )

        target_date = tx.created_at.date().isoformat()

        result = generate_daily_report(target_date=target_date)

        self.assertEqual(result["date"], target_date)
        self.assertEqual(
            result["summary"]["total_deposits"], Decimal("75.00")
        )
        self.assertEqual(result["summary"]["successful_count"], 1)

    def test_defaults_to_yesterday_when_no_date_given(self):
        result = generate_daily_report()

        self.assertEqual(result["summary"]["successful_count"], 0)
        self.assertEqual(
            result["summary"]["total_deposits"], Decimal("0.00")
        )

    @patch("apps.reports.tasks._notify_admins_simulated")
    def test_admin_email_failure_does_not_fail_the_task(self, mock_notify):
        mock_notify.side_effect = RuntimeError("SMTP down")

        with self.captureOnCommitCallbacks(execute=True):
            tx = TransactionService.deposit(
                requested_by=self.user,
                amount=Decimal("10.00"),
                idempotency_key="daily-report-2",
            )

        target_date = tx.created_at.date().isoformat()

        result = generate_daily_report(target_date=target_date)
        self.assertEqual(result["summary"]["successful_count"], 1)


class SetupPeriodicTasksCommandTests(TestCase):

    def test_creates_periodic_task(self):
        out = StringIO()
        call_command("setup_periodic_tasks", stdout=out)

        task = PeriodicTask.objects.get(name="daily-report")

        self.assertEqual(task.task, "apps.reports.tasks.generate_daily_report")
        self.assertTrue(task.enabled)
        self.assertEqual(task.crontab.hour, "0")
        self.assertEqual(task.crontab.minute, "5")
        self.assertIn("created", out.getvalue().lower())

    def test_running_twice_does_not_duplicate(self):
        call_command("setup_periodic_tasks")
        call_command("setup_periodic_tasks")

        self.assertEqual(
            PeriodicTask.objects.filter(name="daily-report").count(), 1
        )
        self.assertEqual(CrontabSchedule.objects.count(), 1)

    def test_running_twice_updates_instead_of_erroring(self):
        call_command("setup_periodic_tasks")

        out = StringIO()
        call_command("setup_periodic_tasks", stdout=out)

        self.assertIn("updated", out.getvalue().lower())