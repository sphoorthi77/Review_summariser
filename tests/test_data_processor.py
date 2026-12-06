"""Tests for CSV ingestion, validation, duplicate detection, and batch preparation."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import DATASETS
from app.services.data_processor import (
    DataValidationError,
    build_ai_payload,
    load_dataset,
    prepare_batches,
)


def test_load_primary_100_dataset() -> None:
    records, stats = load_dataset("varied_100")
    assert len(records) == 100
    assert stats.total_rows == 100
    assert stats.valid_reviews == 100
    assert stats.duplicate_review_id_count == 0
    assert stats.duplicate_text_count == 0
    assert stats.is_primary is True
    assert stats.rating_distribution == {"1": 2, "2": 3, "3": 8, "4": 20, "5": 67}
    assert stats.positive_rating_count == 87
    assert stats.neutral_rating_count == 8
    assert stats.negative_rating_count == 5
    assert stats.average_rating == 4.47


def test_load_extended_3961_dataset() -> None:
    records, stats = load_dataset("all_3961")
    assert len(records) == 3961
    assert stats.total_rows == 3961
    assert stats.valid_reviews == 3961
    assert stats.duplicate_review_id_count == 0
    # Known duplicate text pair across two distinct review_ids
    assert stats.duplicate_text_count == 1
    assert len(stats.duplicate_text_groups) == 1
    assert stats.is_primary is False


def test_missing_csv_raises_validation_error(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError, match="not found"):
        load_dataset("custom", file_path=tmp_path / "does_not_exist.csv")


def test_empty_csv_raises_validation_error(tmp_path: Path) -> None:
    csv_file = tmp_path / "empty.csv"
    csv_file.write_text(
        "restaurant_name,rating_review,review_id,title_review,review_preview,review_full,date,city,url_restaurant\n",
        encoding="utf-8",
    )
    with pytest.raises(DataValidationError, match="no rows"):
        load_dataset("custom", file_path=csv_file)


def test_missing_required_columns_raises_validation_error(tmp_path: Path) -> None:
    csv_file = tmp_path / "bad_cols.csv"
    csv_file.write_text("review_id,rating_review\nr1,5\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="missing required columns"):
        load_dataset("custom", file_path=csv_file)


def test_duplicate_id_and_invalid_rows_handled(tmp_path: Path) -> None:
    csv_file = tmp_path / "mixed.csv"
    csv_file.write_text(
        'restaurant_name,rating_review,review_id,title_review,review_preview,review_full,date,city,url_restaurant,author_id\n'
        'Bukhara,5,id_1,Great,prev,Great food and service.,"January 1, 2020",Delhi,https://x.com,UID_999\n'
        'Bukhara,4,id_1,Dup ID,prev,Duplicate ID row.,"January 2, 2020",Delhi,https://x.com,UID_888\n'
        'Bukhara,9,id_bad_rating,Bad,prev,Invalid rating.,"January 3, 2020",Delhi,https://x.com,UID_777\n'
        'Bukhara,2,id_empty,,prev,,"January 4, 2020",Delhi,https://x.com,UID_666\n',
        encoding="utf-8",
    )
    records, stats = load_dataset("custom", file_path=csv_file)
    assert len(records) == 1
    assert records[0].review_id == "id_1"
    assert stats.duplicate_review_id_count == 1
    assert len(stats.validation_warnings) >= 2

    # Ensure PII / URL metadata is stripped before sending to Groq
    ai_payload = build_ai_payload(records[0])
    assert "author_id" not in ai_payload
    assert "url_restaurant" not in ai_payload
    assert ai_payload["review_id"] == "id_1"


def test_prepare_batches(sample_records) -> None:
    batches = prepare_batches(sample_records, batch_size=2)
    assert len(batches) == 2
    assert len(batches[0]) == 2
    assert len(batches[1]) == 1
    with pytest.raises(ValueError):
        prepare_batches(sample_records, batch_size=0)
