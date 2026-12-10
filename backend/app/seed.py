"""Seed the database with the synthetic dataset and starter lessons.

Idempotent: re-running updates metrics in place and skips existing lessons.
Usage:  python -m app.seed            (seed if empty)
        python -m app.seed --force    (re-import the CSV even if data exists)
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from sqlalchemy import select

from app.core.logging import configure_logging
from app.database.session import SessionLocal
from app.models import Campaign, KnowledgeEntry
from app.services import knowledge
from app.services.autonomy import get_autonomy
from app.services.ingestion import ingest_csv

DATA = Path(__file__).resolve().parents[1] / "data" / "synthetic_campaigns.csv"
logger = logging.getLogger("seed")

# Illustrative starter lessons so retrieval has something to work with on a
# fresh install. Clearly labelled as seed data, not results.
STARTER_LESSONS = [
    dict(title="Seed lesson: creative refreshes on display fatigue", lesson_type="insight", channel="display",
         kpi="ctr", tags=["creative", "fatigue", "seed"],
         content="Illustrative seed lesson (not a measured result). When display CTR declines steadily over weeks, "
                 "test a new creative set against the current best ad before changing bids or audiences."),
    dict(title="Seed lesson: shorter lead forms on video traffic", lesson_type="failure", channel="youtube",
         kpi="conversion_rate", tags=["landing page", "form", "seed"],
         content="Illustrative seed lesson (not a measured result). Simply removing form fields did not lift "
                 "click-to-lead rate for cold video traffic; message match between the video and the page "
                 "headline mattered more."),
    dict(title="Seed lesson: fast follow-up on webinar leads", lesson_type="success", channel="linkedin",
         kpi="conversion_rate", tags=["nurture", "sales", "seed"],
         content="Illustrative seed lesson (not a measured result). Contacting webinar leads within an hour and "
                 "sending an objection-handling email sequence improved lead-to-customer conversion."),
    dict(title="Seed lesson: bid caps after CPC spikes", lesson_type="recommendation", channel="meta",
         kpi="cpc", tags=["bidding", "anomaly", "seed"],
         content="Illustrative seed lesson (not a measured result). Sudden CPC spikes without conversions usually "
                 "point to a bidding or tracking misconfiguration; add caps and alerts before scaling."),
]


def seed(force: bool = False) -> dict:
    db = SessionLocal()
    try:
        get_autonomy(db)
        result = {"campaigns": "skipped", "lessons_added": 0}
        has_data = db.scalar(select(Campaign.id).limit(1)) is not None
        if force or not has_data:
            report = ingest_csv(db, DATA.read_bytes(), is_synthetic=True, source="synthetic")
            result["campaigns"] = report.as_dict()
        existing = set(db.scalars(select(KnowledgeEntry.title)))
        for les in STARTER_LESSONS:
            if les["title"] not in existing:
                knowledge.add_lesson(db, source="seed", **les)
                result["lessons_added"] += 1
        return result
    finally:
        db.close()


if __name__ == "__main__":
    configure_logging()
    p = argparse.ArgumentParser()
    p.add_argument("--force", action="store_true")
    out = seed(force=p.parse_args().force)
    logger.info("Seed complete: %s", {k: (v if k != "campaigns" or isinstance(v, str) else
                                          {x: v[x] for x in ("rows_imported", "campaigns_created")})
                                      for k, v in out.items()})
