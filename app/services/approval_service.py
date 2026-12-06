"""Persistent per-dataset state store, human approval workflow, and CSV exports."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_dataset_output_dir
from app.models.schemas import (
    ApprovalActionRequest,
    ApprovalStatus,
    ReviewAnalysisResult,
    ReviewRecord,
    ThemeSummaryItem,
)


class ApprovalError(Exception):
    """Raised when an approval or export action cannot be completed."""


def _state_file(dataset_id: str, output_dir: Path | None = None) -> Path:
    base = output_dir if output_dir is not None else get_dataset_output_dir(dataset_id)
    base.mkdir(parents=True, exist_ok=True)
    return base / "analysis_state.json"


def load_state_metadata(
    dataset_id: str,
    output_dir: Path | None = None,
) -> dict:
    """Load top-level metadata (such as active_selection) from analysis_state.json."""
    path = _state_file(dataset_id, output_dir=output_dir)
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw.get("metadata", {})


def load_analysis_state(
    dataset_id: str,
    output_dir: Path | None = None,
) -> dict[str, ReviewAnalysisResult]:
    """Load persisted per-review analysis & approval state for one dataset."""
    path = _state_file(dataset_id, output_dir=output_dir)
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("reviews", {})
    return {
        rid: ReviewAnalysisResult.model_validate(payload)
        for rid, payload in items.items()
    }


def save_analysis_state(
    dataset_id: str,
    results_map: dict[str, ReviewAnalysisResult],
    output_dir: Path | None = None,
    metadata: dict | None = None,
) -> Path:
    """Atomically persist per-review state and optional metadata for the given dataset."""
    path = _state_file(dataset_id, output_dir=output_dir)
    existing_meta = metadata if metadata is not None else load_state_metadata(dataset_id, output_dir=output_dir)
    payload = {
        "dataset_id": dataset_id,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "metadata": existing_meta,
        "reviews": {
            rid: res.model_dump(mode="json")
            for rid, res in results_map.items()
        },
    }
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(path)
    return path


def apply_human_decision(
    results_map: dict[str, ReviewAnalysisResult],
    review_id: str,
    req: ApprovalActionRequest,
) -> ReviewAnalysisResult:
    """Apply human Approve / Edit+Approve / Reject decision without altering original AI draft."""
    entry = results_map.get(review_id)
    if entry is None or not entry.ai_draft_response:
        raise ApprovalError(
            f"No AI draft response exists yet for review '{review_id}'. Generate a draft before reviewing."
        )

    now = datetime.now(timezone.utc).isoformat()
    entry.reviewer_note = req.reviewer_note.strip() if req.reviewer_note else None
    entry.reviewed_at = now

    if req.action == "reject":
        entry.approval_status = ApprovalStatus.REJECTED
        entry.final_response = None
        entry.is_edited = False
        results_map[review_id] = entry
        return entry

    # Approve or Edit & Approve
    ai_original = entry.ai_draft_response.strip()
    edited_clean = req.edited_response.strip() if req.edited_response is not None else ""

    if edited_clean and edited_clean != ai_original:
        entry.final_response = edited_clean
        entry.is_edited = True
        entry.approval_status = ApprovalStatus.EDITED_APPROVED
    else:
        entry.final_response = entry.ai_draft_response
        entry.is_edited = False
        entry.approval_status = ApprovalStatus.APPROVED

    results_map[review_id] = entry
    return entry


def compute_approval_counts(
    records: list[ReviewRecord],
    results_map: dict[str, ReviewAnalysisResult],
) -> dict[str, int]:
    """Compute human-approval workflow status counts across drafted reviews."""
    counts = {
        "total_drafted": 0,
        "pending_review": 0,
        "approved": 0,
        "edited_and_approved": 0,
        "total_approved": 0,
        "rejected": 0,
    }
    valid_ids = {r.review_id for r in records}
    for rid in valid_ids:
        res = results_map.get(rid)
        if not res or not res.ai_draft_response:
            continue
        counts["total_drafted"] += 1
        if res.approval_status == ApprovalStatus.PENDING:
            counts["pending_review"] += 1
        elif res.approval_status == ApprovalStatus.APPROVED:
            counts["approved"] += 1
            counts["total_approved"] += 1
        elif res.approval_status == ApprovalStatus.EDITED_APPROVED:
            counts["edited_and_approved"] += 1
            counts["total_approved"] += 1
        elif res.approval_status == ApprovalStatus.REJECTED:
            counts["rejected"] += 1
    return counts


def _to_csv_string(headers: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue()


def export_csv(
    export_type: str,
    dataset_id: str,
    records: list[ReviewRecord],
    results_map: dict[str, ReviewAnalysisResult],
    theme_summaries: list[ThemeSummaryItem],
) -> tuple[str, str]:
    """Generate (filename, csv_content) for the requested export type."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d")

    if export_type == "themes":
        total_analyzed = sum(
            1
            for r in records
            if (res := results_map.get(r.review_id)) and res.primary_theme
        )
        headers = [
            "theme_name",
            "review_count",
            "analyzed_reviews_denominator",
            "percentage_of_analyzed_reviews",
            "primary_count",
            "secondary_count",
            "total_mentions",
            "positive_count",
            "negative_count",
            "mixed_count",
            "neutral_count",
            "average_rating",
            "key_observations",
        ]
        rows = [
            [
                t.theme_name,
                t.review_count,
                total_analyzed,
                t.percentage_of_analyzed_reviews,
                t.primary_count,
                t.secondary_count,
                t.total_mentions,
                t.positive_count,
                t.negative_count,
                t.mixed_count,
                t.neutral_count,
                t.average_rating,
                " | ".join(t.key_observations),
            ]
            for t in theme_summaries
        ]
        return f"bukhara_{dataset_id}_theme_report_{timestamp}.csv", _to_csv_string(headers, rows)

    if export_type == "classifications":
        headers = [
            "review_id",
            "rating_review",
            "date",
            "title_review",
            "review_full",
            "raw_primary_theme",
            "primary_theme",
            "secondary_themes",
            "sentiment",
            "key_point",
            "explanation",
            "processing_status",
            "is_duplicate_text",
        ]
        rows = []
        for rec in records:
            res = results_map.get(rec.review_id)
            rows.append(
                [
                    rec.review_id,
                    rec.rating_review,
                    rec.date,
                    rec.title_review,
                    rec.review_full,
                    res.raw_primary_theme if res else "",
                    res.primary_theme if res else "",
                    "; ".join(res.secondary_themes) if res else "",
                    res.sentiment if res else "",
                    res.key_point if res else "",
                    res.explanation if res else "",
                    res.processing_status.value if res else "not_processed",
                    rec.is_duplicate_text,
                ]
            )
        return f"bukhara_{dataset_id}_classifications_{timestamp}.csv", _to_csv_string(headers, rows)

    if export_type in ("drafts", "approved", "rejected"):
        headers = [
            "review_id",
            "rating_review",
            "date",
            "title_review",
            "review_full",
            "primary_theme",
            "sentiment",
            "ai_draft_label",
            "ai_draft_response",
            "approval_status",
            "is_edited",
            "final_response",
            "reviewer_note",
            "reviewed_at",
        ]
        rows = []
        for rec in records:
            res = results_map.get(rec.review_id)
            if not res or not res.ai_draft_response:
                continue
            if export_type == "approved" and res.approval_status not in (
                ApprovalStatus.APPROVED,
                ApprovalStatus.EDITED_APPROVED,
            ):
                continue
            if export_type == "rejected" and res.approval_status != ApprovalStatus.REJECTED:
                continue

            rows.append(
                [
                    rec.review_id,
                    rec.rating_review,
                    rec.date,
                    rec.title_review,
                    rec.review_full,
                    res.primary_theme or "",
                    res.sentiment or "",
                    res.ai_draft_label,
                    res.ai_draft_response,
                    res.approval_status.value,
                    res.is_edited,
                    res.final_response or "",
                    res.reviewer_note or "",
                    res.reviewed_at or "",
                ]
            )
        name_map = {
            "drafts": "ai_response_drafts",
            "approved": "approved_responses",
            "rejected": "rejected_responses",
        }
        return f"bukhara_{dataset_id}_{name_map[export_type]}_{timestamp}.csv", _to_csv_string(headers, rows)

    raise ApprovalError(f"Unsupported export type: '{export_type}'.")
