"""FastAPI REST endpoints for dataset selection, AI analysis, human approval, and exports."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response

from app.config import DATASETS
from app.models.schemas import (
    ApprovalActionRequest,
    RegenerateResponseRequest,
    RunAnalysisRequest,
)
from app.services.approval_service import ApprovalError, export_csv, load_analysis_state
from app.services.data_processor import DataValidationError
from app.services.groq_service import (
    GroqAuthError,
    GroqConfigError,
    GroqRateLimitError,
    GroqServiceError,
)
from app.services.pipeline_service import PipelineManager
from app.services.theme_analyser import aggregate_themes

router = APIRouter(prefix="/api", tags=["review-summariser"])

# Shared manager instance; overridable in tests
pipeline_manager = PipelineManager()


def _validate_dataset_id(dataset_id: str) -> None:
    if dataset_id not in DATASETS:
        raise HTTPException(
            status_code=404,
            detail=f"Dataset '{dataset_id}' does not exist.",
        )


@router.get("/health")
def health_check() -> dict:
    """Return service health and secret-free Groq configuration status."""
    configured = pipeline_manager.groq.is_configured()
    return {
        "status": "ok",
        "groq_configured": configured,
        "groq_model": pipeline_manager.groq.model_name,
        "groq_status_label": (
            "API Key Configured" if configured else "Missing GROQ_API_KEY in .env"
        ),
    }


@router.post("/groq/verify")
def verify_groq_connection() -> dict:
    """Test an actual lightweight request to Groq to confirm connectivity."""
    try:
        return pipeline_manager.groq.verify_connection()
    except GroqConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GroqAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except GroqRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GroqServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/datasets")
def list_datasets() -> dict:
    """Return validated metadata and current progress for both datasets."""
    items = []
    for ds_id, spec in DATASETS.items():
        try:
            records, stats = pipeline_manager.get_dataset(ds_id)
            results_map = load_analysis_state(ds_id)
            analyzed = sum(
                1
                for r in records
                if (res := results_map.get(r.review_id)) and res.primary_theme
            )
            drafted = sum(
                1
                for r in records
                if (res := results_map.get(r.review_id)) and res.ai_draft_response
            )
            items.append(
                {
                    "dataset_id": ds_id,
                    "display_name": spec.display_name,
                    "short_label": spec.short_label,
                    "description": spec.description,
                    "file_name": stats.file_name,
                    "is_primary": spec.is_primary,
                    "total_rows": stats.total_rows,
                    "valid_reviews": stats.valid_reviews,
                    "average_rating": stats.average_rating,
                    "date_min": stats.date_min,
                    "date_max": stats.date_max,
                    "analyzed_reviews": analyzed,
                    "drafted_responses": drafted,
                    "is_running": pipeline_manager.get_progress(ds_id)["is_running"],
                }
            )
        except DataValidationError as exc:
            items.append(
                {
                    "dataset_id": ds_id,
                    "display_name": spec.display_name,
                    "short_label": spec.short_label,
                    "description": spec.description,
                    "file_name": spec.file_path.name,
                    "is_primary": spec.is_primary,
                    "error": str(exc),
                }
            )
    return {"datasets": items}


@router.get("/datasets/{dataset_id}")
def get_dataset_dashboard(dataset_id: str) -> dict:
    """Return full dataset stats, theme intelligence, reviews, and approval state."""
    _validate_dataset_id(dataset_id)
    try:
        return pipeline_manager.get_dashboard_payload(dataset_id)
    except (DataValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/analyze")
def start_analysis(dataset_id: str, body: RunAnalysisRequest) -> dict:
    """Start or resume batched Groq analysis for the selected dataset."""
    _validate_dataset_id(dataset_id)
    try:
        return pipeline_manager.start_background_analysis(dataset_id, body)
    except (DataValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GroqConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GroqServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/progress")
def get_analysis_progress(dataset_id: str) -> dict:
    """Poll current background analysis progress for a dataset."""
    _validate_dataset_id(dataset_id)
    return pipeline_manager.get_progress(dataset_id)


@router.delete("/datasets/{dataset_id}/state")
def clear_dataset_analysis(dataset_id: str) -> dict:
    """Reset saved AI classifications, drafts, and approvals for the selected dataset."""
    _validate_dataset_id(dataset_id)
    try:
        return pipeline_manager.clear_dataset_state(dataset_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/scope/all")
def reset_dataset_scope(dataset_id: str) -> dict:
    """Reset the active view scope to show all reviews in the dataset."""
    _validate_dataset_id(dataset_id)
    return pipeline_manager.clear_selection_scope(dataset_id)


@router.post("/datasets/{dataset_id}/reviews/{review_id}/decision")
def submit_human_decision(
    dataset_id: str,
    review_id: str,
    body: ApprovalActionRequest,
) -> dict:
    """Approve, Edit & Approve, or Reject a single AI-generated response draft."""
    _validate_dataset_id(dataset_id)
    try:
        updated = pipeline_manager.review_decision(dataset_id, review_id, body)
        return {"review": updated.model_dump(mode="json")}
    except ApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/reviews/{review_id}/regenerate")
def regenerate_review_response(
    dataset_id: str,
    review_id: str,
    body: RegenerateResponseRequest | None = None,
) -> dict:
    """Regenerate the AI draft response for a single review and reset approval to Pending."""
    _validate_dataset_id(dataset_id)
    try:
        instruction = body.instruction if body else None
        updated = pipeline_manager.regenerate_response(
            dataset_id,
            review_id,
            instruction=instruction,
        )
        return {"review": updated.model_dump(mode="json")}
    except ApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GroqConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GroqAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except GroqRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GroqServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/export/{export_type}")
def download_csv_export(dataset_id: str, export_type: str) -> Response:
    """Download CSV exports separately per dataset for the currently active view scope."""
    _validate_dataset_id(dataset_id)
    try:
        _, scoped_records, _ = pipeline_manager.get_scoped_records(dataset_id)
        results_map = load_analysis_state(dataset_id)
        themes, _ = aggregate_themes(scoped_records, results_map)
        filename, csv_content = export_csv(
            export_type=export_type,
            dataset_id=dataset_id,
            records=scoped_records,
            results_map=results_map,
            theme_summaries=themes,
        )
        return Response(
            content=csv_content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (DataValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
