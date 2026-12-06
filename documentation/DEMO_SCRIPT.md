# Two-Minute Demonstration Script — Bukhara | AI Review Intelligence

**Target Duration:** ~2 minutes  
**Purpose:** Walk through the internship assignment deliverables clearly during a screen recording or live interview.

---

### [0:00 – 0:20] Introduction & Architecture
- Open the running web app (`http://127.0.0.1:8000`).
- Point to the header: **"Bukhara | AI Review Intelligence"** and the Groq connection indicator.
- Explain briefly: *"This is a Hybrid Python + Generative AI application built with FastAPI, Pandas, and the official Groq Python SDK. Pandas handles CSV validation, duplicate detection, and exact counting, while Groq handles theme extraction and response drafting."*

### [0:20 – 0:40] Dataset Selection & Isolation
- Highlight the two dataset cards: **Varied Reviews — 100** (marked *Primary Assignment*) and **All Reviews — 3,961** (*Extended Dataset*).
- Show the validated review counts, date range, and average rating loaded from the CSVs.
- Explain: *"The primary 100-review dataset directly fulfills the internship assignment, while the 3,961-review file is supported independently in its own isolated state."*

### [0:40 – 1:10] Theme Intelligence & Review Explorer
- Show the Overview KPI cards (Total Analysed, Positive/Negative counts, Average Rating, Themes Identified, Pending Approvals).
- Walk through the **Theme Intelligence** tab:
  - Point out the Theme Frequency chart and Positive/Mixed/Neutral/Negative breakdown.
  - Explain the counting methodology: *"One review can express multiple themes—for example praising the Dal Bukhara while noting a long wait—so we track both unique reviews per theme and primary vs. secondary mentions."*
- Switch briefly to **Review Explorer**, filter by `Negative` or `Mixed`, and click **Inspect** on a review to show full traceability to its original `review_id` and text.

### [1:10 – 1:45] Human-in-the-Loop Approval Workflow
- Open the **Human Approval Queue** tab.
- Point out the **`AI-GENERATED DRAFT — PENDING HUMAN APPROVAL`** banner.
- Demonstrate all three human controls on real reviews:
  1. **Approve** an accurate positive draft as-is (`Approved`).
  2. **Edit & Approve** a mixed/negative draft to refine the tone—show that the original AI draft stays preserved alongside the edited final response (`Edited and Approved`).
  3. **Reject** or **Regenerate** a draft with reviewer guidance.

### [1:45 – 2:00] Exports & Evaluation Wrap-Up
- Open the **Exports & Data Audit** tab.
- Show the dataset integrity audit (0 missing values, duplicate text handling) and download the **Human-Approved Responses Only CSV**.
- Conclude: *"No response is ever auto-published, every output traces back to its original review ID, and we built a stratified 25-review evaluation benchmark to measure accuracy and safety."*
