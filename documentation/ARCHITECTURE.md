# System Architecture — Bukhara | AI Review Intelligence

## 1. Hybrid Python + Generative AI Design

The application separates deterministic, high-precision data work (handled by **Python & Pandas**) from language-intensive understanding and drafting (handled by the **Groq API** via the official `groq` Python SDK).

```text
+-----------------------------------------------------------------------+
|                       FRONTEND (HTML / CSS / JS)                      |
|  - Two Dataset Cards: Varied Reviews (100) & All Reviews (3,961)      |
|  - KPI Overview, Theme Frequency Charts, Review Explorer              |
|  - Human-in-the-Loop Approval Queue (Edit / Approve / Reject / Regen) |
+-----------------------------------+-----------------------------------+
                                    | REST JSON + CSV Downloads
                                    v
+-----------------------------------------------------------------------+
|                        FASTAPI BACKEND (app/main.py)                  |
|  app/api/routes.py -> app/services/pipeline_service.py                |
+---------+-------------------------+-------------------------+---------+
          |                         |                         |
          v                         v                         v
+-------------------+   +-----------------------+   +-------------------+
|  Data Processor   |   |    Groq AI Services   |   | Approval & Export |
| (data_processor)  |   | (groq_service,        |   | (approval_service)|
|                   |   |  theme_analyser,      |   |                   |
| - CSV ingestion   |   |  response_generator)  |   | - Per-dataset     |
| - Column & rating |   |                       |   |   JSON checkpoint |
|   validation      |   | - Batch theme ID      |   | - Preserves AI    |
| - Duplicate flags |   | - Theme consolidation |   |   draft vs edited |
| - PII stripping   |   | - Polite draft gen    |   | - Separate CSV    |
| - Theme & rating  |   | - Pydantic schema     |   |   exports         |
|   aggregation     |   |   validation & retry  |   |                   |
+---------+---------+   +-----------+-----------+   +---------+---------+
          |                         |                         |
          v                         v                         v
   Source CSVs (Read-Only)      Groq API               data/output/<dataset_id>/
   - Bukhara_100_...csv       (openai/gpt-oss-20b)      - analysis_state.json
   - Bukhara_all_...csv
```

## 2. Data Isolation Between Datasets

Both datasets share the exact same backend pipeline and UI workspace, while storing outputs in isolated directories:
- `data/output/varied_100/analysis_state.json`
- `data/output/all_3961/analysis_state.json`

Switching between **Varied Reviews — 100** and **All Reviews — 3,961** reloads only that dataset's source records, aggregated metrics, and human approval decisions.

## 3. Resumable Batch Processing & Validation

1. **Sanitized Payload**: `build_ai_payload()` extracts only `review_id`, `rating`, `title`, `review_text`, and `date`—omitting `author_id` and `url_restaurant`.
2. **Structured JSON**: Every Groq call validates strictly against a Pydantic `response_schema`, trying `json_schema` mode with automatic fallback to `json_object` + embedded schema instructions if required by the selected model.
3. **ID Verification & Retry**: `theme_analyser` and `response_generator` reject hallucinated `review_id`s and automatically retry any omitted or empty items individually.
4. **Atomic Checkpointing**: After each batch finishes, `save_analysis_state()` writes atomically via `.tmp` replacement so interrupted runs resume cleanly without reprocessing completed reviews.

## 4. Human-in-the-Loop Guarantee

- Every AI draft is labeled `AI-GENERATED DRAFT — PENDING HUMAN APPROVAL`.
- No response is automatically approved or published.
- When a human edits a draft and approves it, `ai_draft_response` remains preserved alongside `final_response`, `is_edited = True`, and `approval_status = "Edited and Approved"`.
- Exports separate `approved_responses` (`Approved` + `Edited and Approved`) from `drafts` and `rejected_responses`.
