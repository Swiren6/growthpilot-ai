"""CSV ingestion with strict validation.

Accepted format (one row per campaign per day):
    campaign_id, campaign_name, channel, date, impressions, clicks, spend,
    leads, conversions, revenue[, objective]

Validation rules
* file size limit (MAX_UPLOAD_MB) and row limit (MAX_UPLOAD_ROWS)
* UTF-8 text, required header columns present
* each row: valid date, non-negative numbers, clicks <= impressions
* missing numeric values are filled with 0 and reported as a warning;
  rows missing campaign or date are rejected
* text cells are stripped of spreadsheet-formula prefixes (CSV injection)
* (campaign, date) duplicates within a file: the last row wins (warning)
* existing (campaign, date) rows in the DB are updated (idempotent re-upload)
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.models import CHANNELS, Campaign, CampaignMetric

REQUIRED = ["campaign_name", "date", "impressions", "clicks", "spend", "leads", "conversions", "revenue"]
NUMERIC_INT = ["impressions", "clicks", "leads", "conversions"]
NUMERIC_FLOAT = ["spend", "revenue"]
MAX_ERRORS_REPORTED = 50
_FORMULA_PREFIX = re.compile(r"^[=+\-@\t\r]+")
_CHANNEL_ALIASES = {
    "google": "google_search", "google ads": "google_search", "search": "google_search", "bing": "google_search",
    "facebook": "meta", "instagram": "meta", "fb": "meta", "linkedin ads": "linkedin", "yt": "youtube",
}


@dataclass
class IngestionReport:
    rows_received: int = 0
    rows_imported: int = 0
    rows_rejected: int = 0
    campaigns_created: int = 0
    campaigns_updated: int = 0
    errors: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__


def sanitize_text(value: object, max_len: int = 200) -> str:
    s = "" if value is None or (isinstance(value, float) and np.isnan(value)) else str(value)
    s = _FORMULA_PREFIX.sub("", s.strip())
    s = re.sub(r"[\x00-\x1f\x7f]", "", s)
    return s[:max_len]


def normalize_channel(value: object) -> str:
    s = sanitize_text(value, 64).lower().replace("-", "_")
    s = _CHANNEL_ALIASES.get(s.replace("_", " "), s)
    return s if s in CHANNELS else "other"


def slugify(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").upper()[:60] or "CAMPAIGN"


def parse_csv(content: bytes, *, max_bytes: int | None = None, max_rows: int | None = None) -> pd.DataFrame:
    settings = get_settings()
    max_bytes = max_bytes or int(settings.max_upload_mb * 1024 * 1024)
    max_rows = max_rows or settings.max_upload_rows
    if not content:
        raise ValidationFailed("The uploaded file is empty.")
    if len(content) > max_bytes:
        raise ValidationFailed(f"File too large: limit is {max_bytes // (1024 * 1024)} MB.")
    if b"\x00" in content[:4096]:
        raise ValidationFailed("The file does not look like a text CSV.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationFailed("The file must be UTF-8 encoded.") from exc
    try:
        df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=True, skipinitialspace=True)
    except Exception as exc:  # pandas raises several parser error types
        raise ValidationFailed("Could not parse CSV.", {"reason": str(exc)[:200]}) from exc
    df.columns = [sanitize_text(c, 64).lower().replace(" ", "_") for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValidationFailed("CSV is missing required columns.", {"missing": missing, "required": REQUIRED})
    if len(df) == 0:
        raise ValidationFailed("CSV has a header but no data rows.")
    if len(df) > max_rows:
        raise ValidationFailed(f"Too many rows: limit is {max_rows}.")
    return df


def validate_rows(df: pd.DataFrame, report: IngestionReport) -> list[dict]:
    report.rows_received = len(df)
    clean: dict[tuple[str, date], dict] = {}
    filled_missing = 0
    for i, row in df.iterrows():
        line = int(i) + 2  # header is line 1
        name = sanitize_text(row.get("campaign_name"))
        ext = sanitize_text(row.get("campaign_id"), 64) if "campaign_id" in df.columns else ""
        if not name and not ext:
            report.errors.append({"line": line, "error": "Missing campaign_name/campaign_id."})
            continue
        ext = ext or slugify(name)
        name = name or ext
        try:
            d = pd.to_datetime(row.get("date"), errors="raise").date()
        except Exception:
            report.errors.append({"line": line, "error": f"Invalid date: {sanitize_text(row.get('date'), 30)!r}"})
            continue
        values: dict[str, float] = {}
        bad = False
        for col in NUMERIC_INT + NUMERIC_FLOAT:
            raw = row.get(col)
            if raw is None or (isinstance(raw, float) and np.isnan(raw)) or str(raw).strip() == "":
                values[col] = 0
                filled_missing += 1
                continue
            try:
                v = float(str(raw).replace(",", "").replace("$", "").strip())
            except ValueError:
                report.errors.append({"line": line, "error": f"Non-numeric value in {col}: {sanitize_text(raw, 30)!r}"})
                bad = True
                break
            if np.isnan(v) or np.isinf(v) or v < 0:
                report.errors.append({"line": line, "error": f"{col} must be a non-negative number."})
                bad = True
                break
            values[col] = v
        if bad:
            continue
        for col in NUMERIC_INT:
            values[col] = int(round(values[col]))
        if values["clicks"] > values["impressions"]:
            report.errors.append({"line": line, "error": "clicks cannot exceed impressions."})
            continue
        key = (ext, d)
        if key in clean:
            report.warnings.append(f"Line {line}: duplicate {ext} on {d}; the last row wins.")
        clean[key] = {
            "external_id": ext, "name": name,
            "channel": normalize_channel(row.get("channel")) if "channel" in df.columns else "other",
            "objective": sanitize_text(row.get("objective"), 32) or "conversions" if "objective" in df.columns
            else "conversions",
            "date": d, **values,
        }
    if filled_missing:
        report.warnings.append(f"{filled_missing} missing numeric value(s) were treated as 0.")
    report.rows_rejected = report.rows_received - len(clean) - sum(
        1 for w in report.warnings if "duplicate" in w
    )
    report.errors = report.errors[:MAX_ERRORS_REPORTED]
    return list(clean.values())


def ingest_csv(db: Session, content: bytes, *, is_synthetic: bool = False, source: str = "upload") -> IngestionReport:
    report = IngestionReport()
    df = parse_csv(content)
    rows = validate_rows(df, report)
    if not rows:
        raise ValidationFailed("No valid rows to import.", report.as_dict())

    existing = {c.external_id: c for c in db.scalars(
        select(Campaign).where(Campaign.external_id.in_({r["external_id"] for r in rows}))
    )}
    for r in rows:
        if r["external_id"] in existing:
            continue
        c = Campaign(external_id=r["external_id"], name=r["name"], channel=r["channel"], objective=r["objective"],
                     is_synthetic=is_synthetic, source=source)
        db.add(c)
        existing[r["external_id"]] = c
        report.campaigns_created += 1
    db.flush()
    report.campaigns_updated = len({r["external_id"] for r in rows}) - report.campaigns_created

    payload = [{
        "campaign_id": existing[r["external_id"]].id, "date": r["date"],
        **{k: r[k] for k in NUMERIC_INT + NUMERIC_FLOAT},
    } for r in rows]
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        import uuid as _uuid

        from app.database.base import utcnow

        now = utcnow()
        for p in payload:
            p.update(id=_uuid.uuid4(), created_at=now, updated_at=now)
        for i in range(0, len(payload), 1000):
            stmt = pg_insert(CampaignMetric).values(payload[i:i + 1000])
            stmt = stmt.on_conflict_do_update(
                constraint="uq_campaign_metrics_campaign_date",
                set_={k: stmt.excluded[k] for k in [*NUMERIC_INT, *NUMERIC_FLOAT, "updated_at"]},
            )
            db.execute(stmt)
    else:  # portable fallback
        for p in payload:
            m = db.scalar(select(CampaignMetric).where(CampaignMetric.campaign_id == p["campaign_id"],
                                                       CampaignMetric.date == p["date"]))
            if m:
                for k in NUMERIC_INT + NUMERIC_FLOAT:
                    setattr(m, k, p[k])
            else:
                db.add(CampaignMetric(**p))

    # refresh date ranges
    for c in existing.values():
        dates = [r["date"] for r in rows if r["external_id"] == c.external_id]
        if dates:
            c.start_date = min([d for d in [c.start_date, *dates] if d])
            c.end_date = max([d for d in [c.end_date, *dates] if d])
    report.rows_imported = len(payload)
    db.commit()
    return report
