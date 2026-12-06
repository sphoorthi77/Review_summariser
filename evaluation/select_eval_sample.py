"""Selects a stratified 25-review sample from Bukhara_100_varied_reviews.csv for evaluation."""

from __future__ import annotations

import csv
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CSV_PATH = BASE_DIR / "Bukhara_100_varied_reviews.csv"
OUT_PATH = Path(__file__).resolve().parent / "eval_sample_25_raw.json"


def main() -> None:
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    by_rating = {str(i): [r for r in rows if r["rating_review"] == str(i)] for i in range(1, 6)}
    selected = (
        by_rating["1"]
        + by_rating["2"]
        + by_rating["3"][:5]
        + by_rating["4"][:6]
        + by_rating["5"][:9]
    )

    payload = [
        {
            "review_id": r["review_id"],
            "rating_review": int(r["rating_review"]),
            "date": r["date"],
            "title_review": r["title_review"],
            "review_full": r["review_full"],
        }
        for r in selected
    ]
    OUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(payload)} reviews to {OUT_PATH}")


if __name__ == "__main__":
    main()
