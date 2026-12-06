"""Groq-powered contextual response drafting for customer reviews."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from app.models.schemas import (
    ApprovalStatus,
    GroqDraftBatchResponse,
    GroqDraftItem,
    ProcessingStatus,
    ReviewAnalysisResult,
    ReviewRecord,
)
from app.services.data_processor import build_ai_payload
from app.services.groq_service import GroqOutputError, GroqService

AI_DRAFT_LABEL = "AI-GENERATED DRAFT — PENDING HUMAN APPROVAL"

RESPONSE_SYSTEM_INSTRUCTION = """You are drafting polite, guest-relations responses on behalf of Bukhara (New Delhi) for human manager review and approval.

For EACH review in the input list (which includes the customer's review text and identified themes/sentiment), write a concise, natural, professional draft response (2 to 4 sentences) that reflects what the customer actually wrote.

Tone & Content Rules:
- Positive reviews: Thank the guest warmly and reference specific dishes, service, or moments they praised. Vary phrasing naturally so responses do not sound copy-pasted.
- Negative reviews: Acknowledge the specific concern empathetically and offer a sincere, polite apology where warranted. Never argue, dismiss the feedback, or make excuses.
- Mixed reviews: Thank the guest for what they enjoyed AND politely acknowledge the concern they raised.
- Neutral reviews: Thank the guest for sharing their perspective and acknowledge their specific observations.

Strict Safety & Accuracy Restrictions:
1. NEVER promise refunds, discounts, vouchers, complimentary meals, policy changes, or unconfirmed corrective actions by management (avoid phrases like "we will address this with our team" unless confirmed; instead thank the guest for bringing the feedback to your attention).
2. NEVER invent dishes, staff names, dates, or events not present in the customer's review, and do not praise specific aspects like "the food" if the review only gave a generic remark such as "it's good".
3. NEVER include private or personal information.
4. Keep every draft_response non-empty and return an entry for EVERY review_id provided."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_draft_prompt(
    batch: list[tuple[ReviewRecord, ReviewAnalysisResult | None]],
    extra_instruction: str | None = None,
) -> str:
    items = []
    for record, analysis in batch:
        payload = build_ai_payload(record)
        if analysis and analysis.primary_theme:
            payload["identified_primary_theme"] = analysis.primary_theme
            payload["identified_secondary_themes"] = analysis.secondary_themes
            payload["identified_sentiment"] = analysis.sentiment or "Neutral"
            payload["key_point"] = analysis.key_point or ""
        items.append(payload)

    guidance = ""
    if extra_instruction and extra_instruction.strip():
        guidance = f"\nAdditional guidance from human reviewer: {extra_instruction.strip()}\n"

    return (
        f"Draft polite responses for each review below.{guidance}\n"
        f"REVIEWS JSON:\n{json.dumps(items, ensure_ascii=False, indent=2)}"
    )


def draft_response_batch(
    groq: GroqService,
    batch: list[tuple[ReviewRecord, ReviewAnalysisResult | None]],
    extra_instruction: str | None = None,
) -> tuple[dict[str, GroqDraftItem], dict[str, str]]:
    """Generate structured draft responses for a batch, retrying omitted review_ids."""
    expected_ids = [rec.review_id for rec, _ in batch]
    pair_by_id = {rec.review_id: (rec, res) for rec, res in batch}
    accepted: dict[str, GroqDraftItem] = {}
    errors: dict[str, str] = {}

    prompt = _build_draft_prompt(batch, extra_instruction=extra_instruction)
    try:
        batch_resp = groq.generate_structured(
            system_instruction=RESPONSE_SYSTEM_INSTRUCTION,
            prompt=prompt,
            response_schema=GroqDraftBatchResponse,
            temperature=0.35,
        )
    except GroqOutputError as exc:
        if len(batch) > 1:
            mid = len(batch) // 2
            acc_l, err_l = draft_response_batch(groq, batch[:mid], extra_instruction=extra_instruction)
            acc_r, err_r = draft_response_batch(groq, batch[mid:], extra_instruction=extra_instruction)
            return {**acc_l, **acc_r}, {**err_l, **err_r}
        return {}, {batch[0][0].review_id: str(exc)}

    for item in batch_resp.results:
        rid = item.review_id.strip()
        draft = (item.draft_response or "").strip()
        if rid in pair_by_id and rid not in accepted and draft:
            accepted[rid] = GroqDraftItem(review_id=rid, draft_response=draft)

    missing_ids = [rid for rid in expected_ids if rid not in accepted]
    for rid in missing_ids:
        pair = pair_by_id[rid]
        try:
            single_resp = groq.generate_structured(
                system_instruction=RESPONSE_SYSTEM_INSTRUCTION,
                prompt=_build_draft_prompt([pair], extra_instruction=extra_instruction),
                response_schema=GroqDraftBatchResponse,
                temperature=0.3,
            )
            matched = next(
                (
                    it
                    for it in single_resp.results
                    if it.review_id.strip() == rid and (it.draft_response or "").strip()
                ),
                None,
            )
            if matched is None:
                errors[rid] = "Model returned an empty or omitted draft during retry."
            else:
                accepted[rid] = GroqDraftItem(
                    review_id=rid,
                    draft_response=matched.draft_response.strip(),
                )
        except Exception as exc:
            errors[rid] = str(exc)

    return accepted, errors


def apply_draft_results(
    results_map: dict[str, ReviewAnalysisResult],
    accepted: dict[str, GroqDraftItem],
    errors: dict[str, str],
    model_used: str,
    reset_approval: bool = False,
) -> None:
    """Persist AI draft responses without ever auto-approving them."""
    now = _utc_now_iso()
    for rid, item in accepted.items():
        existing = results_map.get(rid) or ReviewAnalysisResult(review_id=rid)
        existing.ai_draft_response = item.draft_response
        existing.ai_draft_label = AI_DRAFT_LABEL
        existing.drafted_at = now
        existing.model_used = model_used
        existing.error_message = None

        if reset_approval or existing.approval_status == ApprovalStatus.PENDING:
            existing.approval_status = ApprovalStatus.PENDING
            existing.final_response = None
            existing.is_edited = False
            existing.reviewed_at = None

        if existing.primary_theme:
            existing.processing_status = ProcessingStatus.COMPLETED
        else:
            existing.processing_status = ProcessingStatus.COMPLETED
        results_map[rid] = existing

    for rid, err in errors.items():
        existing = results_map.get(rid) or ReviewAnalysisResult(review_id=rid)
        existing.processing_status = ProcessingStatus.FAILED
        existing.error_message = err
        results_map[rid] = existing
