"""Tests for human approval, editing, rejection, persistence, and CSV exports."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.models.schemas import (
    ApprovalActionRequest,
    ApprovalStatus,
    ReviewAnalysisResult,
    ThemeSummaryItem,
)
from app.services.approval_service import (
    ApprovalError,
    apply_human_decision,
    compute_approval_counts,
    export_csv,
    load_analysis_state,
    save_analysis_state,
)


def test_human_approval_edit_and_reject_workflow(sample_records, tmp_path: Path) -> None:
    results_map = {
        "rev_1": ReviewAnalysisResult(
            review_id="rev_1",
            primary_theme="Food Quality & Taste",
            sentiment="Positive",
            ai_draft_response="Original AI draft 1",
        ),
        "rev_2": ReviewAnalysisResult(
            review_id="rev_2",
            primary_theme="Waiting Time & Reservations",
            sentiment="Mixed",
            ai_draft_response="Original AI draft 2",
        ),
        "rev_3": ReviewAnalysisResult(
            review_id="rev_3",
            primary_theme="Service & Hospitality",
            sentiment="Negative",
            ai_draft_response="Original AI draft 3",
        ),
    }

    # 1. Approve unmodified
    r1 = apply_human_decision(
        results_map,
        "rev_1",
        ApprovalActionRequest(action="approve", edited_response="Original AI draft 1"),
    )
    assert r1.approval_status == ApprovalStatus.APPROVED
    assert r1.is_edited is False
    assert r1.final_response == "Original AI draft 1"

    # 2. Edit and approve -> original AI draft MUST remain untouched
    r2 = apply_human_decision(
        results_map,
        "rev_2",
        ApprovalActionRequest(
            action="approve",
            edited_response="Human-refined response for rev_2.",
            reviewer_note="Softened tone",
        ),
    )
    assert r2.approval_status == ApprovalStatus.EDITED_APPROVED
    assert r2.is_edited is True
    assert r2.ai_draft_response == "Original AI draft 2"
    assert r2.final_response == "Human-refined response for rev_2."

    # 3. Reject
    r3 = apply_human_decision(
        results_map,
        "rev_3",
        ApprovalActionRequest(action="reject", reviewer_note="Too generic"),
    )
    assert r3.approval_status == ApprovalStatus.REJECTED
    assert r3.final_response is None

    # Save & reload state
    save_analysis_state("varied_100", results_map, output_dir=tmp_path)
    reloaded = load_analysis_state("varied_100", output_dir=tmp_path)
    assert reloaded["rev_2"].approval_status == ApprovalStatus.EDITED_APPROVED
    assert reloaded["rev_2"].ai_draft_response == "Original AI draft 2"

    counts = compute_approval_counts(sample_records, reloaded)
    assert counts["approved"] == 1
    assert counts["edited_and_approved"] == 1
    assert counts["total_approved"] == 2
    assert counts["rejected"] == 1
    assert counts["pending_review"] == 0

    # Export separation checks
    themes = [
        ThemeSummaryItem(
            theme_name="Food Quality & Taste",
            review_count=1,
            primary_count=1,
            secondary_count=0,
            percentage_of_analyzed_reviews=33.3,
            total_mentions=1,
            positive_count=1,
            negative_count=0,
            mixed_count=0,
            neutral_count=0,
            average_rating=5.0,
        )
    ]
    _, approved_csv = export_csv("approved", "varied_100", sample_records, reloaded, themes)
    assert "rev_1" in approved_csv
    assert "rev_2" in approved_csv
    assert "rev_3" not in approved_csv

    _, rejected_csv = export_csv("rejected", "varied_100", sample_records, reloaded, themes)
    assert "rev_3" in rejected_csv
    assert "rev_1" not in rejected_csv

    _, themes_csv = export_csv("themes", "varied_100", sample_records, reloaded, themes)
    assert "Food Quality & Taste" in themes_csv


def test_cannot_approve_without_draft() -> None:
    with pytest.raises(ApprovalError):
        apply_human_decision(
            {},
            "missing_id",
            ApprovalActionRequest(action="approve"),
        )
