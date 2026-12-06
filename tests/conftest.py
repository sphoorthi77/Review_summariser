"""Shared Pytest fixtures and fake Groq helpers."""

from __future__ import annotations

import pytest

from app.models.schemas import ReviewRecord


@pytest.fixture
def sample_records() -> list[ReviewRecord]:
    return [
        ReviewRecord(
            review_id="rev_1",
            restaurant_name="Bukhara",
            rating_review=5,
            title_review="Unforgettable Dal Bukhara",
            review_preview="Best dal in town...",
            review_full="Best dal in town and warm hospitality from the staff.",
            prepared_text="Best dal in town and warm hospitality from the staff.",
            date="January 10, 2020",
            city="New Delhi",
            url_restaurant="https://example.com/1",
        ),
        ReviewRecord(
            review_id="rev_2",
            restaurant_name="Bukhara",
            rating_review=3,
            title_review="Great food but long wait",
            review_preview="Tandoori items were tasty...",
            review_full="Tandoori items were tasty, however we waited 50 minutes despite booking and prices are steep.",
            prepared_text="Tandoori items were tasty, however we waited 50 minutes despite booking and prices are steep.",
            date="February 12, 2020",
            city="New Delhi",
            url_restaurant="https://example.com/2",
        ),
        ReviewRecord(
            review_id="rev_3",
            restaurant_name="Bukhara",
            rating_review=1,
            title_review="Disappointing service",
            review_preview="Server seemed rushed...",
            review_full="Server seemed rushed and unhelpful throughout dinner.",
            prepared_text="Server seemed rushed and unhelpful throughout dinner.",
            date="March 5, 2020",
            city="New Delhi",
            url_restaurant="https://example.com/3",
        ),
    ]
