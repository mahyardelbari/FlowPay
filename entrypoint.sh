#!/bin/sh
set -e

echo "Waiting for PostgreSQL at $DB_HOST:$DB_PORT..."

python <<'PYEOF'
import os
import socket
import time

host = os.environ.get("DB_HOST", "db")
port = int(os.environ.get("DB_PORT", 5432))

for _ in range(60):
    try:
        with socket.create_connection((host, port), timeout=2):
            print("Database is reachable.")
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("Database never became reachable.")
PYEOF

python manage.py migrate --noinput
python manage.py setup_periodic_tasks

exec "$@"