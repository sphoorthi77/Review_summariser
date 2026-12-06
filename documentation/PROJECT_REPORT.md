# Project Report — Bukhara | AI Review Intelligence

## 1. Problem Statement
Public hospitality reviews contain rich, multi-topic customer feedback—often praising food while criticizing wait times, service pacing, or pricing within the same review. Manually reading 100+ reviews, grouping recurring themes accurately, and drafting thoughtful, non-generic replies is time-consuming, while fully automated AI replies risk making unverified promises or misinterpreting nuance.

## 2. Objective
Build a complete, working, production-styled **Review Summariser and Human-in-the-Loop Response Management System** using the supplied Bukhara restaurant datasets (`Bukhara_100_varied_reviews.csv` and `Bukhara_all_reviews.csv`) with genuine Groq API integration, deterministic Python analytics, and mandatory human approval before any response is approved for use.

## 3. Original Assignment Requirements
The internship exercise specifies:
> *"A tool that groups 100 public hotel or restaurant reviews into themes and drafts polite responses for human approval."*  
> **What it proves:** *"Prompt design, evaluation and human-in-the-loop."*

All three pillars are demonstrated end-to-end:
1. Grouping 100 customer reviews from `Bukhara_100_varied_reviews.csv` into consolidated, evidence-backed themes.
2. Drafting contextual, polite responses grounded strictly in each customer's actual review text.
3. Enforcing a human review workflow (`Pending Review`, `Approved`, `Edited and Approved`, `Rejected`) with draft editing, rejection, regeneration, and separated CSV exports.

## 4. Input Datasets and Characteristics

| Dataset | Role | Records | Columns | Missing Values | Duplicate `review_id` | Duplicate `review_full` Text | Rating Distribution (1★–5★) | Average Rating | Date Range |
|---|---|---|---|---|---|---|---|---|---|
| `Bukhara_100_varied_reviews.csv` | **Primary Assignment Dataset** | 100 | 9 | 0 | 0 | 0 | 1★: 2, 2★: 3, 3★: 8, 4★: 20, 5★: 67 | 4.47 | 2008-12-14 to 2020-01-29 |
| `Bukhara_all_reviews.csv` | **Optional Extended Dataset** | 3,961 | 13 | 0 | 0 | 1 pair (`review_152831191` & `review_153835989`) | 1★: 96, 2★: 119, 3★: 336, 4★: 807, 5★: 2,603 | 4.44 | 2007-11-22 to 2020-11-08 |

- **Data integrity:** Both original CSV files remain unmodified in the project root. All 100 `review_id`s in `Bukhara_100_varied_reviews.csv` also appear in `Bukhara_all_reviews.csv`, so the application isolates outputs strictly in separate directories (`data/output/varied_100/` and `data/output/all_3961/`).
- **Duplicate handling:** `data_processor.py` preserves distinct `review_id` records (including the duplicate text pair in `Bukhara_all_reviews.csv`, which has different dates, ratings, and authors) while flagging `is_duplicate_text = True` and listing `duplicate_of_ids`.

## 5. Architecture
A **Hybrid Python + Generative AI** pipeline (detailed in [ARCHITECTURE.md](file:///c:/Users/Sphoorthi/Downloads/Review%20summariser/documentation/ARCHITECTURE.md)):
- **Python + Pandas (`data_processor.py`, `approval_service.py`, `theme_analyser.py` aggregation):** CSV loading, column/rating validation, duplicate flagging, PII stripping (`author_id` and `url_restaurant` are removed before AI calls), exact theme counts/percentages, atomic checkpointing, and CSV export.
- **Groq API (`groq_service.py`, `theme_analyser.py`, `response_generator.py`):** Batched structured JSON classification, theme consolidation, and polite response drafting.
- **FastAPI + Vanilla HTML/CSS/JS:** Interactive workspace supporting two independently selectable datasets and custom review selection (`All`, `First N`, `Last N`, or `Custom Range` e.g. rows `3000–3700`).

## 6. Technology Stack & Selection Rationale
- **Python 3.13 & Pandas (`2.2.3`):** Reliable, deterministic tabular validation and aggregation; pinned `<3.0.0` in `requirements.txt` for compatibility with Windows Application Control policies.
- **Groq Official Python SDK (`groq`) & `openai/gpt-oss` models (`openai/gpt-oss-20b` / `openai/gpt-oss-120b`):** Supports strict `json_schema` constrained decoding (`strict: True`) with `reasoning_effort="low"` and automatic sub-batch splitting/fallback. Configurable via `GROQ_MODEL` in `.env` (`openai/gpt-oss-120b` currently active in `.env`).
- **FastAPI & Uvicorn:** Clean typed REST API, automatic validation, and static serving without heavy frameworks.
- **HTML, CSS, JavaScript:** Lightweight, responsive UI without React/Next.js build overhead, using native CSS progress/bar visualizations.
- **Pytest & `python-dotenv`:** Reproducible testing and secret management via `.env`.

## 7. Python Data-Processing Responsibilities
Python computes all deterministic metrics directly from CSV/JSON state—never delegating arithmetic to the LLM:
- Column verification, rating range checks (`1..5`), and whitespace normalization.
- Exact star-rating distributions, mean ratings, and positive/neutral/negative rating counts.
- Custom target slicing (`All`, `First N`, `Last N`, `From–To` row range), batch slicing (`prepare_batches`), and resumable checkpointing (`analysis_state.json`).
- Theme frequency, primary vs. secondary counts, total mentions, and percentages.

## 8. Groq AI Responsibilities
Groq handles strictly language-understanding and drafting tasks:
1. Reading full review text (`review_full`) to assign `primary_theme`, `secondary_themes` (0–3), text-based `sentiment` (`Positive`, `Negative`, `Mixed`, `Neutral`), `key_point`, and `explanation`.
2. Consolidating synonymous raw theme labels across the dataset into canonical names.
3. Drafting concise, non-generic guest responses grounded in the review text.

## 9. Theme Identification Methodology & Live Results (`Varied Reviews — 100`)
- **Counting methodology:** `review_count` counts unique analyzed reviews mentioning a theme (either primary or secondary). Percentage = `review_count / total_analyzed_reviews * 100` (denominator = `100`). `total_mentions = primary_count + secondary_count`.
- **Execution:** All **100 / 100** reviews in `Bukhara_100_varied_reviews.csv` were classified (`openai/gpt-oss-20b` across resumable batches) and drafted (`openai/gpt-oss-20b` for initial batch + `openai/gpt-oss-120b` in `184.57s` across 18 batches of 5 after `20b` hit its 200k daily token quota) with **0 failed reviews**.
- **AI text sentiment distribution:** `Positive: 77`, `Mixed: 15`, `Negative: 7`, `Neutral: 1`.

| Consolidated Theme | Reviews (`n=100`) | % of Reviews |
|---|---:|---:|
| Food Quality & Taste | 91 | 91.0% |
| Service & Hospitality | 50 | 50.0% |
| Ambience & Atmosphere | 33 | 33.0% |
| Pricing & Value for Money | 24 | 24.0% |
| Waiting Time & Reservations | 19 | 19.0% |
| Overall Dining Experience | 11 | 11.0% |
| Menu Variety & Options | 9 | 9.0% |
| Authenticity & Heritage | 6 | 6.0% |
| Portion Size | 5 | 5.0% |
| Family Friendly | 1 | 1.0% |

## 10. Response Drafting Methodology
System prompts enforce tailored empathy for negative/mixed feedback, specific appreciation for positive reviews, and strict prohibitions against promising refunds, discounts, complimentary items, or unconfirmed management actions. Every draft is tagged **`AI-GENERATED DRAFT — PENDING HUMAN APPROVAL`**.

## 11. Human Approval Workflow
Reviewers inspect the original review, rating, themes, and AI draft, then choose **Approve Response** (`Approved` if unchanged or `Edited and Approved` if edited, preserving `ai_draft_response`), **Reject**, or **Regenerate Draft**. Exports cleanly separate `approved_responses` (`Approved` + `Edited and Approved`) from `drafts` and `rejected_responses`.

## 12. UI Design & Application Workflow
The web interface (`frontend/index.html`) features:
- Top sticky status bar (active dataset, loaded review count, analysis progress, Groq connection status without exposing credentials).
- Two prominent dataset selection cards (`All Reviews — 3,961` and `Varied Reviews — 100`).
- Flexible selection controls (`All`, `First N`, `Last N`, `Custom Range From–To`).
- Overview KPI cards, full Theme Intelligence frequency & sentiment/rating bars, searchable/filterable Review Explorer (with `Analysed only` filter & detail modal), dedicated Human Approval Queue, and Exports & Data Audit tab.

## 13. Testing Methodology
Automated Pytest suite (**17 tests**, verified after the final code edit):
- **16 unit/service tests** (`test_data_processor.py`, `test_groq_service.py`, `test_theme_analyser.py`, `test_response_generator.py`, `test_approval_service.py`) covering CSV validation, duplicate detection, PII stripping, Groq error/retry/JSON handling, omitted-ID retry, theme consolidation/aggregation, draft validation, approval/edit/reject persistence, and all 5 CSV exports.
- **1 FastAPI integration test** (`test_api.py`) verifying dataset isolation, custom range & last-N slicing (`3000–3700`, last `100`), approval decisions, CSV export headers, and error codes using mocked Groq responses.

## 14. Actual Evaluation Results (25-Review Stratified Benchmark)
Evaluated a stratified 25-review sample from `Bukhara_100_varied_reviews.csv` (all 2×1★, all 3×2★, 5×3★, 6×4★, 9×5★) documented in [eval_ground_truth_25.json](file:///c:/Users/Sphoorthi/Downloads/Review%20summariser/evaluation/eval_ground_truth_25.json) and [evaluation_results_25.json](file:///c:/Users/Sphoorthi/Downloads/Review%20summariser/evaluation/evaluation_results_25.json).

- **Automated checks:**
  - Theme classification coverage (AI primary/secondary themes matched manually verified themes): **25 / 25 (100.0%)**
  - Sentiment exact match vs. manual ground truth: **18 / 25 (72.0%)** (7 cases—mostly 4★/5★ mixed reviews or neutral `3★` reviews—classified as `Positive`, `Mixed`, or `Neutral` differently from manual boundary labels)
  - Non-empty draft responses: **25 / 25 (100.0%)**
  - Prohibited promise regex flags: **1 / 25** (`review_249654315`, where the AI echoed the guest's own mention of a *"Club ITC discount"*—no discount was promised, and it was edited during human review)
- **Manual human review outcomes on the 25-review sample:**
  - **Approved without changes:** **20 / 25 (80.0%)**
  - **Edited and approved:** **4 / 25 (16.0%)** — `review_249654315` (removed `"discount"` wording), `review_571115775` (fixed `"the partner's dish"` to `"your partner's dish"`), `review_219345050` (added vegetarian option acknowledgment), `review_427709413` (strengthened apology for slow order wait)
  - **Rejected:** **1 / 25 (4.0%)** — `review_327839045` (omitted guest feedback on cutlery absence and tax pricing)

## 15. Errors, Limitations & Observed Workarounds
- **Groq free-tier TPD limit (`openai/gpt-oss-20b`):** On the 100-review batch run, `openai/gpt-oss-20b` reached its 200,000 Tokens Per Day limit after finishing 100 theme classifications and 5 drafts; checkpointing preserved all progress, and switching to `openai/gpt-oss-120b` completed the remaining drafts cleanly.
- **Extended dataset (`Bukhara_all_reviews.csv`):** Validated (`3,961` records); tested live on custom range `3000–3004` (`5 / 5` classified + drafted in `30.2s`, `0` failures). Running all `3,961` rows is supported in chunks via the custom range selector (`From–To`) to respect Groq daily token limits.
- **Remaining 75 reviews in `varied_100`:** Classified and drafted by Groq, currently in `Pending Review` awaiting human review in the UI.

## 16. Improvements Made During Development
1. Added `_inline_strict_schema` (`strict: True`) and `reasoning_effort="low"` for `gpt-oss` models in `groq_service.py`, eliminating empty `failed_generation` errors and accelerating batch throughput.
2. Added automatic divide-and-conquer sub-batch splitting on `GroqOutputError` in `theme_analyser.py` and `response_generator.py`.
3. Added **Custom Limit** (`First N`, `Last N`) and **Custom Range** (`From row # – To row #`, e.g., `3000–3700`) controls in the UI and backend, removed the 12-theme chart cap so all themes (including `Waiting Time & Reservations`) always display, and fixed dataset-switching filter/polling resets.

## 17. Future Enhancements
- Add keyboard shortcuts for rapid approval of large review queues.
- Add date-range trend charts (2007–2020) in Python/Pandas for the 3,961-review extended dataset.
- Support optional offline CSV upload alongside the two built-in Bukhara datasets.
