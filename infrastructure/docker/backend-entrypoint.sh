#!/bin/sh
# Wait for Postgres, apply migrations, seed synthetic data (idempotent), then start the API.
set -e
echo "Waiting for database..."
python - <<'PY'
import time, sys
from sqlalchemy import create_engine, text
from app.core.config import get_settings
url = get_settings().database_url
for i in range(60):
    try:
        with create_engine(url).connect() as c:
            c.execute(text("SELECT 1"))
        print("Database is ready.")
        sys.exit(0)
    except Exception as exc:
        print(f"  not ready ({type(exc).__name__}), retrying...")
        time.sleep(2)
sys.exit("Database never became ready.")
PY
alembic upgrade head
if [ "${SEED_ON_START:-true}" = "true" ]; then
  python -m app.seed
fi
exec "$@"
