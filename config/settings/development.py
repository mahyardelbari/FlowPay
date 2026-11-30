
from .base import *

DEBUG = True

ALLOWED_HOSTS = [
    "127.0.0.1",
    "localhost",
]

EMAIL_BACKEND = (
    "django.core.mail.backends.console.EmailBackend"
)


"""
1. transaction.atomic() برای تضمین Atomicity.
2. select_for_update() برای قفل‌کردن ردیف کیف پول هنگام انتقال.
3. قفل‌کردن کیف پول‌های فرستنده و گیرنده با ترتیب ثابت بر اساس ID برای کاهش Deadlock.
4. Unique Constraint برای Idempotency و Reference ID.
5. ثبت Ledger و تغییر موجودی در یک تراکنش دیتابیس؛ اگر هر مرحله شکست بخورد، تمام تغییرات مالی Rollback می‌شوند.
"""