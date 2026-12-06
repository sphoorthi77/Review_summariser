(() => {
  "use strict";

  const state = {
    activeDatasetId: "varied_100",
    datasetsMeta: [],
    dashboard: null,
    explorerPage: 1,
    explorerPageSize: 20,
    approvalPage: 1,
    approvalPageSize: 10,
    approvalFilter: "all",
    pollTimer: null,
    modalReviewId: null,
  };

  // --- Utilities ---
  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, type = "info") {
    const container = document.getElementById("toast-container");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  function showGlobalAlert(message, type = "info") {
    const el = document.getElementById("global-alert");
    if (!message) {
      el.className = "alert hidden";
      el.textContent = "";
      return;
    }
    el.className = `alert ${type}`;
    el.textContent = message;
  }

  async function apiJson(url, options = {}) {
    const resp = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || `Request failed (${resp.status})`);
    }
    return data;
  }

  function sentimentBadgeClass(sentiment) {
    switch (sentiment) {
      case "Positive": return "badge-positive";
      case "Negative": return "badge-negative";
      case "Mixed": return "badge-mixed";
      default: return "badge-neutral";
    }
  }

  function approvalBadgeClass(status) {
    switch (status) {
      case "Approved": return "badge-approved";
      case "Edited and Approved": return "badge-edited";
      case "Rejected": return "badge-rejected";
      default: return "badge-pending";
    }
  }

  function renderStars(rating) {
    const r = Number(rating) || 0;
    return "★".repeat(r) + "☆".repeat(Math.max(0, 5 - r));
  }

  // --- Initialization & Health ---
  async function loadHealth() {
    try {
      const health = await apiJson("/api/health");
      const dot = document.getElementById("groq-dot");
      const label = document.getElementById("header-groq-status");
      if (health.groq_configured) {
        dot.className = "status-dot ok";
        label.textContent = `Groq Ready (${health.groq_model})`;
      } else {
        dot.className = "status-dot warn";
        label.textContent = "GROQ_API_KEY Missing";
        showGlobalAlert(
          "GROQ_API_KEY is not configured in .env. Existing data & CSV exploration work now; add GROQ_API_KEY to .env to run new AI analysis.",
          "info"
        );
      }
    } catch (err) {
      document.getElementById("groq-dot").className = "status-dot err";
      document.getElementById("header-groq-status").textContent = "Backend Error";
      showGlobalAlert(err.message, "error");
    }
  }

  async function verifyGroq() {
    const btn = document.getElementById("btn-verify-groq");
    btn.disabled = true;
    btn.textContent = "Testing...";
    try {
      const res = await apiJson("/api/groq/verify", { method: "POST" });
      document.getElementById("groq-dot").className = "status-dot ok";
      document.getElementById("header-groq-status").textContent = `Connected (${res.model})`;
      showToast(res.message, "success");
      showGlobalAlert("", "info");
    } catch (err) {
      document.getElementById("groq-dot").className = "status-dot err";
      showToast(err.message, "error");
      showGlobalAlert(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Verify";
    }
  }

  // --- Dataset Cards ---
  async function loadDatasetsMeta() {
    const data = await apiJson("/api/datasets");
    state.datasetsMeta = data.datasets || [];
    renderDatasetCards();
  }

  function renderDatasetCards() {
    const grid = document.getElementById("dataset-cards-grid");
    // Order All Reviews — 3,961 and Varied Reviews — 100 cleanly
    const ordered = [...state.datasetsMeta].sort((a, b) =>
      a.dataset_id === "all_3961" ? -1 : 1
    );

    grid.innerHTML = ordered
      .map((ds) => {
        const isActive = ds.dataset_id === state.activeDatasetId;
        const badge = ds.is_primary
          ? '<span class="dataset-badge primary">Primary Assignment (100 Reviews)</span>'
          : '<span class="dataset-badge extended">Extended Dataset</span>';

        if (ds.error) {
          return `
            <button type="button" class="dataset-card ${isActive ? "active" : ""}" data-dataset="${escapeHtml(ds.dataset_id)}">
              <div class="dataset-card-top">
                <div>
                  <h3>${escapeHtml(ds.display_name)}</h3>
                  <span class="dataset-file">${escapeHtml(ds.file_name)}</span>
                </div>
                ${badge}
              </div>
              <p class="section-caption text-rose">${escapeHtml(ds.error)}</p>
            </button>
          `;
        }

        return `
          <button type="button" class="dataset-card ${isActive ? "active" : ""}" data-dataset="${escapeHtml(ds.dataset_id)}">
            <div class="dataset-card-top">
              <div>
                <h3>${escapeHtml(ds.display_name)}</h3>
                <span class="dataset-file">${escapeHtml(ds.file_name)}</span>
              </div>
              ${badge}
            </div>
            <p class="section-caption">${escapeHtml(ds.description)}</p>
            <div class="dataset-metrics">
              <span><strong>${ds.valid_reviews.toLocaleString()}</strong> valid reviews</span>
              <span>Avg: <strong>${ds.average_rating} ★</strong></span>
              <span>Analysed: <strong>${ds.analyzed_reviews.toLocaleString()}</strong> / ${ds.valid_reviews.toLocaleString()}</span>
              <span>Drafted: <strong>${ds.drafted_responses.toLocaleString()}</strong></span>
            </div>
          </button>
        `;
      })
      .join("");

    grid.querySelectorAll(".dataset-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextId = btn.getAttribute("data-dataset");
        if (nextId && nextId !== state.activeDatasetId) {
          switchDataset(nextId);
        }
      });
    });
  }

  async function switchDataset(datasetId) {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    state.activeDatasetId = datasetId;
    state.explorerPage = 1;
    state.approvalPage = 1;
    state.approvalFilter = "all";
    document.getElementById("explorer-search").value = "";
    document.getElementById("filter-rating").value = "";
    document.getElementById("filter-theme").value = "";
    document.getElementById("filter-sentiment").value = "";
    document.getElementById("filter-approval").value = "";
    document.getElementById("approval-search").value = "";
    document.querySelectorAll("[data-approval-filter]").forEach((p) =>
      p.classList.toggle("active", p.getAttribute("data-approval-filter") === "all")
    );
    showGlobalAlert("", "info");
    renderDatasetCards();
    await loadDashboard(datasetId);
  }

  // --- Load Full Dashboard ---
  async function loadDashboard(datasetId = state.activeDatasetId) {
    try {
      const payload = await apiJson(`/api/datasets/${datasetId}`);
      state.dashboard = payload;
      renderHeaderAndKpis();
      renderThemeIntelligence();
      populateThemeFilter();
      renderExplorer();
      renderApprovalQueue();
      renderAuditPanel();
      updateProgressUI(payload.progress);
      if (payload.progress && payload.progress.is_running) {
        startProgressPolling();
      }
    } catch (err) {
      showGlobalAlert(err.message, "error");
    }
  }

  function renderHeaderAndKpis() {
    const { dataset, analysis_summary } = state.dashboard;
    const approval = analysis_summary.approval_counts;
    const sel = analysis_summary.active_selection || { selection_mode: "all" };
    const isScoped = sel.selection_mode && sel.selection_mode !== "all";
    const scopedTotal = analysis_summary.scoped_reviews_count ?? dataset.valid_reviews;

    document.getElementById("header-dataset-name").textContent = dataset.display_name;
    document.getElementById("header-reviews-count").textContent = dataset.valid_reviews.toLocaleString();
    document.getElementById("header-analysis-status").textContent = isScoped
      ? `${analysis_summary.analyzed_reviews}/${scopedTotal} Selected`
      : `${analysis_summary.analyzed_reviews}/${dataset.valid_reviews} Analysed`;

    const scopeChip = document.getElementById("scope-chip");
    const clearScopeBtn = document.getElementById("btn-clear-scope");
    if (isScoped) {
      scopeChip.textContent = `Active Scope: ${sel.label}`;
      scopeChip.classList.remove("hidden");
      clearScopeBtn.classList.remove("hidden");
    } else {
      scopeChip.classList.add("hidden");
      clearScopeBtn.classList.add("hidden");
    }

    document.getElementById("active-dataset-banner").textContent =
      `Active Dataset: ${dataset.display_name} (${dataset.file_name})`;
    document.getElementById("export-dataset-label").textContent = isScoped
      ? `${dataset.display_name} — ${sel.label}`
      : dataset.display_name;

    const dateRange =
      dataset.date_min && dataset.date_max
        ? `${dataset.date_min} to ${dataset.date_max}`
        : "Unavailable";
    document.getElementById("date-range-chip").textContent = `Date Range: ${dateRange}`;

    document.getElementById("kpi-analyzed").textContent =
      analysis_summary.analyzed_reviews.toLocaleString();
    document.getElementById("kpi-analyzed-sub").textContent = isScoped
      ? `of ${scopedTotal.toLocaleString()} selected (${dataset.valid_reviews.toLocaleString()} loaded)`
      : `of ${dataset.valid_reviews.toLocaleString()} loaded reviews`;

    const sent = analysis_summary.sentiment_distribution || {};
    const aiPos = sent.Positive || 0;
    const aiNeg = sent.Negative || 0;

    const posRatingCount = isScoped
      ? (analysis_summary.scoped_positive_rating_count ?? 0)
      : dataset.positive_rating_count;
    const negRatingCount = isScoped
      ? (analysis_summary.scoped_negative_rating_count ?? 0)
      : dataset.negative_rating_count;

    document.getElementById("kpi-positive").textContent = aiPos.toLocaleString();
    document.getElementById("kpi-positive-sub").textContent = isScoped
      ? `Selected ≥ 4★: ${posRatingCount.toLocaleString()}`
      : `Full CSV ≥ 4★: ${posRatingCount.toLocaleString()}`;

    document.getElementById("kpi-negative").textContent = aiNeg.toLocaleString();
    document.getElementById("kpi-negative-sub").textContent = isScoped
      ? `Selected ≤ 2★: ${negRatingCount.toLocaleString()}`
      : `Full CSV ≤ 2★: ${negRatingCount.toLocaleString()}`;

    const hasAnalyzed = analysis_summary.analyzed_reviews > 0;
    const shownAvg = hasAnalyzed
      ? Number(analysis_summary.analyzed_average_rating ?? dataset.average_rating)
      : Number(dataset.average_rating);
    document.getElementById("kpi-avg-rating").textContent = `${shownAvg.toFixed(2)} ★`;
    document.getElementById("kpi-rating-sub").textContent = hasAnalyzed
      ? `Analysed 3★: ${analysis_summary.analyzed_neutral_rating_count} · Full CSV: ${dataset.average_rating.toFixed(2)} ★`
      : `Full CSV 3★ ratings: ${dataset.neutral_rating_count.toLocaleString()}`;

    document.getElementById("kpi-themes").textContent =
      analysis_summary.themes_identified.toLocaleString();

    document.getElementById("kpi-pending").textContent =
      approval.pending_review.toLocaleString();
    document.getElementById("kpi-approved-sub").textContent =
      `${approval.total_approved} approved · ${approval.rejected} rejected`;

    document.getElementById("tab-pending-badge").textContent =
      approval.pending_review.toLocaleString();
  }

  // --- Theme Intelligence & Charts ---
  function renderThemeIntelligence() {
    const { dataset, analysis_summary, themes } = state.dashboard;
    document.getElementById("methodology-note").textContent =
      analysis_summary.counting_methodology;

    // 1. Theme frequency chart (display all consolidated themes so none are hidden)
    const freqContainer = document.getElementById("chart-theme-frequency");
    if (!themes.length) {
      freqContainer.innerHTML =
        `<div class="empty-state">No themes identified yet for <strong>${escapeHtml(dataset.display_name)}</strong> (${dataset.valid_reviews.toLocaleString()} reviews loaded). Select a range or click <strong>Run / Resume Analysis</strong> above to extract themes including Waiting Time, Food Quality, Service, and Sentiment.</div>`;
    } else {
      freqContainer.innerHTML =
        themes
          .map((t) => {
            const total = Math.max(t.review_count, 1);
            const posW = (t.positive_count / total) * 100;
            const mixW = (t.mixed_count / total) * 100;
            const neuW = (t.neutral_count / total) * 100;
            const negW = (t.negative_count / total) * 100;
            return `
              <div class="bar-row">
                <div class="bar-row-top">
                  <strong>${escapeHtml(t.theme_name)}</strong>
                  <span>${t.review_count} reviews (${t.percentage_of_analyzed_reviews}%)</span>
                </div>
                <div class="bar-track" title="Positive: ${t.positive_count}, Mixed: ${t.mixed_count}, Neutral: ${t.neutral_count}, Negative: ${t.negative_count}">
                  <div class="bar-seg-pos" style="width:${posW}%"></div>
                  <div class="bar-seg-mix" style="width:${mixW}%"></div>
                  <div class="bar-seg-neu" style="width:${neuW}%"></div>
                  <div class="bar-seg-neg" style="width:${negW}%"></div>
                </div>
              </div>
            `;
          })
          .join("") +
        `<div class="legend-row">
          <span class="legend-item"><span class="legend-swatch bar-seg-pos"></span>Positive</span>
          <span class="legend-item"><span class="legend-swatch bar-seg-mix"></span>Mixed</span>
          <span class="legend-item"><span class="legend-swatch bar-seg-neu"></span>Neutral</span>
          <span class="legend-item"><span class="legend-swatch bar-seg-neg"></span>Negative</span>
        </div>`;
    }

    // 2. Rating & Sentiment distributions (computed over active scope!)
    const distContainer = document.getElementById("chart-distributions");
    const scopedReviews = state.dashboard.reviews || [];
    const rDist = { "5": 0, "4": 0, "3": 0, "2": 0, "1": 0 };
    scopedReviews.forEach((r) => {
      const k = String(r.rating_review);
      if (rDist[k] !== undefined) rDist[k] += 1;
    });
    const totalReviews = Math.max(scopedReviews.length, 1);

    const starRows = ["5", "4", "3", "2", "1"]
      .map((star) => {
        const cnt = rDist[star] || 0;
        const pct = ((cnt / totalReviews) * 100).toFixed(1);
        return `
          <div class="bar-row">
            <div class="bar-row-top">
              <span>${star} ★</span>
              <span>${cnt.toLocaleString()} (${pct}%)</span>
            </div>
            <div class="bar-track">
              <div class="bar-seg-star" style="width:${pct}%"></div>
            </div>
          </div>
        `;
      })
      .join("");

    const sDist = analysis_summary.sentiment_distribution || {};
    const totalAnalyzed = Math.max(analysis_summary.analyzed_reviews, 1);
    const sentimentRows = [
      { key: "Positive", cls: "bar-seg-pos" },
      { key: "Mixed", cls: "bar-seg-mix" },
      { key: "Neutral", cls: "bar-seg-neu" },
      { key: "Negative", cls: "bar-seg-neg" },
    ]
      .map((item) => {
        const cnt = sDist[item.key] || 0;
        const pct = analysis_summary.analyzed_reviews
          ? ((cnt / totalAnalyzed) * 100).toFixed(1)
          : "0.0";
        return `
          <div class="bar-row">
            <div class="bar-row-top">
              <span>${item.key}</span>
              <span>${cnt.toLocaleString()} (${pct}%)</span>
            </div>
            <div class="bar-track">
              <div class="${item.cls}" style="width:${pct}%"></div>
            </div>
          </div>
        `;
      })
      .join("");

    distContainer.innerHTML = `
      <div class="dist-subsection">
        <h4>Customer Star Ratings (Source CSV)</h4>
        ${starRows}
      </div>
      <div class="dist-subsection">
        <h4>AI-Classified Text Sentiment (${analysis_summary.analyzed_reviews} analysed)</h4>
        ${sentimentRows}
      </div>
    `;

    // 3. Detailed Theme Cards
    const themesList = document.getElementById("themes-list");
    if (!themes.length) {
      themesList.innerHTML =
        '<div class="empty-state">No themes identified yet for this dataset.</div>';
      return;
    }

    themesList.innerHTML = themes
      .map((t) => {
        const obsHtml = (t.key_observations || [])
          .map((o) => `<li>${escapeHtml(o)}</li>`)
          .join("");
        const excHtml = (t.representative_excerpts || [])
          .map(
            (ex) => `
            <div class="excerpt-box">
              <strong>${escapeHtml(ex.review_id)}</strong> (${escapeHtml(ex.rating)}★ · ${escapeHtml(ex.sentiment)}):
              "${escapeHtml(ex.excerpt)}"
            </div>`
          )
          .join("");

        return `
          <article class="theme-card">
            <div class="theme-card-header">
              <h4>${escapeHtml(t.theme_name)}</h4>
              <span class="theme-pct-pill">${t.review_count} reviews · ${t.percentage_of_analyzed_reviews}%</span>
            </div>
            <div class="theme-stats-row">
              <span>Primary: <strong>${t.primary_count}</strong></span>
              <span>Secondary: <strong>${t.secondary_count}</strong></span>
              <span>Mentions: <strong>${t.total_mentions}</strong></span>
              <span>Avg Rating: <strong>${t.average_rating} ★</strong></span>
            </div>
            <div class="theme-stats-row">
              <span class="text-emerald">Positive: <strong>${t.positive_count}</strong></span>
              <span class="text-amber">Mixed: <strong>${t.mixed_count}</strong></span>
              <span>Neutral: <strong>${t.neutral_count}</strong></span>
              <span class="text-rose">Negative: <strong>${t.negative_count}</strong></span>
            </div>
            ${obsHtml ? `<ul class="theme-observations">${obsHtml}</ul>` : ""}
            ${excHtml ? `<div class="theme-excerpts">${excHtml}</div>` : ""}
          </article>
        `;
      })
      .join("");
  }

  // --- Review Explorer ---
  function populateThemeFilter() {
    const select = document.getElementById("filter-theme");
    const current = select.value;
    const themes = state.dashboard?.themes || [];
    select.innerHTML =
      '<option value="">All themes</option>' +
      themes
        .map((t) => `<option value="${escapeHtml(t.theme_name)}">${escapeHtml(t.theme_name)} (${t.review_count})</option>`)
        .join("");
    if (themes.some((t) => t.theme_name === current)) {
      select.value = current;
    }
  }

  function getFilteredExplorerReviews() {
    const reviews = state.dashboard?.reviews || [];
    const q = document.getElementById("explorer-search").value.trim().toLowerCase();
    const rating = document.getElementById("filter-rating").value;
    const theme = document.getElementById("filter-theme").value;
    const sentiment = document.getElementById("filter-sentiment").value;
    const approval = document.getElementById("filter-approval").value;

    return reviews.filter((r) => {
      if (rating && String(r.rating_review) !== rating) return false;
      if (sentiment && (r.sentiment || "") !== sentiment) return false;
      if (approval === "__analyzed__") {
        if (!r.primary_theme) return false;
      } else if (approval === "__not_analyzed__") {
        if (r.primary_theme) return false;
      } else if (approval && (r.approval_status || "") !== approval) {
        return false;
      }
      if (theme) {
        const allThemes = [r.primary_theme, ...(r.secondary_themes || [])].filter(Boolean);
        if (!allThemes.includes(theme)) return false;
      }
      if (q) {
        const hay = [
          r.review_id,
          r.title_review,
          r.prepared_text,
          r.primary_theme || "",
          ...(r.secondary_themes || []),
          r.key_point || "",
        ]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderExplorer() {
    const filtered = getFilteredExplorerReviews();
    const totalPages = Math.max(1, Math.ceil(filtered.length / state.explorerPageSize));
    state.explorerPage = Math.min(state.explorerPage, totalPages);
    const start = (state.explorerPage - 1) * state.explorerPageSize;
    const pageRows = filtered.slice(start, start + state.explorerPageSize);

    document.getElementById("explorer-count-label").textContent =
      `Showing ${filtered.length.toLocaleString()} review(s)`;
    document.getElementById("explorer-page-info").textContent =
      `Page ${state.explorerPage} of ${totalPages}`;
    document.getElementById("explorer-prev").disabled = state.explorerPage <= 1;
    document.getElementById("explorer-next").disabled = state.explorerPage >= totalPages;

    const tbody = document.getElementById("explorer-tbody");
    if (!pageRows.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="empty-cell">No reviews match your current filters.</td></tr>';
      return;
    }

    tbody.innerHTML = pageRows
      .map((r) => {
        const excerpt =
          r.prepared_text.length > 140
            ? r.prepared_text.slice(0, 140) + "..."
            : r.prepared_text;
        const themeChips = r.primary_theme
          ? `<span class="theme-chip primary">${escapeHtml(r.primary_theme)}</span>` +
            (r.secondary_themes || [])
              .map((s) => `<span class="theme-chip">${escapeHtml(s)}</span>`)
              .join("")
          : '<span class="pill-label">Not analysed</span>';

        const sentBadge = r.sentiment
          ? `<span class="badge ${sentimentBadgeClass(r.sentiment)}">${escapeHtml(r.sentiment)}</span>`
          : '<span class="pill-label">—</span>';

        const statusBadge = r.ai_draft_response
          ? `<span class="badge ${approvalBadgeClass(r.approval_status)}">${escapeHtml(r.approval_status)}</span>`
          : '<span class="pill-label">No draft yet</span>';

        return `
          <tr>
            <td>
              <div class="review-id-code">${escapeHtml(r.review_id)}</div>
              <div class="pill-label">${escapeHtml(r.date)}</div>
            </td>
            <td><strong>${r.rating_review} ★</strong></td>
            <td>
              <strong>${escapeHtml(r.title_review)}</strong>
              <div class="section-caption">${escapeHtml(excerpt)}</div>
            </td>
            <td>${themeChips}</td>
            <td>${sentBadge}</td>
            <td>${statusBadge}</td>
            <td>
              <button type="button" class="btn btn-sm btn-secondary btn-inspect" data-review-id="${escapeHtml(r.review_id)}">
                Inspect
              </button>
            </td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll(".btn-inspect").forEach((btn) => {
      btn.addEventListener("click", () => {
        openReviewModal(btn.getAttribute("data-review-id"));
      });
    });
  }

  // --- Human-in-the-Loop Approval Queue ---
  function getFilteredApprovalReviews() {
    const reviews = (state.dashboard?.reviews || []).filter((r) => Boolean(r.ai_draft_response));
    const q = document.getElementById("approval-search").value.trim().toLowerCase();

    return reviews.filter((r) => {
      if (state.approvalFilter !== "all" && r.approval_status !== state.approvalFilter) {
        return false;
      }
      if (q) {
        const hay = `${r.review_id} ${r.title_review} ${r.prepared_text} ${r.primary_theme || ""} ${r.ai_draft_response || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderApprovalQueue() {
    const list = document.getElementById("approval-queue-list");
    const filtered = getFilteredApprovalReviews();
    const totalPages = Math.max(1, Math.ceil(filtered.length / state.approvalPageSize));
    state.approvalPage = Math.min(state.approvalPage, totalPages);
    const start = (state.approvalPage - 1) * state.approvalPageSize;
    const pageItems = filtered.slice(start, start + state.approvalPageSize);

    document.getElementById("approval-page-info").textContent =
      `Page ${state.approvalPage} of ${totalPages} (${filtered.length} drafted)`;
    document.getElementById("approval-prev").disabled = state.approvalPage <= 1;
    document.getElementById("approval-next").disabled = state.approvalPage >= totalPages;

    if (!pageItems.length) {
      list.innerHTML =
        '<div class="empty-state">No drafted responses match this filter. Run the AI pipeline or switch status filters.</div>';
      return;
    }

    list.innerHTML = pageItems
      .map((r) => {
        const draftValue = r.final_response || r.ai_draft_response || "";
        const themeChips = r.primary_theme
          ? `<span class="theme-chip primary">${escapeHtml(r.primary_theme)}</span>` +
            (r.secondary_themes || [])
              .map((s) => `<span class="theme-chip">${escapeHtml(s)}</span>`)
              .join("")
          : "";

        const originalBox = r.is_edited
          ? `<div class="original-ai-quote">
               <strong>Original AI Draft (Preserved):</strong> ${escapeHtml(r.ai_draft_response)}
             </div>`
          : "";

        return `
          <article class="approval-card" data-review-card="${escapeHtml(r.review_id)}">
            <div class="approval-card-header">
              <div class="approval-card-meta">
                <span class="review-id-code">${escapeHtml(r.review_id)}</span>
                <strong>${renderStars(r.rating_review)} (${r.rating_review}/5)</strong>
                <span class="pill-label">${escapeHtml(r.date)}</span>
                ${r.sentiment ? `<span class="badge ${sentimentBadgeClass(r.sentiment)}">${escapeHtml(r.sentiment)}</span>` : ""}
              </div>
              <span class="badge ${approvalBadgeClass(r.approval_status)}">${escapeHtml(r.approval_status)}</span>
            </div>

            <div class="approval-grid">
              <div class="customer-box">
                <span class="box-label">Original Customer Review</span>
                <div><strong>${escapeHtml(r.title_review)}</strong></div>
                <div>${escapeHtml(r.prepared_text)}</div>
                <div>${themeChips}</div>
                ${r.key_point ? `<div class="section-caption"><strong>Key Point:</strong> ${escapeHtml(r.key_point)}</div>` : ""}
              </div>

              <div class="draft-box">
                <span class="box-label">Response Draft &amp; Human Review</span>
                <div class="ai-warning-banner">${escapeHtml(r.ai_draft_label)}</div>
                ${originalBox}
                <textarea class="response-textarea" id="textarea-${escapeHtml(r.review_id)}" aria-label="Editable response for ${escapeHtml(r.review_id)}">${escapeHtml(draftValue)}</textarea>
                <input type="text" class="note-input" id="note-${escapeHtml(r.review_id)}" placeholder="Optional reviewer note (for evaluation log)..." value="${escapeHtml(r.reviewer_note || "")}" />
                <div class="approval-actions">
                  <button type="button" class="btn btn-sm btn-approve" data-action="approve" data-id="${escapeHtml(r.review_id)}">
                    Approve Response
                  </button>
                  <button type="button" class="btn btn-sm btn-reject" data-action="reject" data-id="${escapeHtml(r.review_id)}">
                    Reject
                  </button>
                  <button type="button" class="btn btn-sm btn-secondary" data-action="regenerate" data-id="${escapeHtml(r.review_id)}">
                    Regenerate Draft
                  </button>
                </div>
              </div>
            </div>
          </article>
        `;
      })
      .join("");

    list.querySelectorAll("[data-action]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const action = btn.getAttribute("data-action");
        const rid = btn.getAttribute("data-id");
        if (action === "approve" || action === "reject") {
          await handleDecision(rid, action, btn);
        } else if (action === "regenerate") {
          await handleRegenerate(rid, btn);
        }
      });
    });
  }

  async function handleDecision(reviewId, action, btn) {
    const textarea = document.getElementById(`textarea-${reviewId}`);
    const noteInput = document.getElementById(`note-${reviewId}`);
    btn.disabled = true;
    try {
      const res = await apiJson(
        `/api/datasets/${state.activeDatasetId}/reviews/${encodeURIComponent(reviewId)}/decision`,
        {
          method: "POST",
          body: JSON.stringify({
            action,
            edited_response: textarea ? textarea.value : null,
            reviewer_note: noteInput ? noteInput.value : null,
          }),
        }
      );
      showToast(`Review ${reviewId}: ${res.review.approval_status}`, "success");
      await loadDashboard(state.activeDatasetId);
      await loadDatasetsMeta();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  }

  async function handleRegenerate(reviewId, btn) {
    const noteInput = document.getElementById(`note-${reviewId}`);
    const instruction = noteInput && noteInput.value.trim() ? noteInput.value.trim() : null;
    btn.disabled = true;
    const origText = btn.textContent;
    btn.textContent = "Regenerating...";
    try {
      await apiJson(
        `/api/datasets/${state.activeDatasetId}/reviews/${encodeURIComponent(reviewId)}/regenerate`,
        {
          method: "POST",
          body: JSON.stringify({ instruction }),
        }
      );
      showToast(`Generated fresh draft for ${reviewId} (Pending Review).`, "success");
      await loadDashboard(state.activeDatasetId);
      await loadDatasetsMeta();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = origText;
    }
  }

  // --- Audit Panel ---
  function renderAuditPanel() {
    const { dataset, analysis_summary } = state.dashboard;
    const missingTotal = Object.values(dataset.missing_value_counts || {}).reduce((a, b) => a + b, 0);
    const warningsHtml = (dataset.validation_warnings || []).length
      ? `<ul>${dataset.validation_warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul>`
      : "<p class='text-emerald'>No validation warnings detected.</p>";

    document.getElementById("audit-details").innerHTML = `
      <div class="audit-row"><span>Source CSV File</span><strong>${escapeHtml(dataset.file_name)}</strong></div>
      <div class="audit-row"><span>Total Rows Read</span><strong>${dataset.total_rows.toLocaleString()}</strong></div>
      <div class="audit-row"><span>Valid Reviews Preserved</span><strong>${dataset.valid_reviews.toLocaleString()}</strong></div>
      <div class="audit-row"><span>Total Missing Values</span><strong>${missingTotal}</strong></div>
      <div class="audit-row"><span>Duplicate review_id Rows</span><strong>${dataset.duplicate_review_id_count}</strong></div>
      <div class="audit-row"><span>Duplicate Review Texts Flagged</span><strong>${dataset.duplicate_text_count}</strong></div>
      <div class="audit-row"><span>Approved Responses Ready</span><strong>${analysis_summary.approval_counts.total_approved}</strong></div>
      <div class="audit-row"><span>Failed Processing Items</span><strong>${analysis_summary.failed_reviews}</strong></div>
      <div>
        <strong>Validation Notes</strong>
        ${warningsHtml}
      </div>
    `;
  }

  // --- Modal ---
  function openReviewModal(reviewId) {
    const r = (state.dashboard?.reviews || []).find((item) => item.review_id === reviewId);
    if (!r) return;
    state.modalReviewId = reviewId;
    document.getElementById("modal-review-id").textContent = `${r.review_id} · ${r.date} · ${r.rating_review} ★`;
    document.getElementById("modal-title").textContent = r.title_review || "Customer Review";
    document.getElementById("modal-jump-approval").style.display = r.ai_draft_response ? "inline-flex" : "none";

    document.getElementById("modal-body").innerHTML = `
      <div>
        <span class="box-label">Full Customer Review</span>
        <p>${escapeHtml(r.review_full || r.prepared_text)}</p>
      </div>
      <div>
        <span class="box-label">AI Theme &amp; Sentiment Analysis</span>
        <p>
          <strong>Primary Theme:</strong> ${escapeHtml(r.primary_theme || "Not analysed")}<br/>
          <strong>Secondary Themes:</strong> ${escapeHtml((r.secondary_themes || []).join(", ") || "None")}<br/>
          <strong>Sentiment:</strong> ${escapeHtml(r.sentiment || "—")}<br/>
          <strong>Key Point:</strong> ${escapeHtml(r.key_point || "—")}<br/>
          <strong>Explanation:</strong> ${escapeHtml(r.explanation || "—")}
        </p>
      </div>
      ${
        r.ai_draft_response
          ? `<div>
              <span class="box-label">${escapeHtml(r.ai_draft_label)} (${escapeHtml(r.approval_status)})</span>
              <p>${escapeHtml(r.final_response || r.ai_draft_response)}</p>
             </div>`
          : ""
      }
    `;
    document.getElementById("review-modal").classList.remove("hidden");
  }

  function closeReviewModal() {
    document.getElementById("review-modal").classList.add("hidden");
  }

  // --- Background Analysis Trigger & Polling ---
  function updateSelectionInputs() {
    const mode = document.getElementById("input-selection-mode").value;
    document.getElementById("wrap-custom-limit").classList.toggle("hidden", mode !== "first_n" && mode !== "last_n");
    document.getElementById("wrap-custom-range").classList.toggle("hidden", mode !== "range");
  }

  async function startAnalysis() {
    const mode = document.getElementById("input-selection-mode").value;
    const customLimit = Number(document.getElementById("input-custom-limit").value);
    const startIdx = Number(document.getElementById("input-range-start").value);
    const endIdx = Number(document.getElementById("input-range-end").value);
    const batchSize = Number(document.getElementById("input-batch-size").value) || 5;
    const stage = document.getElementById("input-stage").value;

    const payload = {
      selection_mode: mode,
      batch_size: batchSize,
      stage,
      force_reprocess: false,
    };

    if (mode === "first_n" || mode === "last_n") {
      if (!customLimit || customLimit < 1) {
        showToast("Enter a valid positive review count.", "error");
        return;
      }
      payload.limit = customLimit;
    } else if (mode === "range") {
      if (!startIdx || !endIdx || startIdx < 1 || startIdx > endIdx) {
        showToast("Enter a valid row range (From must be <= To).", "error");
        return;
      }
      payload.start_index = startIdx;
      payload.end_index = endIdx;
    }

    const btn = document.getElementById("btn-run-analysis");
    btn.disabled = true;
    showGlobalAlert("", "info");

    try {
      const res = await apiJson(`/api/datasets/${state.activeDatasetId}/analyze`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast(res.message, "info");
      updateProgressUI(res.progress);
      startProgressPolling();
    } catch (err) {
      btn.disabled = false;
      showGlobalAlert(err.message, "error");
      showToast(err.message, "error");
    }
  }

  function updateProgressUI(progress) {
    const panel = document.getElementById("progress-panel");
    const runBtn = document.getElementById("btn-run-analysis");
    if (!progress || (progress.phase === "idle" && !progress.is_running)) {
      panel.classList.add("hidden");
      runBtn.disabled = false;
      return;
    }

    panel.classList.remove("hidden");
    runBtn.disabled = Boolean(progress.is_running);

    const pct =
      progress.batches_total > 0
        ? Math.min(100, Math.round((progress.batches_completed / progress.batches_total) * 100))
        : progress.phase === "completed"
        ? 100
        : 5;

    document.getElementById("progress-fill").style.width = `${pct}%`;
    document.getElementById("progress-message").textContent = progress.message || progress.phase;
    const elapsed = progress.elapsed_seconds !== null ? ` · ${progress.elapsed_seconds}s` : "";
    document.getElementById("progress-meta").textContent =
      `${progress.batches_completed} / ${progress.batches_total} batches${elapsed}`;

    if (progress.last_error) {
      showGlobalAlert(progress.last_error, "error");
    }
  }

  function startProgressPolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = setInterval(async () => {
      try {
        const prog = await apiJson(`/api/datasets/${state.activeDatasetId}/progress`);
        updateProgressUI(prog);
        if (!prog.is_running) {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          await loadDashboard(state.activeDatasetId);
          await loadDatasetsMeta();
          if (prog.phase === "completed") {
            showToast(prog.message, "success");
          }
        }
      } catch (err) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
      }
    }, 1500);
  }

  // --- Event Listeners ---
  async function resetDatasetAnalysis() {
    const dsName = state.dashboard?.dataset?.display_name || state.activeDatasetId;
    if (!window.confirm(`Clear saved AI themes, drafts, and approvals for "${dsName}"? (Your original CSV file will not be modified.)`)) {
      return;
    }
    try {
      await apiJson(`/api/datasets/${state.activeDatasetId}/state`, { method: "DELETE" });
      showToast(`Cleared saved analysis for ${dsName}.`, "success");
      await loadDashboard(state.activeDatasetId);
      await loadDatasetsMeta();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function clearSelectionScope() {
    try {
      await apiJson(`/api/datasets/${state.activeDatasetId}/scope/all`, { method: "POST" });
      document.getElementById("input-selection-mode").value = "all";
      updateSelectionInputs();
      await loadDashboard(state.activeDatasetId);
      showToast("Showing all reviews in dataset.", "info");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function bindEvents() {
    document.getElementById("btn-verify-groq").addEventListener("click", verifyGroq);
    document.getElementById("input-selection-mode").addEventListener("change", updateSelectionInputs);
    document.getElementById("btn-run-analysis").addEventListener("click", startAnalysis);
    document.getElementById("btn-reset-analysis").addEventListener("click", resetDatasetAnalysis);
    document.getElementById("btn-clear-scope").addEventListener("click", clearSelectionScope);

    // Tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tabName = btn.getAttribute("data-tab");
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById(`tab-${tabName}`).classList.add("active");
      });
    });

    // Explorer filters
    ["explorer-search", "filter-rating", "filter-theme", "filter-sentiment", "filter-approval"].forEach(
      (id) => {
        document.getElementById(id).addEventListener("input", () => {
          state.explorerPage = 1;
          renderExplorer();
        });
        document.getElementById(id).addEventListener("change", () => {
          state.explorerPage = 1;
          renderExplorer();
        });
      }
    );

    document.getElementById("explorer-prev").addEventListener("click", () => {
      if (state.explorerPage > 1) {
        state.explorerPage -= 1;
        renderExplorer();
      }
    });
    document.getElementById("explorer-next").addEventListener("click", () => {
      state.explorerPage += 1;
      renderExplorer();
    });

    // Approval queue filters
    document.querySelectorAll("[data-approval-filter]").forEach((pill) => {
      pill.addEventListener("click", () => {
        document.querySelectorAll("[data-approval-filter]").forEach((p) => p.classList.remove("active"));
        pill.classList.add("active");
        state.approvalFilter = pill.getAttribute("data-approval-filter");
        state.approvalPage = 1;
        renderApprovalQueue();
      });
    });

    document.getElementById("approval-search").addEventListener("input", () => {
      state.approvalPage = 1;
      renderApprovalQueue();
    });
    document.getElementById("approval-prev").addEventListener("click", () => {
      if (state.approvalPage > 1) {
        state.approvalPage -= 1;
        renderApprovalQueue();
      }
    });
    document.getElementById("approval-next").addEventListener("click", () => {
      state.approvalPage += 1;
      renderApprovalQueue();
    });

    // Exports
    document.querySelectorAll("[data-export]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const type = btn.getAttribute("data-export");
        window.location.href = `/api/datasets/${state.activeDatasetId}/export/${type}`;
      });
    });

    // Modal
    document.getElementById("modal-close").addEventListener("click", closeReviewModal);
    document.getElementById("modal-done").addEventListener("click", closeReviewModal);
    document.getElementById("modal-backdrop").addEventListener("click", closeReviewModal);
    document.getElementById("modal-jump-approval").addEventListener("click", () => {
      const rid = state.modalReviewId;
      closeReviewModal();
      document.querySelector('[data-tab="responses"]').click();
      document.getElementById("approval-search").value = rid || "";
      state.approvalFilter = "all";
      document.querySelectorAll("[data-approval-filter]").forEach((p) =>
        p.classList.toggle("active", p.getAttribute("data-approval-filter") === "all")
      );
      state.approvalPage = 1;
      renderApprovalQueue();
    });
  }

  async function init() {
    bindEvents();
    await loadHealth();
    await loadDatasetsMeta();
    await loadDashboard(state.activeDatasetId);
  }

  init();
})();
