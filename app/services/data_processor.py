"""CSV ingestion, validation, duplicate detection, statistics, and batch preparation."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

import pandas as pd

from app.config import DATASETS, DatasetSpec
from app.models.schemas import DatasetStats, ReviewRecord

REQUIRED_COLUMNS = (
    "review_id",
    "rating_review",
    "title_review",
    "review_full",
    "date",
    "restaurant_name",
    "city",
    "url_restaurant",
)

WHITESPACE_RE = re.compile(r"\s+")


class DataValidationError(Exception):
    """Raised when an input CSV file is missing, unreadable, empty, or invalid."""


def normalize_whitespace(text: str) -> str:
    """Collapse repeated whitespace while preserving punctuation and meaning."""
    return WHITESPACE_RE.sub(" ", (text or "").strip())


def load_dataset(
    dataset_id: str,
    file_path: Path | None = None,
) -> tuple[list[ReviewRecord], DatasetStats]:
    """Load and validate a CSV dataset using Pandas without modifying the source file."""
    if dataset_id not in DATASETS and file_path is None:
        raise DataValidationError(f"Unknown dataset selection: '{dataset_id}'.")

    spec: DatasetSpec | None = DATASETS.get(dataset_id)
    csv_path = file_path or spec.file_path
    display_name = spec.display_name if spec else dataset_id
    is_primary = spec.is_primary if spec else False

    if not csv_path.exists():
        raise DataValidationError(
            f"Dataset file '{csv_path.name}' was not found in the project directory."
        )

    try:
        df = pd.read_csv(
            csv_path,
            encoding="utf-8-sig",
            dtype=str,
            keep_default_na=False,
            index_col=False,
        )
    except Exception as exc:
        raise DataValidationError(
            f"Unable to read CSV file '{csv_path.name}'. Please verify it is a valid UTF-8 CSV."
        ) from exc

    if df.empty:
        raise DataValidationError(f"Dataset file '{csv_path.name}' contains no rows.")

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        raise DataValidationError(
            f"Dataset file '{csv_path.name}' is missing required columns: {', '.join(missing_cols)}."
        )

    columns = [str(c) for c in df.columns]
    missing_value_counts: dict[str, int] = {}
    for col in columns:
        missing_value_counts[col] = int((df[col].str.strip() == "").sum())

    warnings: list[str] = []
    seen_ids: set[str] = set()
    duplicate_id_count = 0
    valid_rows: list[dict] = []

    for idx, row in df.iterrows():
        rid = row["review_id"].strip()
        if not rid:
            warnings.append(f"Row {idx + 1} skipped: missing review_id.")
            continue
        if rid in seen_ids:
            duplicate_id_count += 1
            continue
        seen_ids.add(rid)

        raw_rating = row["rating_review"].strip()
        try:
            rating = int(float(raw_rating))
            if not (1 <= rating <= 5):
                raise ValueError("Out of range")
        except ValueError:
            warnings.append(f"Review '{rid}' skipped: invalid rating '{raw_rating}'.")
            continue

        full_text = row["review_full"].strip()
        title_text = row["title_review"].strip()
        preview_text = row["review_preview"].strip() if "review_preview" in df.columns else ""

        if not full_text and not title_text:
            warnings.append(f"Review '{rid}' skipped: both review_full and title_review are empty.")
            continue

        prepared_source = full_text if full_text else title_text
        row_missing = [c for c in REQUIRED_COLUMNS if not row[c].strip()]

        valid_rows.append(
            {
                "review_id": rid,
                "restaurant_name": normalize_whitespace(row["restaurant_name"]) or "Bukhara",
                "rating_review": rating,
                "title_review": normalize_whitespace(title_text),
                "review_preview": normalize_whitespace(preview_text),
                "review_full": full_text,
                "prepared_text": normalize_whitespace(prepared_source),
                "date": normalize_whitespace(row["date"]),
                "city": normalize_whitespace(row["city"]),
                "url_restaurant": row["url_restaurant"].strip(),
                "missing_fields": row_missing,
            }
        )

    if not valid_rows:
        raise DataValidationError(
            f"Dataset '{csv_path.name}' contains no valid reviews after validation."
        )

    if duplicate_id_count > 0:
        warnings.append(
            f"Found {duplicate_id_count} duplicate review_id row(s); kept first occurrence only."
        )

    # Identify duplicate review_full texts across distinct review_ids
    text_groups: dict[str, list[str]] = defaultdict(list)
    for item in valid_rows:
        norm_key = item["prepared_text"].lower()
        text_groups[norm_key].append(item["review_id"])

    duplicate_groups = [ids for ids in text_groups.values() if len(ids) > 1]
    dup_lookup: dict[str, list[str]] = {}
    for group in duplicate_groups:
        for rid in group:
            dup_lookup[rid] = [other for other in group if other != rid]

    if duplicate_groups:
        warnings.append(
            f"Detected {len(duplicate_groups)} group(s) of identical review text across distinct review IDs; preserved all records with duplicate flags."
        )

    records: list[ReviewRecord] = []
    for item in valid_rows:
        rid = item["review_id"]
        others = dup_lookup.get(rid, [])
        records.append(
            ReviewRecord(
                **item,
                is_duplicate_text=bool(others),
                duplicate_of_ids=others,
            )
        )

    # Pure Python/Pandas aggregations
    valid_df = pd.DataFrame([r.model_dump() for r in records])
    rating_counts = {str(star): int((valid_df["rating_review"] == star).sum()) for star in range(1, 6)}
    pos_count = int((valid_df["rating_review"] >= 4).sum())
    neu_count = int((valid_df["rating_review"] == 3).sum())
    neg_count = int((valid_df["rating_review"] <= 2).sum())
    avg_rating = round(float(valid_df["rating_review"].mean()), 2)

    parsed_dates = pd.to_datetime(valid_df["date"], errors="coerce").dropna()
    date_min = parsed_dates.min().strftime("%Y-%m-%d") if not parsed_dates.empty else None
    date_max = parsed_dates.max().strftime("%Y-%m-%d") if not parsed_dates.empty else None

    stats = DatasetStats(
        dataset_id=dataset_id,
        display_name=display_name,
        file_name=csv_path.name,
        is_primary=is_primary,
        total_rows=int(len(df)),
        valid_reviews=len(records),
        missing_value_counts=missing_value_counts,
        duplicate_review_id_count=duplicate_id_count,
        duplicate_text_count=sum(len(g) - 1 for g in duplicate_groups),
        duplicate_text_groups=duplicate_groups,
        rating_distribution=rating_counts,
        positive_rating_count=pos_count,
        neutral_rating_count=neu_count,
        negative_rating_count=neg_count,
        average_rating=avg_rating,
        date_min=date_min,
        date_max=date_max,
        columns=columns,
        validation_warnings=warnings,
    )
    return records, stats


def prepare_batches(
    records: Iterable[ReviewRecord],
    batch_size: int = 10,
) -> list[list[ReviewRecord]]:
    """Split review records into fixed-size batches for Groq API calls."""
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")
    items = list(records)
    return [items[i : i + batch_size] for i in range(0, len(items), batch_size)]


def build_ai_payload(record: ReviewRecord) -> dict[str, str | int]:
    """Build sanitized review dict for Groq, excluding author IDs and URLs."""
    return {
        "review_id": record.review_id,
        "rating": record.rating_review,
        "title": record.title_review,
        "review_text": record.prepared_text,
        "date": record.date,
    }
