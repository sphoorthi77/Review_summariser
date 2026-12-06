# Bukhara | AI Review Intelligence

An AI-powered **Review Summariser & Human-in-the-Loop Response Management** web application built for the Bukhara restaurant review internship assignment.

## Overview

This application implements a **Hybrid Python + Generative AI** architecture:
- **Python & Pandas** handle deterministic tasks: CSV ingestion, schema & rating validation, duplicate detection, PII stripping, theme frequency & percentage aggregation, checkpoint persistence, and CSV exports.
- **Groq API (`groq`)** handles language-intensive tasks: contextual review theme identification (primary + secondary themes + sentiment + grounded explanations), theme label consolidation, and polite, non-generic customer response drafting.
- **Human-in-the-Loop Workflow** enforces mandatory human review before any response is marked approved: reviewers can inspect the original review, edit the AI draft (while preserving the original AI text), **Approve**, **Reject**, or **Regenerate**.

## Datasets Supported

Both original datasets remain untouched in the project root and are independently selectable in the UI:

1. **Varied Reviews — 100 (`Bukhara_100_varied_reviews.csv`)** — *Primary Assignment Dataset*  
   100 reviews (ratings 1★–5★, average 4.47★, Dec 2008 – Jan 2020).
2. **All Reviews — 3,961 (`Bukhara_all_reviews.csv`)** — *Extended Analysis Dataset*  
   3,961 reviews (ratings 1★–5★, Oct 2007 – Nov 2020), stored and processed in complete isolation from the 100-review dataset.

## Tech Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, Pandas, Pydantic, Python-dotenv
- **AI Integration:** Groq API via official `groq` Python SDK (`openai/gpt-oss-120b` / `openai/gpt-oss-20b` configurable via `GROQ_MODEL`)
- **Frontend:** Vanilla HTML5, CSS3, and JavaScript (zero heavy frontend build frameworks)
- **Testing:** Pytest & FastAPI `TestClient`

## Setup & Running Locally

1. **Create and activate virtual environment** (already set up in `.venv/`):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Configure your Groq API Key**:
   Update `.env` in the project root:
   ```env
   GROQ_API_KEY=your_groq_api_key_here
   GROQ_MODEL=openai/gpt-oss-120b
   ```
   *(Never commit `.env` to Git; it is listed in `.gitignore`.)*

3. **Run the FastAPI application**:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
   ```
   Then open `http://127.0.0.1:8000` in your browser.

4. **Run automated tests**:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```

## Project Structure

- `app/` — FastAPI application, configuration, Pydantic schemas, and modular services (`data_processor.py`, `groq_service.py`, `theme_analyser.py`, `response_generator.py`, `approval_service.py`, `pipeline_service.py`).
- `frontend/` — Responsive web workspace (`index.html`, `css/styles.css`, `js/app.js`).
- `data/output/` — Isolated per-dataset checkpoint states (`varied_100/` and `all_3961/`).
- `tests/` — Automated Pytest unit and integration test suite.
- `evaluation/` — Stratified 25-review evaluation benchmark and script.
- `documentation/` — Architecture diagram, portfolio project report, and 2-minute demo script.
