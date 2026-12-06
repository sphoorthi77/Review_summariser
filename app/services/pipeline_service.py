"""Orchestrates dataset loading, batch Groq processing, resumability, and progress tracking."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

from app.config import DATASETS, DEFAULT_RESPONSE_BATCH_SIZE, DEFAULT_THEME_BATCH_SIZE
from app.models.schemas import (
    DatasetStats,
    ProcessingStatus,
    ReviewAnalysisResult,
    ReviewRecord,
    RunAnalysisRequest,
)
from app.services.approval_service import (
    ApprovalError,
    apply_human_decision,
    compute_approval_counts,
    load_analysis_state,
    load_state_metadata,
    save_analysis_state,
)
from app.services.data_processor import load_dataset, prepare_batches
from app.services.groq_service import GroqConfigError, GroqService, GroqServiceError
from app.services.response_generator import apply_draft_results, draft_response_batch
from app.services.theme_analyser import (
    aggregate_themes,
    analyze_review_batch,
    apply_theme_results,
    consolidate_themes,
)


@dataclass
class JobProgress:
    dataset_id: str
    is_running: bool = False
    phase: str = "idle"  # idle | themes | consolidating | responses | completed | error
    message: str = ""
    total_reviews_target: int = 0
    themes_done: int = 0
    drafts_done: int = 0
    failed_count: int = 0
    batches_completed: int = 0
    batches_total: int = 0
    started_at: float | None = None
    finished_at: float | None = None
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        elapsed = None
        if self.started_at is not None:
            end = self.finished_at if self.finished_at is not None else time.time()
            elapsed = round(end - self.started_at, 2)
        return {
            "dataset_id": self.dataset_id,
            "is_running": self.is_running,
            "phase": self.phase,
            "message": self.message,
            "total_reviews_target": self.total_reviews_target,
            "themes_done": self.themes_done,
            "drafts_done": self.drafts_done,
            "failed_count": self.failed_count,
            "batches_completed": self.batches_completed,
            "batches_total": self.batches_total,
            "elapsed_seconds": elapsed,
            "last_error": self.last_error,
        }


class PipelineManager:
    """Thread-safe coordinator for dataset loading, AI analysis, and human review."""

    def __init__(self, groq_service: GroqService | None = None) -> None:
        self.groq = groq_service or GroqService()
        self._dataset_cache: dict[str, tuple[list[ReviewRecord], DatasetStats]] = {}
        self._locks: dict[str, threading.Lock] = {ds_id: threading.Lock() for ds_id in DATASETS}
        self._progress: dict[str, JobProgress] = {
            ds_id: JobProgress(dataset_id=ds_id) for ds_id in DATASETS
        }

    def get_dataset(self, dataset_id: str) -> tuple[list[ReviewRecord], DatasetStats]:
        if dataset_id not in self._dataset_cache:
            self._dataset_cache[dataset_id] = load_dataset(dataset_id)
        return self._dataset_cache[dataset_id]

    def get_progress(self, dataset_id: str) -> dict[str, Any]:
        return self._progress[dataset_id].to_dict()

    def clear_dataset_state(self, dataset_id: str) -> dict[str, Any]:
        """Clear saved analysis and approval state for one dataset without affecting the other."""
        prog = self._progress[dataset_id]
        if prog.is_running:
            raise ValueError("Cannot reset while analysis is currently running for this dataset.")
        with self._locks[dataset_id]:
            save_analysis_state(dataset_id, {}, metadata={})
            self._progress[dataset_id] = JobProgress(dataset_id=dataset_id)
        return {"cleared": True, "dataset_id": dataset_id}

    def clear_selection_scope(self, dataset_id: str) -> dict[str, Any]:
        """Switch the active view scope back to the full dataset without deleting cached reviews."""
        with self._locks[dataset_id]:
            results_map = load_analysis_state(dataset_id)
            save_analysis_state(dataset_id, results_map, metadata={})
        return {"dataset_id": dataset_id, "scope": "all"}

    def get_scoped_records(self, dataset_id: str) -> tuple[list[ReviewRecord], list[ReviewRecord], dict[str, Any]]:
        """Return (all_records, scoped_records, active_selection_meta) for the dataset."""
        records, _ = self.get_dataset(dataset_id)
        meta = load_state_metadata(dataset_id)
        sel = meta.get("active_selection")
        if sel and sel.get("selection_mode", "all") != "all":
            try:
                req = RunAnalysisRequest(
                    selection_mode=sel.get("selection_mode", "all"),
                    limit=sel.get("limit"),
                    start_index=sel.get("start_index"),
                    end_index=sel.get("end_index"),
                )
                return records, self._select_target_records(records, req), sel
            except ValueError:
                pass
        return records, records, {"selection_mode": "all", "label": f"All {len(records)} reviews"}

    def get_dashboard_payload(self, dataset_id: str) -> dict[str, Any]:
        all_records, scoped_records, active_selection = self.get_scoped_records(dataset_id)
        _, stats = self.get_dataset(dataset_id)
        results_map = load_analysis_state(dataset_id)
        themes, sentiment_totals = aggregate_themes(scoped_records, results_map)
        approval_counts = compute_approval_counts(scoped_records, results_map)

        analyzed_records = [
            r
            for r in scoped_records
            if (res := results_map.get(r.review_id)) and res.primary_theme
        ]
        analyzed_count = len(analyzed_records)
        total_cached_analyzed = sum(
            1
            for r in all_records
            if (res := results_map.get(r.review_id)) and res.primary_theme
        )
        analyzed_avg_rating = (
            round(sum(r.rating_review for r in analyzed_records) / analyzed_count, 2)
            if analyzed_count > 0
            else stats.average_rating
        )
        analyzed_neutral_rating_count = sum(
            1 for r in analyzed_records if r.rating_review == 3
        )
        scoped_pos_rating_count = sum(1 for r in scoped_records if r.rating_review >= 4)
        scoped_neg_rating_count = sum(1 for r in scoped_records if r.rating_review <= 2)
        drafted_count = approval_counts["total_drafted"]
        failed_count = sum(
            1
            for r in scoped_records
            if (res := results_map.get(r.review_id))
            and res.processing_status == ProcessingStatus.FAILED
        )

        # Combine scoped records with their analysis & approval state
        merged_reviews = []
        for rec in scoped_records:
            res = results_map.get(rec.review_id)
            merged_reviews.append(
                {
                    "review_id": rec.review_id,
                    "rating_review": rec.rating_review,
                    "title_review": rec.title_review,
                    "review_full": rec.review_full,
                    "prepared_text": rec.prepared_text,
                    "date": rec.date,
                    "is_duplicate_text": rec.is_duplicate_text,
                    "duplicate_of_ids": rec.duplicate_of_ids,
                    "primary_theme": res.primary_theme if res else None,
                    "raw_primary_theme": res.raw_primary_theme if res else None,
                    "secondary_themes": res.secondary_themes if res else [],
                    "sentiment": res.sentiment if res else None,
                    "key_point": res.key_point if res else None,
                    "explanation": res.explanation if res else None,
                    "ai_draft_response": res.ai_draft_response if res else None,
                    "ai_draft_label": (
                        res.ai_draft_label
                        if res
                        else "AI-GENERATED DRAFT — PENDING HUMAN APPROVAL"
                    ),
                    "final_response": res.final_response if res else None,
                    "approval_status": (
                        res.approval_status.value if res else "Pending Review"
                    ),
                    "is_edited": res.is_edited if res else False,
                    "reviewer_note": res.reviewer_note if res else None,
                    "reviewed_at": res.reviewed_at if res else None,
                    "processing_status": (
                        res.processing_status.value if res else "not_processed"
                    ),
                    "error_message": res.error_message if res else None,
                }
            )

        return {
            "dataset": stats.model_dump(),
            "analysis_summary": {
                "analyzed_reviews": analyzed_count,
                "total_cached_analyzed": total_cached_analyzed,
                "scoped_reviews_count": len(scoped_records),
                "active_selection": active_selection,
                "scoped_positive_rating_count": scoped_pos_rating_count,
                "scoped_negative_rating_count": scoped_neg_rating_count,
                "analyzed_average_rating": analyzed_avg_rating,
                "analyzed_neutral_rating_count": analyzed_neutral_rating_count,
                "drafted_responses": drafted_count,
                "failed_reviews": failed_count,
                "themes_identified": len(themes),
                "sentiment_distribution": sentiment_totals,
                "approval_counts": approval_counts,
                "counting_methodology": (
                    "Theme review_count counts unique analyzed reviews mentioning a theme "
                    "(either as primary or secondary). Percentages divide review_count by "
                    f"total analyzed reviews ({analyzed_count}). total_mentions counts primary + secondary occurrences."
                ),
            },
            "themes": [t.model_dump() for t in themes],
            "reviews": merged_reviews,
            "progress": self.get_progress(dataset_id),
        }

    def _select_target_records(
        self,
        records: list[ReviewRecord],
        req: RunAnalysisRequest,
    ) -> list[ReviewRecord]:
        total = len(records)
        if req.selection_mode == "range":
            start = req.start_index or 1
            end = req.end_index or total
            if start > total:
                raise ValueError(f"Start review ({start}) exceeds dataset size ({total}).")
            if start > end:
                raise ValueError(f"Start review ({start}) cannot be greater than end review ({end}).")
            clamped_end = min(end, total)
            return records[start - 1 : clamped_end]

        if req.selection_mode == "last_n":
            n = req.limit or total
            return records[-min(n, total) :]

        if req.selection_mode == "first_n" or req.limit is not None:
            n = req.limit or total
            return records[: min(n, total)]

        return records

    def start_background_analysis(self, dataset_id: str, req: RunAnalysisRequest) -> dict[str, Any]:
        prog = self._progress[dataset_id]
        if prog.is_running:
            return {"started": False, "message": "Analysis is already running for this dataset.", "progress": prog.to_dict()}

        if not self.groq.is_configured():
            raise GroqConfigError(
                "GROQ_API_KEY is missing. Add GROQ_API_KEY to your .env file before running AI analysis."
            )

        records, _ = self.get_dataset(dataset_id)
        target_records = self._select_target_records(records, req)

        prog.is_running = True
        prog.phase = "starting"
        prog.total_reviews_target = len(target_records)
        prog.themes_done = 0
        prog.drafts_done = 0
        prog.failed_count = 0
        prog.batches_completed = 0
        prog.batches_total = 0
        prog.message = f"Preparing batches for {len(target_records)} selected review(s)..."
        prog.last_error = None
        prog.started_at = time.time()
        prog.finished_at = None

        thread = threading.Thread(
            target=self._run_safe,
            args=(dataset_id, req),
            daemon=True,
        )
        thread.start()
        return {"started": True, "message": "Analysis started.", "progress": prog.to_dict()}

    def _run_safe(self, dataset_id: str, req: RunAnalysisRequest) -> None:
        try:
            self.run_pipeline_sync(dataset_id, req)
        except Exception as exc:
            prog = self._progress[dataset_id]
            prog.is_running = False
            prog.phase = "error"
            prog.last_error = str(exc)
            prog.message = str(exc)
            prog.finished_at = time.time()

    def run_pipeline_sync(self, dataset_id: str, req: RunAnalysisRequest) -> dict[str, Any]:
        """Run theme identification, consolidation, and response drafting with per-batch checkpointing."""
        lock = self._locks[dataset_id]
        with lock:
            records, _ = self.get_dataset(dataset_id)
            results_map = load_analysis_state(dataset_id)
            target_records = self._select_target_records(records, req)

            if req.selection_mode == "range":
                sel_label = f"Rows {req.start_index or 1}–{min(req.end_index or len(records), len(records))} ({len(target_records)} reviews)"
            elif req.selection_mode == "last_n":
                sel_label = f"Last {len(target_records)} reviews"
            elif req.selection_mode == "first_n" or req.limit is not None:
                sel_label = f"First {len(target_records)} reviews"
            else:
                sel_label = f"All {len(records)} reviews"

            selection_meta = {
                "active_selection": {
                    "selection_mode": req.selection_mode,
                    "limit": req.limit,
                    "start_index": req.start_index,
                    "end_index": req.end_index,
                    "label": sel_label,
                }
            }
            save_analysis_state(dataset_id, results_map, metadata=selection_meta)

            prog = self._progress[dataset_id]
            prog.is_running = True
            prog.started_at = prog.started_at or time.time()
            prog.finished_at = None
            prog.last_error = None
            prog.total_reviews_target = len(target_records)

            theme_pending: list[ReviewRecord] = []
            if req.stage in ("all", "themes_only"):
                for rec in target_records:
                    existing = results_map.get(rec.review_id)
                    if req.force_reprocess or not existing or not existing.primary_theme:
                        theme_pending.append(rec)

            draft_pending_ids: list[ReviewRecord] = []
            if req.stage in ("all", "responses_only"):
                for rec in target_records:
                    existing = results_map.get(rec.review_id)
                    if req.force_reprocess or not existing or not existing.ai_draft_response:
                        draft_pending_ids.append(rec)

            t_batch_size = req.batch_size or DEFAULT_THEME_BATCH_SIZE
            r_batch_size = req.batch_size or DEFAULT_RESPONSE_BATCH_SIZE

            theme_batches = prepare_batches(theme_pending, t_batch_size)
            draft_batches = prepare_batches(draft_pending_ids, r_batch_size)
            prog.batches_total = len(theme_batches) + len(draft_batches)
            prog.batches_completed = 0
            prog.themes_done = sum(
                1
                for r in target_records
                if (res := results_map.get(r.review_id)) and res.primary_theme
            )
            prog.drafts_done = sum(
                1
                for r in target_records
                if (res := results_map.get(r.review_id)) and res.ai_draft_response
            )
            prog.failed_count = 0

            model_used = self.groq.model_name

            # Stage 1: Theme Identification
            if theme_batches:
                prog.phase = "themes"
                for idx, batch in enumerate(theme_batches, start=1):
                    prog.message = f"Identifying themes (batch {idx}/{len(theme_batches)})..."
                    accepted, errors = analyze_review_batch(self.groq, batch)
                    apply_theme_results(results_map, accepted, errors, model_used=model_used)
                    save_analysis_state(dataset_id, results_map, metadata=selection_meta)
                    prog.batches_completed += 1
                    prog.themes_done = sum(
                        1
                        for r in target_records
                        if (res := results_map.get(r.review_id)) and res.primary_theme
                    )
                    prog.failed_count += len(errors)

            # Stage 1b: Consolidate themes only when new themes were extracted
            if theme_batches and req.stage in ("all", "themes_only") and results_map:
                prog.phase = "consolidating"
                prog.message = "Consolidating similar theme labels..."
                consolidate_themes(self.groq, results_map)
                save_analysis_state(dataset_id, results_map, metadata=selection_meta)

            # Stage 2: Response Drafting
            if draft_batches:
                prog.phase = "responses"
                for idx, batch in enumerate(draft_batches, start=1):
                    prog.message = f"Drafting polite responses (batch {idx}/{len(draft_batches)})..."
                    pairs = [(rec, results_map.get(rec.review_id)) for rec in batch]
                    accepted, errors = draft_response_batch(self.groq, pairs)
                    apply_draft_results(
                        results_map,
                        accepted,
                        errors,
                        model_used=model_used,
                        reset_approval=req.force_reprocess,
                    )
                    save_analysis_state(dataset_id, results_map, metadata=selection_meta)
                    prog.batches_completed += 1
                    prog.drafts_done = sum(
                        1
                        for r in target_records
                        if (res := results_map.get(r.review_id)) and res.ai_draft_response
                    )
                    prog.failed_count += len(errors)

            prog.is_running = False
            prog.phase = "completed"
            prog.finished_at = time.time()
            if prog.batches_total == 0:
                prog.message = (
                    f"Loaded {prog.themes_done}/{len(target_records)} already-analysed reviews "
                    f"for {sel_label} (0 new API calls needed)."
                )
            else:
                prog.message = (
                    f"Completed {sel_label}: {prog.themes_done}/{len(target_records)} classified, "
                    f"{prog.drafts_done}/{len(target_records)} drafted."
                )
            return prog.to_dict()

    def review_decision(
        self,
        dataset_id: str,
        review_id: str,
        req: ApprovalActionRequest,
    ) -> ReviewAnalysisResult:
        with self._locks[dataset_id]:
            records, _ = self.get_dataset(dataset_id)
            if review_id not in {r.review_id for r in records}:
                raise ApprovalError(f"Review '{review_id}' does not belong to dataset '{dataset_id}'.")
            results_map = load_analysis_state(dataset_id)
            updated = apply_human_decision(results_map, review_id, req)
            save_analysis_state(dataset_id, results_map)
            return updated

    def regenerate_response(
        self,
        dataset_id: str,
        review_id: str,
        instruction: str | None = None,
    ) -> ReviewAnalysisResult:
        with self._locks[dataset_id]:
            records, _ = self.get_dataset(dataset_id)
            rec = next((r for r in records if r.review_id == review_id), None)
            if rec is None:
                raise ApprovalError(f"Review '{review_id}' does not belong to dataset '{dataset_id}'.")

            results_map = load_analysis_state(dataset_id)
            existing = results_map.get(review_id)
            accepted, errors = draft_response_batch(
                self.groq,
                [(rec, existing)],
                extra_instruction=instruction,
            )
            if review_id in errors or review_id not in accepted:
                raise GroqServiceError(errors.get(review_id, "Failed to regenerate response."))

            apply_draft_results(
                results_map,
                accepted,
                errors,
                model_used=self.groq.model_name,
                reset_approval=True,
            )
            save_analysis_state(dataset_id, results_map)
            return results_map[review_id]
