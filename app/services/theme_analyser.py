"""Groq-powered theme identification, consolidation, and Python theme aggregation."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable

from app.models.schemas import (
    GroqReviewThemeItem,
    GroqThemeBatchResponse,
    GroqThemeConsolidationResponse,
    ProcessingStatus,
    ReviewAnalysisResult,
    ReviewRecord,
    ThemeSummaryItem,
)
from app.services.data_processor import build_ai_payload
from app.services.groq_service import GroqOutputError, GroqService

THEME_SYSTEM_INSTRUCTION = """You are a senior customer-experience analyst evaluating public restaurant reviews for Bukhara (New Delhi).

For EACH review in the input list, analyze the actual review text carefully and return a structured JSON object with:
- review_id: EXACTLY matching the input review_id (never invent or alter an ID).
- primary_theme: The single most dominant theme in the review (concise Title Case, 2-5 words).
- secondary_themes: A list of 0 to 3 genuinely distinct additional themes explicitly mentioned in the review (empty list if only one theme). Do not repeat primary_theme.
- sentiment: One of "Positive", "Negative", "Mixed", or "Neutral" based on the actual review text (do NOT rely solely on the star rating — e.g., a 4-star review praising food while complaining about an hour-long wait is "Mixed").
- key_point: One concise sentence summarizing the specific praise or issue expressed by the customer.
- explanation: Brief 1-2 sentence justification grounded strictly in the review text.

Common restaurant themes include (use these concise names when applicable, or create an accurate distinct theme name when the review focuses on something else):
- Food Quality & Taste
- Service & Hospitality
- Pricing & Value for Money
- Ambience & Atmosphere
- Waiting Time & Reservations
- Menu Variety & Options
- Portion Size
- Cleanliness & Hygiene
- Authenticity & Heritage
- Overall Dining Experience

Rules:
1. Return an entry for EVERY review_id provided in the batch.
2. Never invent facts, dishes, or complaints not stated in the review text.
3. Keep theme names consistent across reviews in the batch."""

CONSOLIDATION_SYSTEM_INSTRUCTION = """You are standardizing customer-review theme labels for an analytics report.
Given a list of raw theme names with their occurrence counts, map synonymous or near-identical labels to a single clean canonical theme name (Title Case, 2-5 words), while keeping genuinely distinct themes separate.

Rules:
1. Return a mapping for EVERY raw_theme provided in the input.
2. Merge obvious synonyms/variants (e.g., "Food Quality" and "Food Quality and Taste" -> "Food Quality & Taste"; "Price & Value" and "Cost & Value for Money" -> "Pricing & Value for Money"; "Wait Time" and "Waiting Time & Reservations" -> "Waiting Time & Reservations").
3. Do NOT merge genuinely distinct concepts (e.g., keep "Portion Size" separate from "Menu Variety & Options", and keep "Cleanliness & Hygiene" separate from "Ambience & Atmosphere").
4. Never invent raw_theme strings that were not in the input."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_theme_label(label: str) -> str:
    cleaned = re.sub(r"\s+", " ", (label or "").strip())
    cleaned = cleaned.replace(" and ", " & ")
    return cleaned or "General Feedback"


def _build_theme_batch_prompt(batch: list[ReviewRecord]) -> str:
    payload = [build_ai_payload(r) for r in batch]
    return (
        "Analyze the following restaurant reviews and return theme classifications for every review_id.\n\n"
        f"REVIEWS JSON:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def analyze_review_batch(
    groq: GroqService,
    batch: list[ReviewRecord],
) -> tuple[dict[str, GroqReviewThemeItem], dict[str, str]]:
    """Analyze a batch of reviews via Groq, validating IDs and retrying omitted items."""
    expected_ids = [r.review_id for r in batch]
    record_by_id = {r.review_id: r for r in batch}
    accepted: dict[str, GroqReviewThemeItem] = {}
    errors: dict[str, str] = {}

    prompt = _build_theme_batch_prompt(batch)
    try:
        batch_response = groq.generate_structured(
            system_instruction=THEME_SYSTEM_INSTRUCTION,
            prompt=prompt,
            response_schema=GroqThemeBatchResponse,
            temperature=0.15,
        )
    except GroqOutputError as exc:
        if len(batch) > 1:
            mid = len(batch) // 2
            acc_l, err_l = analyze_review_batch(groq, batch[:mid])
            acc_r, err_r = analyze_review_batch(groq, batch[mid:])
            return {**acc_l, **acc_r}, {**err_l, **err_r}
        return {}, {batch[0].review_id: str(exc)}

    for item in batch_response.results:
        rid = item.review_id.strip()
        if rid in record_by_id and rid not in accepted:
            item.primary_theme = _normalize_theme_label(item.primary_theme)
            item.secondary_themes = [
                _normalize_theme_label(t)
                for t in item.secondary_themes
                if _normalize_theme_label(t).lower() != item.primary_theme.lower()
            ]
            # Deduplicate secondary themes preserving order
            seen_sec: set[str] = set()
            dedup_sec: list[str] = []
            for sec in item.secondary_themes:
                key = sec.lower()
                if key not in seen_sec:
                    seen_sec.add(key)
                    dedup_sec.append(sec)
            item.secondary_themes = dedup_sec[:3]
            accepted[rid] = item

    # Retry any reviews silently omitted by Groq individually
    missing_ids = [rid for rid in expected_ids if rid not in accepted]
    for rid in missing_ids:
        single_record = record_by_id[rid]
        try:
            single_resp = groq.generate_structured(
                system_instruction=THEME_SYSTEM_INSTRUCTION,
                prompt=_build_theme_batch_prompt([single_record]),
                response_schema=GroqThemeBatchResponse,
                temperature=0.1,
            )
            matched = next(
                (it for it in single_resp.results if it.review_id.strip() == rid),
                None,
            )
            if matched is None:
                errors[rid] = "Model omitted this review_id during retry."
            else:
                matched.primary_theme = _normalize_theme_label(matched.primary_theme)
                matched.secondary_themes = [
                    _normalize_theme_label(t)
                    for t in matched.secondary_themes
                    if _normalize_theme_label(t).lower() != matched.primary_theme.lower()
                ][:3]
                accepted[rid] = matched
        except Exception as exc:
            errors[rid] = str(exc)

    return accepted, errors


def apply_theme_results(
    results_map: dict[str, ReviewAnalysisResult],
    accepted: dict[str, GroqReviewThemeItem],
    errors: dict[str, str],
    model_used: str,
) -> None:
    """Merge validated theme outputs into persisted per-review state."""
    now = _utc_now_iso()
    for rid, item in accepted.items():
        existing = results_map.get(rid) or ReviewAnalysisResult(review_id=rid)
        existing.raw_primary_theme = item.primary_theme
        existing.primary_theme = item.primary_theme
        existing.secondary_themes = item.secondary_themes
        existing.sentiment = item.sentiment
        existing.key_point = item.key_point.strip()
        existing.explanation = item.explanation.strip()
        existing.model_used = model_used
        existing.analyzed_at = now
        existing.error_message = None
        if existing.ai_draft_response:
            existing.processing_status = ProcessingStatus.COMPLETED
        else:
            existing.processing_status = ProcessingStatus.THEMES_ANALYZED
        results_map[rid] = existing

    for rid, err in errors.items():
        existing = results_map.get(rid) or ReviewAnalysisResult(review_id=rid)
        existing.processing_status = ProcessingStatus.FAILED
        existing.error_message = err
        results_map[rid] = existing


def consolidate_themes(
    groq: GroqService | None,
    results_map: dict[str, ReviewAnalysisResult],
) -> dict[str, str]:
    """Consolidate near-duplicate theme names across all analyzed reviews."""
    theme_counts: dict[str, int] = defaultdict(int)
    for res in results_map.values():
        if res.primary_theme:
            theme_counts[_normalize_theme_label(res.primary_theme)] += 1
        for sec in res.secondary_themes:
            theme_counts[_normalize_theme_label(sec)] += 1

    if not theme_counts:
        return {}

    # Case-insensitive merge map baseline
    ci_canonical: dict[str, str] = {}
    for label, count in sorted(theme_counts.items(), key=lambda kv: (-kv[1], kv[0])):
        key = label.lower()
        if key not in ci_canonical:
            ci_canonical[key] = label

    mapping: dict[str, str] = {label: ci_canonical[label.lower()] for label in theme_counts}

    unique_canonicals = sorted(set(mapping.values()))
    if groq is not None and groq.is_configured() and len(unique_canonicals) > 1:
        try:
            items_payload = [
                {"raw_theme": label, "count": theme_counts[label]}
                for label in unique_canonicals
            ]
            prompt = (
                "Consolidate any synonymous theme labels below into clean canonical names:\n\n"
                f"{json.dumps(items_payload, ensure_ascii=False, indent=2)}"
            )
            resp = groq.generate_structured(
                system_instruction=CONSOLIDATION_SYSTEM_INSTRUCTION,
                prompt=prompt,
                response_schema=GroqThemeConsolidationResponse,
                temperature=0.0,
            )
            llm_map = {
                _normalize_theme_label(m.raw_theme): _normalize_theme_label(m.canonical_theme)
                for m in resp.mappings
                if m.raw_theme.strip() and m.canonical_theme.strip()
            }
            for raw_label, current_canon in list(mapping.items()):
                if current_canon in llm_map:
                    mapping[raw_label] = llm_map[current_canon]
        except Exception:
            # Deterministic baseline mapping remains intact if consolidation call fails
            pass

    # Apply mapping back to every review
    for res in results_map.values():
        if res.primary_theme:
            norm_p = _normalize_theme_label(res.primary_theme)
            res.primary_theme = mapping.get(norm_p, norm_p)
        if res.secondary_themes:
            updated_secs: list[str] = []
            seen: set[str] = {res.primary_theme.lower()} if res.primary_theme else set()
            for sec in res.secondary_themes:
                norm_s = _normalize_theme_label(sec)
                mapped_s = mapping.get(norm_s, norm_s)
                if mapped_s.lower() not in seen:
                    seen.add(mapped_s.lower())
                    updated_secs.append(mapped_s)
            res.secondary_themes = updated_secs

    return mapping


def aggregate_themes(
    records: Iterable[ReviewRecord],
    results_map: dict[str, ReviewAnalysisResult],
) -> tuple[list[ThemeSummaryItem], dict[str, int]]:
    """Aggregate theme counts, percentages, and sentiment breakdowns in Python."""
    records_by_id = {r.review_id: r for r in records}
    analyzed_results = [
        res
        for res in results_map.values()
        if res.primary_theme and res.review_id in records_by_id
    ]
    total_analyzed = len(analyzed_results)

    sentiment_totals = {"Positive": 0, "Negative": 0, "Mixed": 0, "Neutral": 0}
    for res in analyzed_results:
        s = res.sentiment or "Neutral"
        sentiment_totals[s] = sentiment_totals.get(s, 0) + 1

    if total_analyzed == 0:
        return [], sentiment_totals

    theme_primary_ids: dict[str, set[str]] = defaultdict(set)
    theme_secondary_ids: dict[str, set[str]] = defaultdict(set)
    theme_all_ids: dict[str, set[str]] = defaultdict(set)

    for res in analyzed_results:
        rid = res.review_id
        p_theme = res.primary_theme
        if p_theme:
            theme_primary_ids[p_theme].add(rid)
            theme_all_ids[p_theme].add(rid)
        for s_theme in res.secondary_themes:
            if s_theme != p_theme:
                theme_secondary_ids[s_theme].add(rid)
                theme_all_ids[s_theme].add(rid)

    summaries: list[ThemeSummaryItem] = []
    for theme_name, rids in theme_all_ids.items():
        review_count = len(rids)
        primary_count = len(theme_primary_ids[theme_name])
        secondary_count = len(theme_secondary_ids[theme_name])
        total_mentions = primary_count + secondary_count
        pct = round((review_count / total_analyzed) * 100.0, 1)

        pos = neg = mix = neu = 0
        ratings: list[int] = []
        excerpts: list[dict[str, str]] = []
        observations: list[str] = []

        # Order so primary matches come first for representative excerpts
        ordered_rids = sorted(
            rids,
            key=lambda x: (
                0 if x in theme_primary_ids[theme_name] else 1,
                x,
            ),
        )
        for rid in ordered_rids:
            res = results_map[rid]
            rec = records_by_id[rid]
            ratings.append(rec.rating_review)
            sent = res.sentiment or "Neutral"
            if sent == "Positive":
                pos += 1
            elif sent == "Negative":
                neg += 1
            elif sent == "Mixed":
                mix += 1
            else:
                neu += 1

            if len(excerpts) < 3:
                snippet = rec.prepared_text[:200] + ("..." if len(rec.prepared_text) > 200 else "")
                excerpts.append(
                    {
                        "review_id": rid,
                        "rating": str(rec.rating_review),
                        "sentiment": sent,
                        "excerpt": snippet,
                    }
                )
            if res.key_point and len(observations) < 3 and res.key_point not in observations:
                observations.append(res.key_point)

        avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else 0.0
        summaries.append(
            ThemeSummaryItem(
                theme_name=theme_name,
                review_count=review_count,
                primary_count=primary_count,
                secondary_count=secondary_count,
                percentage_of_analyzed_reviews=pct,
                total_mentions=total_mentions,
                positive_count=pos,
                negative_count=neg,
                mixed_count=mix,
                neutral_count=neu,
                average_rating=avg_rating,
                representative_excerpts=excerpts,
                key_observations=observations,
            )
        )

    summaries.sort(key=lambda s: (-s.review_count, -s.primary_count, s.theme_name))
    return summaries, sentiment_totals
