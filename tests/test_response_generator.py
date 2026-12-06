"""Tests for response drafting and AI-generated draft labeling."""

from __future__ import annotations

from app.models.schemas import (
    ApprovalStatus,
    GroqDraftBatchResponse,
    GroqDraftItem,
    ReviewAnalysisResult,
)
from app.services.response_generator import (
    AI_DRAFT_LABEL,
    apply_draft_results,
    draft_response_batch,
)


class FakeDraftGroq:
    def __init__(self) -> None:
        self.calls = 0

    def generate_structured(self, **_kwargs):
        self.calls += 1
        if self.calls == 1:
            # Returns rev_1, empty rev_2, omits rev_3
            return GroqDraftBatchResponse(
                results=[
                    GroqDraftItem(review_id="rev_1", draft_response="Thank you for dining with us and enjoying the Dal Bukhara!"),
                    GroqDraftItem(review_id="rev_2", draft_response="   "),
                ]
            )
        if "rev_2" in _kwargs["prompt"]:
            return GroqDraftBatchResponse(
                results=[
                    GroqDraftItem(review_id="rev_2", draft_response="Thank you for praising our tandoori dishes, and we apologize for the wait."),
                ]
            )
        return GroqDraftBatchResponse(
            results=[
                GroqDraftItem(review_id="rev_3", draft_response="We sincerely apologize that our service felt rushed during your visit."),
            ]
        )


def test_response_draft_retries_empty_and_omitted_without_auto_approval(sample_records) -> None:
    groq = FakeDraftGroq()
    pairs = [(r, ReviewAnalysisResult(review_id=r.review_id, primary_theme="Food Quality & Taste")) for r in sample_records]
    accepted, errors = draft_response_batch(groq, pairs)

    assert set(accepted.keys()) == {"rev_1", "rev_2", "rev_3"}
    assert errors == {}

    results_map: dict[str, ReviewAnalysisResult] = {}
    apply_draft_results(results_map, accepted, errors, model_used="llama-3.3-70b-versatile")

    for rid in ("rev_1", "rev_2", "rev_3"):
        res = results_map[rid]
        assert res.ai_draft_label == AI_DRAFT_LABEL
        assert res.approval_status == ApprovalStatus.PENDING
        assert res.final_response is None
        assert res.is_edited is False
