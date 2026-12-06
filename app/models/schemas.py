"""Pydantic data models for API contracts, Groq structured outputs, and persistence."""

from __future__ import annotations

from enum import Enum
from typing import Literal, Optional
from pydantic import BaseModel, Field


class SentimentLabel(str, Enum):
    POSITIVE = "Positive"
    NEGATIVE = "Negative"
    MIXED = "Mixed"
    NEUTRAL = "Neutral"


class ApprovalStatus(str, Enum):
    PENDING = "Pending Review"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    EDITED_APPROVED = "Edited and Approved"


class ProcessingStatus(str, Enum):
    NOT_PROCESSED = "not_processed"
    THEMES_ANALYZED = "themes_analyzed"
    COMPLETED = "completed"
    FAILED = "failed"


class ReviewRecord(BaseModel):
    """Normalized source review loaded from CSV."""

    review_id: str
    restaurant_name: str
    rating_review: int = Field(ge=1, le=5)
    title_review: str
    review_preview: str
    review_full: str
    prepared_text: str
    date: str
    city: str
    url_restaurant: str
    is_duplicate_text: bool = False
    duplicate_of_ids: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)


class DatasetStats(BaseModel):
    """Pure Python/Pandas summary metrics computed directly from CSV."""

    dataset_id: str
    display_name: str
    file_name: str
    is_primary: bool
    total_rows: int
    valid_reviews: int
    missing_value_counts: dict[str, int]
    duplicate_review_id_count: int
    duplicate_text_count: int
    duplicate_text_groups: list[list[str]] = Field(default_factory=list)
    rating_distribution: dict[str, int]
    positive_rating_count: int  # rating >= 4
    neutral_rating_count: int   # rating == 3
    negative_rating_count: int  # rating <= 2
    average_rating: float
    date_min: Optional[str] = None
    date_max: Optional[str] = None
    columns: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)


# --- Groq structured output schemas ---

class GroqReviewThemeItem(BaseModel):
    """Structured theme classification for a single review returned by Groq."""

    review_id: str
    primary_theme: str
    secondary_themes: list[str] = Field(default_factory=list)
    sentiment: Literal["Positive", "Negative", "Mixed", "Neutral"]
    key_point: str
    explanation: str


class GroqThemeBatchResponse(BaseModel):
    """Batch wrapper for Groq theme identification."""

    results: list[GroqReviewThemeItem]


class ThemeMappingItem(BaseModel):
    """Maps a raw theme label to a consolidated canonical theme."""

    raw_theme: str
    canonical_theme: str


class GroqThemeConsolidationResponse(BaseModel):
    """Consolidated theme mapping returned by Groq."""

    mappings: list[ThemeMappingItem]


class GroqDraftItem(BaseModel):
    """Structured draft response for a single review returned by Groq."""

    review_id: str
    draft_response: str


class GroqDraftBatchResponse(BaseModel):
    """Batch wrapper for Groq response drafting."""

    results: list[GroqDraftItem]


# --- Persisted analysis & human approval state ---

class ReviewAnalysisResult(BaseModel):
    """Complete per-review AI analysis + human approval state, linked by review_id."""

    review_id: str
    raw_primary_theme: Optional[str] = None
    primary_theme: Optional[str] = None
    secondary_themes: list[str] = Field(default_factory=list)
    sentiment: Optional[str] = None
    key_point: Optional[str] = None
    explanation: Optional[str] = None

    ai_draft_response: Optional[str] = None
    ai_draft_label: str = "AI-GENERATED DRAFT — PENDING HUMAN APPROVAL"
    final_response: Optional[str] = None
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    is_edited: bool = False
    reviewer_note: Optional[str] = None
    reviewed_at: Optional[str] = None

    processing_status: ProcessingStatus = ProcessingStatus.NOT_PROCESSED
    error_message: Optional[str] = None
    analyzed_at: Optional[str] = None
    drafted_at: Optional[str] = None
    model_used: Optional[str] = None


class ThemeSummaryItem(BaseModel):
    """Aggregated statistics for a consolidated theme computed by Python."""

    theme_name: str
    review_count: int
    primary_count: int
    secondary_count: int
    percentage_of_analyzed_reviews: float
    total_mentions: int
    positive_count: int
    negative_count: int
    mixed_count: int
    neutral_count: int
    average_rating: float
    representative_excerpts: list[dict[str, str]] = Field(default_factory=list)
    key_observations: list[str] = Field(default_factory=list)


class RunAnalysisRequest(BaseModel):
    """Request payload for running AI theme analysis and response drafting."""

    selection_mode: Literal["all", "first_n", "last_n", "range"] = "all"
    limit: Optional[int] = Field(default=None, ge=1, le=5000)
    start_index: Optional[int] = Field(default=None, ge=1, le=5000)
    end_index: Optional[int] = Field(default=None, ge=1, le=5000)
    batch_size: int = Field(default=5, ge=1, le=25)
    stage: Literal["all", "themes_only", "responses_only"] = "all"
    force_reprocess: bool = False


class ApprovalActionRequest(BaseModel):
    """Request payload for human-in-the-loop approval, edit, or rejection."""

    action: Literal["approve", "reject"]
    edited_response: Optional[str] = None
    reviewer_note: Optional[str] = None


class RegenerateResponseRequest(BaseModel):
    """Optional guidance when regenerating a draft response for one review."""

    instruction: Optional[str] = Field(default=None, max_length=300)
