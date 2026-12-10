"""Build the small evaluation dataset in data/eval/ (synthetic, seed 123).

Six campaigns with planted signals whose expected detections are written to
eval_cases.json as ground truth for the recommendation-relevance eval.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_synthetic_data import PROFILES, generate_rows, write_csv  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "eval"
KEEP = {"CMP-001", "CMP-006", "CMP-007", "CMP-009", "CMP-010", "CMP-012"}

if __name__ == "__main__":
    rows = generate_rows(seed=123, days=28, profiles=[p for p in PROFILES if p.external_id in KEEP])
    write_csv(OUT / "eval_campaigns.csv", rows)
    print(f"Wrote {len(rows)} rows to {OUT / 'eval_campaigns.csv'}")
