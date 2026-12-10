import pytest
from sqlalchemy import func, select

from app.analytics import engine
from app.core.errors import ValidationFailed
from app.models import Campaign, CampaignMetric
from app.services.ingestion import ingest_csv, normalize_channel, parse_csv, sanitize_text

HEADER = "campaign_id,campaign_name,channel,date,impressions,clicks,spend,leads,conversions,revenue\n"


def test_sanitize_blocks_formula_injection():
    assert sanitize_text("=HYPERLINK('x')") == "HYPERLINK('x')"
    assert sanitize_text("+cmd") == "cmd"
    assert sanitize_text("@SUM(A1)") == "SUM(A1)"
    assert sanitize_text("Normal name") == "Normal name"


def test_channel_normalization():
    assert normalize_channel("Facebook") == "meta"
    assert normalize_channel("google_search") == "google_search"
    assert normalize_channel("MySpace") == "other"


def test_parse_rejects_bad_files():
    with pytest.raises(ValidationFailed):
        parse_csv(b"")
    with pytest.raises(ValidationFailed, match="missing required"):
        parse_csv(b"a,b\n1,2\n")
    with pytest.raises(ValidationFailed, match="too large"):
        parse_csv(b"x" * 2048, max_bytes=1024)
    with pytest.raises(ValidationFailed, match="UTF-8"):
        parse_csv(HEADER.encode() + "Caf\xe9".encode("latin-1"))
    with pytest.raises(ValidationFailed, match="Too many rows"):
        parse_csv((HEADER + "C1,A,meta,2026-01-01,10,1,1,1,1,1\n" * 3).encode(), max_rows=2)


def test_row_validation_and_missing_values(db):
    csv = (HEADER
           + "C1,Alpha,meta,2026-01-01,100,10,5.5,2,1,20\n"
           + "C1,Alpha,meta,2026-01-02,100,,5,2,1,\n"        # missing -> 0 (warning)
           + "C1,Alpha,meta,2026-01-03,10,50,5,2,1,1\n"       # clicks > impressions
           + "C1,Alpha,meta,bad-date,10,5,5,2,1,1\n"          # bad date
           + "C1,Alpha,meta,2026-01-04,10,5,-1,2,1,1\n"       # negative
           + ",,meta,2026-01-05,10,5,1,2,1,1\n")              # no campaign
    r = ingest_csv(db, csv.encode())
    assert r.rows_imported == 2 and r.rows_rejected == 4
    assert any("missing numeric" in w for w in r.warnings)
    assert {e["line"] for e in r.errors} == {4, 5, 6, 7}
    m = db.scalar(select(CampaignMetric).where(CampaignMetric.clicks == 0))
    assert m is not None and float(m.revenue) == 0


def test_reupload_is_idempotent(db, csv_bytes):
    ingest_csv(db, csv_bytes, is_synthetic=True)
    r2 = ingest_csv(db, csv_bytes, is_synthetic=True)
    assert r2.campaigns_created == 0 and r2.campaigns_updated == 12
    assert db.scalar(select(func.count(CampaignMetric.id))) == 540
    assert db.scalar(select(func.count(Campaign.id))) == 12


def test_synthetic_data_is_internally_consistent(csv_bytes):
    import io

    import pandas as pd

    df = pd.read_csv(io.BytesIO(csv_bytes))
    assert df["campaign_id"].nunique() >= 10 and df["channel"].nunique() >= 5
    assert df.groupby("campaign_id")["date"].nunique().min() >= 30
    assert (df.clicks <= df.impressions).all() and (df.leads <= df.clicks).all()
    assert (df.conversions <= df.leads).all() and (df[["spend", "revenue"]] >= 0).all().all()
    assert (df.loc[df.conversions == 0, "revenue"] == 0).all()


def test_engine_detects_planted_signals(db, csv_bytes):
    ingest_csv(db, csv_bytes, is_synthetic=True)
    f = engine.analyze_portfolio(engine.load_frame(db))
    assert f["portfolio"]["campaign_count"] == 12 and f["portfolio"]["includes_synthetic_data"]
    assert {"CMP-006", "CMP-011"} <= {u["external_id"] for u in f["underperformers"]}
    stages = {(b["external_id"], b["stage"]) for b in f["bottlenecks"]}
    assert ("CMP-009", "click_to_lead_rate") in stages and ("CMP-012", "lead_to_conversion_rate") in stages
    assert any(t["external_id"] == "CMP-007" and t["direction"] == "declining" for t in f["trends"])
    assert {a["external_id"] for a in f["anomalies"]} == {"CMP-010"}
    assert "CMP-001" not in {u["external_id"] for u in f["underperformers"]}
    # totals reconcile with raw sums
    assert f["portfolio"]["totals"]["clicks"] == sum(c["totals"]["clicks"] for c in f["campaigns"])


def test_engine_empty_frame(db):
    df = engine.load_frame(db)
    assert df.empty
    assert engine.overview(df)["campaign_count"] == 0
    assert engine.daily_trend(df) == [] and engine.detect_anomalies(df) == []
