"""End-to-end FastAPI API route tests with isolated state directories."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.api.routes as routes_module
import app.services.approval_service as approval_module
from app.main import create_app
from app.models.schemas import ReviewAnalysisResult
from app.services.approval_service import save_analysis_state
from app.services.groq_service import GroqService
from app.services.pipeline_service import PipelineManager


def test_api_endpoints_and_dataset_isolation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        approval_module,
        "get_dataset_output_dir",
        lambda ds_id: tmp_path / ds_id,
    )

    fake_groq = GroqService(api_key="", max_retries=1)
    manager = PipelineManager(groq_service=fake_groq)
    monkeypatch.setattr(routes_module, "pipeline_manager", manager)

    client = TestClient(create_app())

    # Health check without key
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["groq_configured"] is False

    # Datasets endpoint shows both real validated datasets
    ds_resp = client.get("/api/datasets")
    assert ds_resp.status_code == 200
    datasets = {d["dataset_id"]: d for d in ds_resp.json()["datasets"]}
    assert datasets["varied_100"]["valid_reviews"] == 100
    assert datasets["all_3961"]["valid_reviews"] == 3961

    # Seed an AI draft only in varied_100 and verify all_3961 stays untouched
    records_100, _ = manager.get_dataset("varied_100")
    first_id = records_100[0].review_id
    save_analysis_state(
        "varied_100",
        {
            first_id: ReviewAnalysisResult(
                review_id=first_id,
                primary_theme="Food Quality & Taste",
                sentiment="Positive",
                ai_draft_response="Thank you for visiting Bukhara!",
            )
        },
        output_dir=tmp_path / "varied_100",
    )

    dash_100 = client.get("/api/datasets/varied_100").json()
    dash_all = client.get("/api/datasets/all_3961").json()
    assert dash_100["analysis_summary"]["drafted_responses"] == 1
    assert dash_all["analysis_summary"]["drafted_responses"] == 0

    # Approve with edit on varied_100
    dec = client.post(
        f"/api/datasets/varied_100/reviews/{first_id}/decision",
        json={"action": "approve", "edited_response": "Edited warm thank you!"},
    )
    assert dec.status_code == 200
    assert dec.json()["review"]["approval_status"] == "Edited and Approved"

    # Export approved CSV
    exp = client.get("/api/datasets/varied_100/export/approved")
    assert exp.status_code == 200
    assert "text/csv" in exp.headers["content-type"]
    assert first_id in exp.text

    # Invalid dataset returns 404
    assert client.get("/api/datasets/unknown_ds").status_code == 404

    # Missing key blocks live analysis cleanly with 400
    ana = client.post("/api/datasets/varied_100/analyze", json={"limit": 5})
    assert ana.status_code == 400
    assert "GROQ_API_KEY" in ana.json()["detail"]

    # Range selection slicing helper unit check
    all_recs, _ = manager.get_dataset("all_3961")
    from app.models.schemas import RunAnalysisRequest
    sliced_range = manager._select_target_records(
        all_recs,
        RunAnalysisRequest(selection_mode="range", start_index=3000, end_index=3700),
    )
    assert len(sliced_range) == 701
    assert sliced_range[0].review_id == all_recs[2999].review_id
    assert sliced_range[-1].review_id == all_recs[3699].review_id

    sliced_last = manager._select_target_records(
        all_recs,
        RunAnalysisRequest(selection_mode="last_n", limit=100),
    )
    assert len(sliced_last) == 100
    assert sliced_last[0].review_id == all_recs[-100].review_id

    sliced_20_25 = manager._select_target_records(
        all_recs,
        RunAnalysisRequest(selection_mode="range", start_index=20, end_index=25),
    )
    assert len(sliced_20_25) == 6
    assert [r.review_id for r in sliced_20_25] == [r.review_id for r in all_recs[19:25]]

    # Test active_selection scoping without deleting cached reviews
    save_analysis_state(
        "varied_100",
        {
            r.review_id: ReviewAnalysisResult(
                review_id=r.review_id,
                primary_theme="Food Quality & Taste",
                sentiment="Positive",
                ai_draft_response="Thank you!",
            )
            for r in records_100
        },
        output_dir=tmp_path / "varied_100",
        metadata={"active_selection": {"selection_mode": "last_n", "limit": 20, "label": "Last 20 reviews"}},
    )
    scoped_dash = client.get("/api/datasets/varied_100").json()
    assert scoped_dash["analysis_summary"]["analyzed_reviews"] == 20
    assert scoped_dash["analysis_summary"]["scoped_reviews_count"] == 20
    assert len(scoped_dash["reviews"]) == 20

    # Reset scope back to all -> all 100 cached reviews immediately appear
    unscoped = client.post("/api/datasets/varied_100/scope/all")
    assert unscoped.status_code == 200
    full_dash = client.get("/api/datasets/varied_100").json()
    assert full_dash["analysis_summary"]["analyzed_reviews"] == 100

    # Resetting one dataset clears its state without touching the other
    clr = client.delete("/api/datasets/varied_100/state")
    assert clr.status_code == 200
    assert clr.json()["cleared"] is True
    assert client.get("/api/datasets/varied_100").json()["analysis_summary"]["analyzed_reviews"] == 0
