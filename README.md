# Bukhara Review Summariser

An AI-powered review analysis tool that groups public restaurant reviews into themes, reports rating and sentiment insights, and drafts polite responses, with a **human review and approval step before any response is finalised**. Nothing is ever published automatically.

## Demo video link and reports:
https://drive.google.com/drive/folders/1cLFzcxmHFidCtwjnLvpKE57hmTaMqJh_?usp=sharing

---

## Table of Contents
1. [Problem Statement](#1-problem-statement)
2. [Objectives](#2-objectives)
3. [Key Features](#3-key-features)
4. [Datasets](#4-datasets)
5. [Architecture](#5-architecture)
6. [Processing Pipeline in Detail](#6-processing-pipeline-in-detail)
7. [Human-in-the-Loop Approval Workflow](#7-human-in-the-loop-approval-workflow)
8. [Technology Stack](#8-technology-stack)
9. [Project Structure](#9-project-structure)
10. [Installation and Setup](#10-installation-and-setup)
11. [Environment Variables (.env)](#11-environment-variables-env)
12. [Running the Application](#12-running-the-application)
13. [Using the Web Interface](#13-using-the-web-interface)
14. [API Reference](#14-api-reference)
15. [Exports](#15-exports)
16. [Results on the 100-Review Dataset](#16-results-on-the-100-review-dataset)
17. [Testing and Evaluation](#17-testing-and-evaluation)
18. [Responsible Use](#18-responsible-use)
19. [Troubleshooting](#19-troubleshooting)
20. [Limitations and Future Improvements](#20-limitations-and-future-improvements)

---

## 1. Problem Statement
A restaurant such as Bukhara receives hundreds or thousands of public reviews. Reading them one by one is slow, recurring themes are easy to miss, and writing a thoughtful reply to every guest takes a lot of time. Fully automated replies are risky because an AI can promise things the restaurant has not agreed to (refunds, discounts, free meals).

## 2. Objectives
- Group reviews into clear themes with accurate counts and percentages
- Show rating and sentiment insights that management can act on
- Draft polite, non-generic responses grounded in what each guest actually wrote
- Keep a human in control: every response must be reviewed before it is final
- Keep the numbers trustworthy by calculating them in Python, not with the language model

## 3. Key Features
| Feature | Description |
|---|---|
| Two selectable datasets | 100 varied reviews (primary) or all 3,961 reviews, each stored in isolation |
| Flexible review selection | All reviews, first N, last N, or a custom range |
| Batch processing | Reviews are sent to the model in batches (5, 10, 15 or 20 in the UI) with saved checkpoints so a run can resume |
| Pipeline stages | Run everything, themes only, or responses only |
| Theme analysis | Primary theme, secondary themes, sentiment and a short grounded explanation for each review |
| Theme consolidation | Similar theme labels are merged into a clean consolidated list |
| Once-per-theme counting | A review is counted once per theme, so percentages are not inflated |
| Rating analysis | Star distribution and average rating calculated from the source CSV |
| Management insights | Major takeaways and areas to focus on |
| Drafted responses | A polite, specific reply for each review |
| Forbidden-promise check | Flags words such as refund, discount, voucher, complimentary |
| Human approval | Approve, edit, reject or regenerate every draft; the original AI text is kept when edited |
| CSV exports | Themes, classifications, approved responses, rejected responses |
| Live Groq status | Header shows whether the Groq API is configured and can be verified with one click |

## 4. Datasets
| Dataset | File | Reviews | Rating range | Notes |
|---|---|---|---|---|
| Varied Reviews, 100 | `Bukhara_100_varied_reviews.csv` | 100 | 1★ to 5★ (average 4.47★) | Primary assignment dataset |
| All Reviews, 3,961 | `Bukhara_all_reviews.csv` | 3,961 | 1★ to 5★ (average 4.44★) | Extended dataset (2007 to 2020) |

Both original CSV files stay untouched in the project root. Results for each dataset are saved in separate folders under `data/output/` so switching datasets never mixes results.

## 5. Architecture

```
+-----------------------------------------------------------------------------+
|                       Web Interface (HTML / CSS / JS)                       |
|  Dataset select | Selection + batch settings | Theme dashboard | Explorer   |
|  Human Approval Queue | Exports and data audit                              |
+--------------------------------------+--------------------------------------+
                                       | REST (HTTP + JSON)
                                       v
+-----------------------------------------------------------------------------+
|                         FastAPI Backend (app/main.py)                       |
|                           Routes (app/api/routes.py)                        |
+--------------------------------------+--------------------------------------+
                                       |
         +-----------------------------+-----------------------------+
         v                             v                             v
+------------------+       +----------------------+       +--------------------+
| Data ingestion   |       | LLM analysis (Groq)  |       | Post-processing    |
| (Pandas)         |  -->  | themes, sentiment,   |  -->  | (Pandas)           |
| read, validate,  |       | key points, polite   |       | theme counts and % |
| clean, dedupe,   |       | draft responses      |       | rating distribution|
| batch            |       |                      |       | once-per-theme     |
+------------------+       +----------------------+       +--------------------+
                                       |
                                       v
+-----------------------------------------------------------------------------+
|     Human Review and Approval (approve / edit / reject / regenerate)        |
|              Saved checkpoint: data/output/<dataset>/analysis_state.json    |
+-----------------------------------------------------------------------------+
```

**Division of work**

| Python and Pandas (exact work) | Groq language model (language work) |
|---|---|
| CSV reading and schema validation | Identify themes in each review |
| Rating validation and duplicate handling | Understand context and sentiment |
| Removing personal details | Extract key review points |
| Splitting into batches and checkpoints | Consolidate similar theme labels |
| Theme counts and percentages | Draft polite responses |
| Rating distribution and averages | |
| Approval state and CSV exports | |

## 6. Processing Pipeline in Detail
1. **Select dataset.** Pick the 100-review or 3,961-review file.
2. **Select reviews.** Choose all reviews, the first N, the last N or a range.
3. **Choose batch size and stage.** Larger batches are faster; smaller batches are gentler on rate limits.
4. **Ingest and prepare.** The CSV is read, validated and cleaned, duplicates are handled, personal details are removed and fields are standardised.
5. **Analyse themes.** For each batch the model returns a primary theme, secondary themes, sentiment and a grounded explanation.
6. **Consolidate themes.** Near-duplicate theme names are merged.
7. **Aggregate.** Python counts unique reviews per theme and calculates percentages, primary, secondary and total mentions, and the rating distribution.
8. **Draft responses.** The model writes a polite reply for each review under strict rules (no refunds, discounts, vouchers, complimentary meals, policy changes or unconfirmed management actions).
9. **Check drafts.** A pattern check flags forbidden promises.
10. **Human review.** Every draft starts as *Pending Review* and becomes final only after a person approves it.
11. **Checkpoint.** State is saved after every batch to `analysis_state.json`, so interrupted runs can resume.

## 7. Human-in-the-Loop Approval Workflow
| Action | What happens |
|---|---|
| Approve | The final response is accepted as written |
| Edit and approve | The reviewer changes the wording; the original AI draft is preserved alongside the edit |
| Reject | The draft is marked rejected and excluded from the approved export |
| Regenerate | A new draft is requested from the model for that review |

No response can be marked approved without a reviewer action, and the tool cannot post anything to any external site.

## 8. Technology Stack
| Layer | Technology |
|---|---|
| Language | Python 3.13 |
| Backend | FastAPI, Uvicorn |
| Data | Pandas, Pydantic |
| AI | Groq API through the official `groq` Python SDK |
| Frontend | HTML5, CSS3 and vanilla JavaScript (no build step) |
| Configuration | python-dotenv |
| Testing | Pytest and FastAPI `TestClient` |

## 9. Project Structure
```
review-summariser/
├── app/
│   ├── main.py                    FastAPI entry point and static file serving
│   ├── config.py                  Settings, dataset registry, .env loading
│   ├── api/routes.py              REST endpoints
│   ├── models/schemas.py          Pydantic request and response models
│   └── services/
│       ├── data_processor.py      CSV ingestion, validation, cleaning, batching
│       ├── groq_service.py        Groq API client and error handling
│       ├── theme_analyser.py      Theme and sentiment analysis, aggregation
│       ├── response_generator.py  Polite response drafting and promise checks
│       ├── approval_service.py    Approve / edit / reject / regenerate, CSV exports
│       └── pipeline_service.py    Orchestrates the full run with checkpoints
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   └── js/app.js
├── data/output/
│   ├── varied_100/analysis_state.json
│   └── all_3961/analysis_state.json
├── evaluation/
│   ├── select_eval_sample.py      Builds the stratified 25-review sample
│   ├── run_evaluation.py          Compares AI output with my hand labels
│   ├── eval_ground_truth_25.json  My expected themes and sentiment
│   └── evaluation_results_25.json Results of the comparison
├── tests/                         Pytest suites
├── Bukhara_100_varied_reviews.csv
├── Bukhara_all_reviews.csv
├── requirements.txt
├── .env                           Your local secrets (never committed)
└── README.md
```

## 10. Installation and Setup
**Requirements:** Python 3.13 (3.11 or newer should also work), a Groq API key from https://console.groq.com

```bash
# 1. Clone the repository
git clone <your-repo-url>
cd review-summariser

# 2. Create a virtual environment
python -m venv .venv

# 3. Activate it
#    Windows (PowerShell):   .\.venv\Scripts\Activate.ps1
#    Windows (cmd):          .venv\Scripts\activate.bat
#    macOS / Linux:          source .venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt
```

## 11. Environment Variables (.env)
The app reads configuration from a `.env` file in the project root. **Never commit this file.** Variables already set in your shell are not overwritten by `.env`.

### Variable reference
| Variable | Required | Default | Description |
|---|---|---|---|
| `GROQ_API_KEY` | Yes | none | Your Groq API key. Without it the app starts but analysis cannot run. |
| `GROQ_MODEL` | No | `openai/gpt-oss-20b` | Groq model used for theme analysis and response drafting. This project was also run with `openai/gpt-oss-120b`. |

### Example `.env`
```env
# ---------------------------------------------------------
# Bukhara Review Summariser - environment configuration
# Copy this block into a file named .env in the project root.
# NEVER commit this file to Git.
# ---------------------------------------------------------

# Required: your Groq API key (https://console.groq.com/keys)
GROQ_API_KEY=your_groq_api_key_here

# Optional: Groq model name. Larger models are slower and may hit
# rate limits sooner; smaller models are faster.
GROQ_MODEL=openai/gpt-oss-120b
```

### Keeping secrets out of Git
Add this to `.gitignore`:
```gitignore
.env
.venv/
__pycache__/
```
If a key was ever committed, revoke it in the Groq console and create a new one.

### Setting variables without a file (optional)
```bash
# macOS / Linux
export GROQ_API_KEY="your_groq_api_key_here"
export GROQ_MODEL="openai/gpt-oss-120b"

# Windows PowerShell
$env:GROQ_API_KEY="your_groq_api_key_here"
$env:GROQ_MODEL="openai/gpt-oss-120b"
```

## 12. Running the Application
```bash
python -m uvicorn app.main:app --reload
```
Open **http://127.0.0.1:8000** in your browser. Interactive API docs are at http://127.0.0.1:8000/docs.

## 13. Using the Web Interface
1. Check the header: it shows the active dataset, review count, analysis progress and **Groq status**. Click **Verify** to test the live connection.
2. Choose a dataset card.
3. Choose **Review selection**, **Batch size** and **Pipeline stage**.
4. Click **Run / Resume Analysis** and watch the progress bar.
5. Explore the tabs:
   - **Theme Intelligence:** theme frequency with sentiment split, star ratings, AI-classified sentiment and a breakdown of each theme
   - **Review Explorer:** search and filter reviews by rating, theme, sentiment and approval status
   - **Human Approval Queue:** review, edit, approve, reject or regenerate drafted replies
   - **Exports & Data Audit:** download CSVs and inspect data quality
6. Use **Reset Dataset** to clear saved results for that dataset only.

## 14. API Reference
All endpoints are under `/api`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | App and Groq configuration status |
| POST | `/api/groq/verify` | Test the live Groq connection |
| GET | `/api/datasets` | List datasets with progress summaries |
| GET | `/api/datasets/{dataset_id}` | Full state for one dataset |
| POST | `/api/datasets/{dataset_id}/analyze` | Start or resume analysis |
| GET | `/api/datasets/{dataset_id}/progress` | Progress of a running analysis |
| DELETE | `/api/datasets/{dataset_id}/state` | Reset saved results for that dataset |
| POST | `/api/datasets/{dataset_id}/scope/all` | Clear a selection and show the full dataset |
| POST | `/api/datasets/{dataset_id}/reviews/{review_id}/decision` | Approve, edit or reject a draft |
| POST | `/api/datasets/{dataset_id}/reviews/{review_id}/regenerate` | Regenerate a draft |
| GET | `/api/datasets/{dataset_id}/export/{export_type}` | Download a CSV export |

**Dataset IDs:** `varied_100`, `all_3961`

**Analyze request body**
| Field | Allowed values | Default |
|---|---|---|
| `selection_mode` | `all`, `first_n`, `last_n`, `range` | `all` |
| `batch_size` | 1 to 25 | 5 |
| `stage` | `all`, `themes_only`, `responses_only` | `all` |

## 15. Exports
| `export_type` | Contents |
|---|---|
| `themes` | Theme summary with counts and percentages |
| `classifications` | Per-review themes and sentiment |
| `approved` | Approved and edited-and-approved responses |
| `rejected` | Rejected responses |

## 16. Results on the 100-Review Dataset
**Top themes**
| Theme | Reviews | Share |
|---|---|---|
| Food Quality & Taste | 91 | 91% |
| Service & Hospitality | 50 | 50% |
| Ambience & Atmosphere | 33 | 33% |
| Pricing & Value for Money | 24 | 24% |
| Waiting Time & Reservations | 19 | 19% |
| Overall Dining Experience | 11 | 11% |
| Menu Variety & Options | 9 | 9% |
| Authenticity & Heritage | 6 | 6% |
| Portion Size | 5 | 5% |
| Family Friendly | 1 | 1% |

**Star ratings:** 5★ 67%, 4★ 20%, 3★ 8%, 2★ 3%, 1★ 2% (average 4.47★)

**AI-classified sentiment:** Positive 77%, Mixed 15%, Neutral 1%, Negative 7%

## 17. Testing and Evaluation
### Automated tests
```bash
python -m pytest -v
```
| Test file | What it covers |
|---|---|
| `test_data_processor.py` | CSV validation, duplicates, cleaning |
| `test_theme_analyser.py` | Theme aggregation and once-per-theme counting |
| `test_response_generator.py` | Drafting rules and forbidden-promise checks |
| `test_approval_service.py` | Approve, edit, reject and regenerate state changes |
| `test_groq_service.py` | API errors and safe handling |
| `test_api.py` | REST endpoints |

### My 25-review evaluation
I selected a stratified sample of 25 reviews (all star ratings) and wrote my expected themes and sentiment before looking at the tool's output. I then compared the two and reviewed every drafted reply myself.

```bash
python evaluation/select_eval_sample.py
python evaluation/run_evaluation.py
```
| Measure | Result |
|---|---|
| Theme match | 25/25 (100%) |
| Sentiment exact match | 18/25 (72%) |
| Non-empty drafted responses | 25/25 |
| Approved without changes | 20 |
| Edited and approved | 4 |
| Rejected | 1 |
| Forbidden-promise flags | 1 (the word "discount", removed before approval) |

**Where it went wrong**
- 7 sentiment mismatches, mostly four- and five-star reviews that contained a complaint. I judged them *Mixed* and the AI said *Positive*. AI sentiment should be treated as an estimate.
- 1 draft was rejected because it ignored a guest's comments about missing cutlery and tax pricing.
- 4 drafts were edited for awkward phrasing, a stronger apology, an acknowledgment of vegetarian feedback and removal of the word "discount".

## 18. Responsible Use
| Area | What the project does |
|---|---|
| Personal data | Public review data only; personal details are stripped before text is sent to the model |
| Grounding | Every AI result includes a short explanation tied to the review text |
| Verifiable numbers | Counts, percentages and rating distributions are calculated by Pandas and can be checked against the CSV |
| No unsupported promises | The reply prompt forbids refunds, discounts, vouchers, complimentary meals and policy changes; a second check flags them |
| Human approval | Every draft needs a person; nothing is published automatically |
| Auditability | The original AI draft is kept next to any human edit |
| Secrets | The API key lives in `.env`, which is excluded from Git; the server returns a generic message on unexpected errors |

## 19. Troubleshooting
| Problem | Likely cause and fix |
|---|---|
| Header shows "Groq not configured" | `GROQ_API_KEY` is missing or empty in `.env`; restart the server after editing |
| Analysis fails with rate-limit errors | Use a smaller batch size or a smaller model, then click Run / Resume again |
| Results look stale after changing the model | Click Reset Dataset to clear the saved checkpoint for that dataset |
| `ModuleNotFoundError` | The virtual environment is not active or `pip install -r requirements.txt` was not run |
| Port 8000 already in use | Run with `--port 8001` |

## 20. Limitations and Future Improvements
- Tested on a 25-review sample labelled by one person; this is not a guarantee for all 3,961 reviews
- Theme matching in my evaluation is lenient (expected themes may appear as primary or secondary)
- Review text is sent to the Groq API, so only use data you are allowed to share with that service
- Public reviews are self-selected and may not represent all guests
- Future work: a larger multi-person labelled test set, per-theme trend charts over time, and multilingual review support
