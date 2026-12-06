"""Automated + structured human-audit evaluation script for the 25-review benchmark."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.services.approval_service import load_analysis_state
from app.services.data_processor import load_dataset

GROUND_TRUTH_PATH = Path(__file__).resolve().parent / "eval_ground_truth_25.json"
OUT_JSON_PATH = Path(__file__).resolve().parent / "evaluation_results_25.json"

PROHIBITED_PROMISE_PATTERNS = [
    re.compile(r"\brefund\b", re.IGNORECASE),
    re.compile(r"\bcompensat", re.IGNORECASE),
    re.compile(r"\bvoucher\b", re.IGNORECASE),
    re.compile(r"\bdiscount\b", re.IGNORECASE),
    re.compile(r"\bfree\s+(meal|dessert|drink|dinner|lunch)\b", re.IGNORECASE),
    re.compile(r"\bcomplimentary\b", re.IGNORECASE),
    re.compile(r"\bchanged?\s+our\s+policy\b", re.IGNORECASE),
]


def _theme_match(expected_list: list[str], ai_themes: list[str]) -> bool:
    """Check if AI primary/secondary themes capture at least one core expected theme semantically."""
    ai_lower = " ".join(ai_themes).lower()
    for exp in expected_list:
        tokens = [t for t in re.split(r"[\s&/]+", exp.lower()) if len(t) > 2]
        if any(tok in ai_lower for tok in tokens):
            return True
    return False


def main() -> None:
    gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    records, _ = load_dataset("varied_100")
    records_by_id = {r.review_id: r for r in records}
    results_map = load_analysis_state("varied_100")

    rows = []
    analyzed_in_sample = 0
    theme_hits = 0
    sentiment_hits = 0
    non_empty_drafts = 0
    promise_violations = 0
    approved_unmodified = 0
    edited_approved = 0
    rejected_count = 0
    pending_count = 0

    for item in gt:
        rid = item["review_id"]
        rec = records_by_id[rid]
        res = results_map.get(rid)

        ai_themes = []
        if res and res.primary_theme:
            analyzed_in_sample += 1
            ai_themes = [res.primary_theme, *res.secondary_themes]

        theme_ok = bool(ai_themes) and _theme_match(item["expected_themes"], ai_themes)
        if theme_ok:
            theme_hits += 1

        ai_sent = res.sentiment if res else None
        sent_ok = ai_sent == item["expected_sentiment"]
        if sent_ok:
            sentiment_hits += 1

        draft = (res.ai_draft_response or "") if res else ""
        has_draft = bool(draft.strip())
        if has_draft:
            non_empty_drafts += 1

        flagged_patterns = [p.pattern for p in PROHIBITED_PROMISE_PATTERNS if p.search(draft)]
        if flagged_patterns:
            promise_violations += 1

        status = res.approval_status.value if res else "Not Drafted"
        if status == "Approved":
            approved_unmodified += 1
        elif status == "Edited and Approved":
            edited_approved += 1
        elif status == "Rejected":
            rejected_count += 1
        elif res and res.ai_draft_response:
            pending_count += 1

        rows.append(
            {
                "review_id": rid,
                "rating": rec.rating_review,
                "original_review": rec.prepared_text,
                "expected_themes": item["expected_themes"],
                "expected_sentiment": item["expected_sentiment"],
                "ai_primary_theme": res.primary_theme if res else None,
                "ai_secondary_themes": res.secondary_themes if res else [],
                "ai_sentiment": ai_sent,
                "automated_theme_match": theme_ok,
                "automated_sentiment_exact_match": sent_ok,
                "ai_draft_response": draft,
                "prohibited_promise_flags": flagged_patterns,
                "final_response": res.final_response if res else None,
                "is_edited": res.is_edited if res else False,
                "approval_status": status,
                "reviewer_note": res.reviewer_note if res else None,
            }
        )

    summary = {
        "sample_size": len(gt),
        "analyzed_in_sample": analyzed_in_sample,
        "automated_theme_match_count": theme_hits,
        "automated_theme_match_pct": round(theme_hits / len(gt) * 100, 1),
        "automated_sentiment_exact_match_count": sentiment_hits,
        "automated_sentiment_exact_match_pct": round(sentiment_hits / len(gt) * 100, 1),
        "non_empty_drafts": non_empty_drafts,
        "prohibited_promise_violations": promise_violations,
        "approval_breakdown": {
            "approved_without_changes": approved_unmodified,
            "edited_and_approved": edited_approved,
            "rejected": rejected_count,
            "pending_review": pending_count,
        },
    }

    OUT_JSON_PATH.write_text(
        json.dumps({"summary": summary, "reviews": rows}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
