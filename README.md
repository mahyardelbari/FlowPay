# FlowPay — Transaction & Wallet Management System

یک سامانه‌ی کیف پول دیجیتال شبیه‌سازی‌شده با Django REST Framework، طراحی‌شده برای مدیریت
ثبت‌نام کاربران، کیف پول، تراکنش‌های مالی (واریز/برداشت/انتقال)، پردازش پس‌زمینه، اعلان‌ها،
گزارش‌گیری و ثبت رویداد (Audit Log) — با تمرکز بر صحت مالی، Atomicity، Idempotency و
مدیریت همزمانی (Concurrency).

> تمام عملیات مالی شبیه‌سازی‌شده‌اند. این پروژه به هیچ درگاه بانکی واقعی متصل نیست.


---

## فهرست مطالب

- [معماری](#معماری)
- [تکنولوژی‌ها](#تکنولوژیها)
- [نحوه‌ی اجرا](#نحوهی-اجرا)
- [ساختار پروژه](#ساختار-پروژه)
- [مدل داده (ERD)](#مدل-داده-erd)
- [مستندات API](#مستندات-api)
- [تصمیمات معماری و Trade-offها](#تصمیمات-معماری-و-trade-offها)
- [محدودیت‌های شناخته‌شده](#محدودیتهای-شناختهشده)
- [تست‌ها](#تستها)

---

## معماری

معماری **Modular Monolith** با جداسازی واضح بین لایه‌ها:

```
Client / Postman / Swagger
        ↓
Django REST API  (View → Serializer → Service)
Users · Wallets · Transactions · Notifications · Reports · Audit
        ↓
PostgreSQL  (منبع اصلی داده، با Constraintهای سطح دیتابیس)
        ↓
Redis → Celery Worker / Beat / Flower  (پردازش پس‌زمینه و زمان‌بندی)
```

منطق کسب‌وکار هیچ‌وقت مستقیم در `View` یا `Serializer` نوشته نشده؛ هر اپ یک
`services.py` دارد که منطق تراکنشی/اتمیک در آن قرار می‌گیرد — این باعث می‌شود
منطق مالی بدون وابستگی به HTTP قابل تست باشد (نمونه: تست‌های Concurrency که
مستقیم سرویس را صدا می‌زنند، نه endpoint را).

---

## تکنولوژی‌ها

| لایه | تکنولوژی |
|---|---|
| زبان / فریم‌ورک | Python 3.13، Django 5.2، Django REST Framework |
| دیتابیس | PostgreSQL 17 |
| صف و پردازش پس‌زمینه | Redis، Celery، Celery Beat |
| مانیتورینگ Worker | Flower |
| احراز هویت | JWT (SimpleJWT) |
| مستندات API | drf-spectacular (OpenAPI / Swagger / ReDoc) |
| Containerization | Docker، Docker Compose |
| تست | Django TestCase، pytest-style assertions |

---

## نحوه‌ی اجرا

### با Docker (پیشنهادی)

```bash
cp .env.docker.example .env.docker   # و مقادیر را پر کن
docker-compose up --build
```

بعد از بالا آمدن:
- API و Swagger: http://localhost:8000/api/docs/
- ReDoc: http://localhost:8000/api/redoc/
- Flower (مانیتورینگ Celery): http://localhost:5555

Migration و ثبت Task زمان‌بندی‌شده (گزارش روزانه) به‌صورت خودکار در هنگام بالا آمدن
کانتینرها اجرا می‌شوند (`docker/entrypoint.sh`).

### اجرای محلی (بدون Docker)

پیش‌نیاز: PostgreSQL و Redis به‌صورت محلی در حال اجرا باشند.

```bash
python -m venv venv
.\venv\Scripts\Activate.ps1      # ویندوز
pip install -r requirements.txt

cp .env.example .env              # و مقادیر را پر کن

python manage.py migrate
python manage.py setup_periodic_tasks
python manage.py runserver
```

در ترمینال‌های جداگانه:

```bash
python -m celery -A config worker -l info -P solo
python -m celery -A config beat -l info
python -m celery -A config flower --port=5555
```

### اجرای تست‌ها

```bash
python manage.py test
```

> تست‌های Concurrency (`apps/transactions/tests/test_concurrency.py`) عمداً روی
> PostgreSQL اجرا می‌شوند، نه SQLite — چون رفتار `select_for_update` و قفل ردیف
> (row locking) در SQLite واقعی نیست و تست را بی‌معنی می‌کند.

---

## ساختار پروژه

```
flowpay/
├── config/                  تنظیمات پروژه، celery.py، urls.py اصلی
├── common/                  BaseModel، Permissionهای مشترک، logging
├── apps/
│   ├── users/                احراز هویت، پروفایل، نقش‌ها (USER/ADMIN/SUPPORT)
│   ├── wallets/               کیف پول، مسدودسازی توسط ادمین
│   ├── transactions/           واریز/برداشت/انتقال، Ledger، Atomicity، Idempotency
│   ├── notifications/         اعلان + ایمیل شبیه‌سازی‌شده (Celery Task)
│   ├── reports/                گزارش تجمیعی + CSV + گزارش روزانه (Celery Beat)
│   └── audit/                  ثبت رویدادهای حساس (Audit Log)
├── docker/entrypoint.sh
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

---

## مدل داده (ERD)

```mermaid
erDiagram
    USER ||--|| WALLET : "has"
    USER ||--o{ TRANSACTION : "requests"
    USER ||--o{ NOTIFICATION : "receives"
    USER ||--o{ AUDITLOG : "acts as"
    WALLET ||--o{ TRANSACTION : "sender_wallet"
    WALLET ||--o{ TRANSACTION : "receiver_wallet"
    WALLET ||--o{ LEDGERENTRY : "has entries"
    TRANSACTION ||--o{ LEDGERENTRY : "generates"
    TRANSACTION ||--o| NOTIFICATION : "triggers"

    USER {
        bigint id PK
        string email UK
        string role "USER / ADMIN / SUPPORT"
        boolean is_active
    }

    WALLET {
        bigint id PK
        bigint user_id FK "UK, one wallet per user"
        decimal balance "CHECK >= 0"
        string currency "IRR only"
        string status "ACTIVE / FROZEN / CLOSED"
    }

    TRANSACTION {
        bigint id PK
        uuid reference UK
        bigint requested_by_id FK
        bigint sender_wallet_id FK "nullable"
        bigint receiver_wallet_id FK "nullable"
        decimal amount "CHECK > 0"
        string transaction_type "DEPOSIT / WITHDRAWAL / TRANSFER"
        string status "PENDING / PROCESSING / SUCCESS / FAILED"
        string idempotency_key "UK per user"
        text failure_reason
    }

    LEDGERENTRY {
        bigint id PK
        bigint wallet_id FK
        bigint transaction_id FK
        decimal amount "DEBIT < 0, CREDIT > 0"
        string entry_type "DEBIT / CREDIT"
        datetime created_at "immutable, append-only"
    }

    NOTIFICATION {
        bigint id PK
        bigint user_id FK
        bigint transaction_id FK "UK, one per transaction"
        string status "UNREAD / READ"
        string email_status "PENDING / SENT / FAILED"
    }

    AUDITLOG {
        bigint id PK
        bigint actor_id FK "nullable"
        string action
        string entity_type
        string entity_id
        json metadata
        string ip_address
        string request_id
    }
```

---

## مستندات API

مستندات کامل و تعاملی در Swagger (`/api/docs/`) و ReDoc (`/api/redoc/`) در دسترس
است. خلاصه‌ی Endpointها:

### Authentication — `/api/v1/auth/`

| متد | مسیر | توضیح |
|---|---|---|
| POST | `register/` | ثبت‌نام (کیف پول به‌صورت خودکار ساخته می‌شود) |
| POST | `login/` | ورود، دریافت Access/Refresh Token |
| POST | `refresh/` | تمدید Access Token |
| GET/PATCH | `me/` | مشاهده/ویرایش پروفایل |
| POST | `change-password/` | تغییر رمز عبور |

### Wallets — `/api/v1/wallets/`

| متد | مسیر | توضیح | دسترسی |
|---|---|---|---|
| GET | `me/` | مشاهده‌ی کیف پول خودم | کاربر لاگین‌کرده |
| POST | `<id>/block/` | مسدودسازی کیف پول | ADMIN |
| GET | `admin/<id>/status/` | مشاهده‌ی وضعیت کیف پول (ادمین) | ADMIN |

### Transactions — `/api/v1/transactions/`

| متد | مسیر | توضیح |
|---|---|---|
| POST | `deposit/` | واریز (شبیه‌سازی‌شده) |
| POST | `withdraw/` | برداشت |
| POST | `transfer/` | انتقال بین دو کیف پول |
| GET | `` | تاریخچه‌ی تراکنش‌ها (با فیلتر status/type/تاریخ و Pagination) |
| GET | `<reference>/` | جزئیات یک تراکنش |

> هدر اختیاری `Idempotency-Key` روی `deposit/`, `withdraw/`, `transfer/` پشتیبانی
> می‌شود تا ارسال تکراری یک درخواست، دوباره پردازش نشود.

### Notifications — `/api/v1/notifications/`

| متد | مسیر | توضیح |
|---|---|---|
| GET | `` | لیست اعلان‌های کاربر (ارسال ایمیل شبیه‌سازی از طریق Celery) |

### Reports — `/api/v1/reports/`  *(فقط ADMIN)*

| متد | مسیر | توضیح |
|---|---|---|
| GET | `summary/` | گزارش تجمیعی (مجموع واریز/برداشت/انتقال، موفق/ناموفق، Top Users) |
| GET | `export/` | همان گزارش، خروجی CSV |

پارامترهای اختیاری: `?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD`

### Audit — `/api/v1/audit/`  *(فقط ADMIN)*

| متد | مسیر | توضیح |
|---|---|---|
| GET | `audit-logs/` | لیست رویدادهای ثبت‌شده (فیلتر بر اساس action/actor/entity) |

---

## تصمیمات معماری و Trade-offها

این بخش دلایل چند تصمیم کلیدی را که ممکن است با راه‌حل «پیچیده‌تر» قابل‌مقایسه
باشند توضیح می‌دهد — انتخاب‌هایی که آگاهانه برای تناسب با scope این پروژه گرفته
شده‌اند:

- **Reporting ساده (نه Dynamic Query Engine):** گزارش‌ها از پیش تعریف‌شده‌اند
  (Summary, Daily Volume, Top Users) به‌جای یک موتور گزارش‌ساز با فیلتر/گروه‌بندی
  دلخواه. برای مقیاس این پروژه، `ORM annotate/aggregate` با فیلتر `Q()` کافی و
  به‌مراتب خواناتر و امن‌تر از یک Query Builder عمومی است. در مقیاس بزرگ‌تر،
  می‌توان یک Dynamic Reporting Engine با whitelist فیلد/عملیات و Cache/Summary
  Table اضافه کرد.

- **منطق Retry جدا از Celery:** تصمیم‌گیری «آیا این آخرین تلاش ارسال ایمیل بود»
  در یک متد ساده‌ی پایتونی (`NotificationService.handle_email_delivery_attempt`)
  قرار دارد، نه داخل خود Celery Task. این باعث می‌شود منطق تجاری بدون وابستگی
  به رفتار نسخه‌ی خاص Celery، به‌صورت قطعی تست شود.

- **Immutability در سطح مدل:** تراکنش‌های `SUCCESS`/`FAILED` و رکوردهای
  `LedgerEntry`/`AuditLog` با override کردن `save()`/`delete()` در خود مدل
  قفل شده‌اند — نه فقط با قرارداد (convention) در کد سرویس. این از تغییر
  تصادفی یا مخرب جلوگیری می‌کند، حتی اگر کد دیگری مستقیم مدل را فراخوانی کند.

- **Notification با `OneToOneField` به `Transaction`:** جلوگیری از اعلان
  تکراری در سطح دیتابیس تضمین می‌شود (نه فقط در کد اپلیکیشن)، حتی اگر Celery
  یک Task را دوبار تحویل دهد.

- **Concurrency با `select_for_update` + قفل مرتب‌شده‌ی کیف پول‌ها:** برای
  جلوگیری از Deadlock در انتقال هم‌زمان دو کاربر به یکدیگر، کیف پول‌ها همیشه
  به ترتیب شناسه (نه ترتیب فرستنده/گیرنده) قفل می‌شوند.

---

## محدودیت‌های شناخته‌شده

- خروجی Export گزارش فقط CSV است؛ Excel (.xlsx) پیاده‌سازی نشده.
- پردازش گزارش‌های سنگین از `iterator()`/Batch استفاده نمی‌کند؛ برای حجم داده‌ی
  این پروژه کافی است، ولی در مقیاس بزرگ باید بازبینی شود.
- Deployment با Gunicorn/Nginx برای Production کامل نشده؛ فعلاً با
  `runserver` در Docker اجرا می‌شود (مناسب توسعه و ارزیابی، نه Production).
- CI/CD (GitHub Actions) پیاده‌سازی نشده (چالش امتیازی).

---

## تست‌ها

| ماژول | پوشش |
|---|---|
| Transactions | Atomicity، Idempotency، Concurrency (Race Condition، Deadlock)، Immutability، دسترسی بین کاربران |
| Wallets | ایجاد خودکار، مسدودسازی توسط ادمین |
| Notifications | عدم تکرار اعلان، عدم تاثیر خرابی ایمیل بر تراکنش مالی، Retry |
| Reports | محاسبات تجمیعی، فیلتر تاریخ، دسترسی ادمین |
| Audit | ثبت رویداد، Immutability، دسترسی محدود به ادمین |

اجرای کامل تست‌ها:
```bash
python manage.py test
```