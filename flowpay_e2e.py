"""
FlowPay - End-to-End Manual API Test
Run from the project root:
    python scripts/e2e_test.py

Requirements:
    pip install requests

The script assumes the endpoints and User model described in the test guide.
It creates uniquely named test users on every run.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import requests


BASE_URL = "http://127.0.0.1:8000"
API = f"{BASE_URL}/api/v1"
PROJECT_ROOT = Path(__file__).resolve().parent
PASSWORD = "StrongPassword123!"
TIMEOUT = 20


class FlowPayTest:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.run_id = uuid.uuid4().hex[:10]
        self.sender_email = f"sender_{self.run_id}@example.com"
        self.receiver_email = f"receiver_{self.run_id}@example.com"
        self.sender_token = ""
        self.receiver_token = ""
        self.sender_wallet_id: int | str | None = None
        self.receiver_wallet_id: int | str | None = None
        self.passed = 0
        self.failed = 0

    def log(self, message: str) -> None:
        print(f"\n[FlowPay] {message}", flush=True)

    def ok(self, message: str) -> None:
        self.passed += 1
        print(f"  [PASS] {message}", flush=True)

    def fail(self, message: str) -> None:
        self.failed += 1
        print(f"  [FAIL] {message}", flush=True)

    @staticmethod
    def show_response(response: requests.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return response.text

    def request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        expected: tuple[int, ...] = (200,),
        **kwargs: Any,
    ) -> Any:
        headers = kwargs.pop("headers", {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        headers.setdefault("Accept", "application/json")

        url = path if path.startswith("http") else f"{API}{path}"
        response = self.session.request(
            method, url, headers=headers, timeout=TIMEOUT, **kwargs
        )
        data = self.show_response(response)

        if response.status_code not in expected:
            response_data = (
                json.dumps(data, ensure_ascii=False, indent=2)
                if isinstance(data, (dict, list))
                else data
            )

            raise RuntimeError(
                f"{method} {url} returned HTTP {response.status_code}\n"
                f"Response: {response_data}"
            )
        return data

    @staticmethod
    def unwrap(data: Any) -> Any:
        """Handle common API response wrappers without assuming one schema."""
        if isinstance(data, dict):
            for key in ("data", "results"):
                value = data.get(key)
                if isinstance(value, (dict, list)):
                    return value
        return data

    @staticmethod
    def find_value(data: Any, keys: tuple[str, ...]) -> Any:
        """Find a field recursively in common response envelopes."""
        if isinstance(data, dict):
            for key in keys:
                if key in data and data[key] is not None:
                    return data[key]
            for value in data.values():
                found = FlowPayTest.find_value(value, keys)
                if found is not None:
                    return found
        elif isinstance(data, list):
            for item in data:
                found = FlowPayTest.find_value(item, keys)
                if found is not None:
                    return found
        return None

    def register(self, email: str, first_name: str, last_name: str) -> None:
        self.request(
            "POST",
            "/auth/register/",
            expected=(200, 201),
            json={
                "email": email,
                "first_name": first_name,
                "last_name": last_name,
                "password": PASSWORD,
                "password_confirm": PASSWORD,
            },
        )
        self.ok(f"Registered {email}")

    def login(self, email: str) -> str:
        data = self.request(
            "POST",
            "/auth/login/",
            expected=(200, 201),
            json={"email": email, "password": PASSWORD},
        )
        token = self.find_value(data, ("access",))
        if not token:
            raise RuntimeError(f"Access token not found in login response: {data}")
        self.ok(f"Login successful: {email}")
        return str(token)

    def get_wallet_id(self, token: str) -> int | str:
        data = self.request("GET", "/wallets/me/", token=token)
        wallets = self.unwrap(data)
        wallet_id = self.find_value(wallets, ("id", "wallet_id"))
        if wallet_id is None:
            raise RuntimeError(f"Wallet ID not found in response: {data}")
        return wallet_id

    def promote_receiver_to_admin(self) -> None:
        code = (
            "from apps.users.models import User; "
            f"u = User.objects.get(email={self.receiver_email!r}); "
            "u.role = 'ADMIN'; u.save(update_fields=['role']); "
            "print('Receiver promoted to ADMIN')"
        )
        result = subprocess.run(
            [sys.executable, "manage.py", "shell", "-c", code],
            cwd=PROJECT_ROOT,
            text=True,
            capture_output=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Could not promote receiver to ADMIN.\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}\n"
            )
        print(result.stdout.strip())
        self.ok("Receiver promoted to ADMIN using Django ORM")

    def run_daily_report_task(self) -> None:
        code = (
            "from apps.reports.tasks import generate_daily_report; "
            "r = generate_daily_report.delay(); print('Task queued:', r.id)"
        )
        result = subprocess.run(
            [sys.executable, "manage.py", "shell", "-c", code],
            cwd=PROJECT_ROOT,
            text=True,
            capture_output=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Could not enqueue daily report task.\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )
        print(result.stdout.strip())
        self.ok("Daily report task queued; check Celery Worker")

    def run(self) -> None:
        self.log("Checking Django API...")
        self.request("GET", "/wallets/me/", expected=(200, 401, 403))
        self.ok("Django API is reachable")

        self.log("1/10 - Registering sender and receiver")
        self.register(self.sender_email, "Ali", "Sender")
        self.register(self.receiver_email, "Sara", "Receiver")

        self.log("2/10 - Logging in as sender and checking wallet")
        self.sender_token = self.login(self.sender_email)
        self.sender_wallet_id = self.get_wallet_id(self.sender_token)
        self.ok(f"Sender wallet ID: {self.sender_wallet_id}")

        self.log("3/10 - Depositing 500.00")
        self.request(
            "POST",
            "/transactions/deposit/",
            token=self.sender_token,
            expected=(200, 201),
            headers={"Idempotency-Key": f"deposit-e2e-{self.run_id}"},
            json={"amount": "500.00", "description": "FlowPay automated E2E deposit"},
        )
        self.ok("Deposit request accepted")

        self.log("4/10 - Checking notifications")
        notifications = None
        email_status = None
        for attempt in range(15):
            notifications = self.request(
                "GET", "/notifications/", token=self.sender_token
            )
            results = self.unwrap(notifications)
            # Take the most recent notification's status, not the
            # first value find_value happens to stumble into.
            if isinstance(results, list) and results:
                email_status = results[0].get("email_status")
            print(f"    attempt {attempt + 1}: email_status={email_status!r}")
            if email_status in ("SENT", "FAILED"):
                break
            time.sleep(1)

        if email_status == "SENT":
            self.ok("Email notification status is SENT")
        elif email_status:
            self.fail(f"Email notification status is {email_status!r}; inspect Worker/logs")
        else:
            self.fail("No email_status found yet; inspect notifications endpoint and Worker")
        self.log("5/10 - Logging in as receiver and finding receiver wallet")
        self.receiver_token = self.login(self.receiver_email)
        self.receiver_wallet_id = self.get_wallet_id(self.receiver_token)
        self.ok(f"Receiver wallet ID: {self.receiver_wallet_id}")

        self.log("6/10 - Transferring 100.00 from sender to receiver")
        self.request(
            "POST",
            "/transactions/transfer/",
            token=self.sender_token,
            expected=(200, 201),
            json={
                "receiver_wallet_id": self.receiver_wallet_id,
                "amount": "100.00",
                "description": "FlowPay automated E2E transfer",
            },
        )
        self.ok("Transfer request accepted")

        self.log("7/10 - Checking transaction history")
        transactions = self.request(
            "GET", "/transactions/", token=self.sender_token
        )
        self.ok("Transaction history endpoint returned successfully")
        print(json.dumps(transactions, ensure_ascii=False, indent=2)[:2500])

        self.log("8/10 - Promoting receiver to ADMIN and blocking sender wallet")
        self.promote_receiver_to_admin()
        self.receiver_token = self.login(self.receiver_email)
        self.request(
            "POST",
            f"/wallets/admin/{self.sender_wallet_id}/status/",
            token=self.receiver_token,
            expected=(200, 201, 204),
        )
        self.ok(f"Sender wallet {self.sender_wallet_id} blocked")

        self.log("9/10 - Checking admin reports and audit logs")
        report = self.request(
            "GET", "/reports/summary/", token=self.receiver_token
        )
        self.ok("Report summary endpoint returned successfully")
        print(json.dumps(report, ensure_ascii=False, indent=2)[:2500])

        audit = self.request(
            "GET", "/audit/audit-logs/", token=self.receiver_token
        )
        self.ok("Audit logs endpoint returned successfully")
        print(json.dumps(audit, ensure_ascii=False, indent=2)[:2500])

        self.log("10/10 - Enqueueing daily report task")
        self.run_daily_report_task()

    def summary(self) -> None:
        print("\n" + "=" * 58)
        print("FLOWPAY E2E RESULT")
        print("=" * 58)
        print(f"Passed: {self.passed}")
        print(f"Failed: {self.failed}")
        print(f"Sender:   {self.sender_email}")
        print(f"Receiver: {self.receiver_email}")
        print(f"Sender wallet ID:   {self.sender_wallet_id}")
        print(f"Receiver wallet ID: {self.receiver_wallet_id}")
        print("=" * 58)
        if self.failed:
            print("Some checks need attention. Review the errors above and service logs.")
        else:
            print("All scripted API steps completed. Verify Celery/Flower for task SUCCESS.")


if __name__ == "__main__":
    tester = FlowPayTest()
    try:
        tester.run()
    except requests.RequestException as exc:
        tester.fail(f"HTTP/network error: {exc}")
    except Exception as exc:
        tester.fail(str(exc))
    finally:
        tester.summary()