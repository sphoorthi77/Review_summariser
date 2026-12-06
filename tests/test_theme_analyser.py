"""Tests for theme identification, omitted-review retry, consolidation, and Python aggregation."""

from __future__ import annotations

from app.models.schemas import (
    GroqReviewThemeItem,
    GroqThemeBatchResponse,
    GroqThemeConsolidationResponse,
    ReviewAnalysisResult,
    ThemeMappingItem,
)
from app.services.theme_analyser import (
    aggregate_themes,
    analyze_review_batch,
    apply_theme_results,
    consolidate_themes,
)


class FakeThemeGroq:
    def __init__(self) -> None:
        self.calls = 0

    def is_configured(self) -> bool:
        return True

    def generate_structured(self, *, response_schema, prompt, **_kwargs):
        self.calls += 1
        if response_schema is GroqThemeConsolidationResponse:
            return GroqThemeConsolidationResponse(
                mappings=[
                    ThemeMappingItem(raw_theme="Food Quality", canonical_theme="Food Quality & Taste"),
                    ThemeMappingItem(raw_theme="Food Quality & Taste", canonical_theme="Food Quality & Taste"),
                    ThemeMappingItem(raw_theme="Service & Hospitality", canonical_theme="Service & Hospitality"),
                    ThemeMappingItem(raw_theme="Waiting Time", canonical_theme="Waiting Time & Reservations"),
                    ThemeMappingItem(raw_theme="Pricing & Value", canonical_theme="Pricing & Value"),
                ]
            )

        # First batch call intentionally omits rev_3 and injects an invented ID
        if self.calls == 1:
            return GroqThemeBatchResponse(
                results=[
                    GroqReviewThemeItem(
                        review_id="rev_1",
                        primary_theme="Food Quality",
                        secondary_themes=["Service & Hospitality"],
                        sentiment="Positive",
                        key_point="Loved the Dal Bukhara and warm service.",
                        explanation="Customer praised the dal and hospitality.",
                    ),
                    GroqReviewThemeItem(
                        review_id="rev_2",
                        primary_theme="Food Quality & Taste",
                        secondary_themes=["Waiting Time", "Pricing & Value"],
                        sentiment="Mixed",
                        key_point="Enjoyed food but disliked long wait and high price.",
                        explanation="Balanced praise for tandoori food with wait/price complaints.",
                    ),
                    GroqReviewThemeItem(
                        review_id="hallucinated_999",
                        primary_theme="Fake",
                        secondary_themes=[],
                        sentiment="Neutral",
                        key_point="Should be ignored.",
                        explanation="Invented ID.",
                    ),
                ]
            )

        # Individual retry for omitted rev_3
        return GroqThemeBatchResponse(
            results=[
                GroqReviewThemeItem(
                    review_id="rev_3",
                    primary_theme="Service & Hospitality",
                    secondary_themes=[],
                    sentiment="Negative",
                    key_point="Server felt rushed and unhelpful.",
                    explanation="Complaint focused exclusively on poor service.",
                )
            ]
        )


def test_theme_batch_retry_consolidation_and_aggregation(sample_records) -> None:
    groq = FakeThemeGroq()
    accepted, errors = analyze_review_batch(groq, sample_records)

    assert set(accepted.keys()) == {"rev_1", "rev_2", "rev_3"}
    assert "hallucinated_999" not in accepted
    assert errors == {}

    results_map: dict[str, ReviewAnalysisResult] = {}
    apply_theme_results(results_map, accepted, errors, model_used="llama-3.3-70b-versatile")
    consolidate_themes(groq, results_map)

    summaries, sentiment_totals = aggregate_themes(sample_records, results_map)
    assert sentiment_totals == {"Positive": 1, "Negative": 1, "Mixed": 1, "Neutral": 0}

    by_name = {s.theme_name: s for s in summaries}
    # Food Quality & Taste is primary in both rev_1 and rev_2 after consolidation
    assert by_name["Food Quality & Taste"].primary_count == 2
    assert by_name["Food Quality & Taste"].review_count == 2
    assert by_name["Food Quality & Taste"].percentage_of_analyzed_reviews == 66.7

    # Service & Hospitality is secondary in rev_1 and primary in rev_3 -> 2 unique reviews
    assert by_name["Service & Hospitality"].review_count == 2
    assert by_name["Service & Hospitality"].primary_count == 1
    assert by_name["Service & Hospitality"].secondary_count == 1
    assert by_name["Service & Hospitality"].total_mentions == 2
