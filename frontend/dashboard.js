/* ============================================================================
   OptiQC Enterprise Analytics Dashboard
   Live KPIs, SVG trends, click-to-filter bars, activity heatmap,
   full enterprise table (sort/filter/search/resize/expand/bulk export/pages)
   ============================================================================ */

(function () {
  "use strict";

  const UI = window.OptiQC;
  UI.initShell({ activePage: "dashboard", breadcrumb: "Analytics dashboard" });

  // Hydrate static icon slots cleanly from shared SVG library
  document.querySelectorAll("[data-icon]").forEach((el) => {
    const key = el.dataset.icon;
    if (UI.ICONS[key]) el.innerHTML = UI.ICONS[key];
  });
  document.getElementById("searchIconWrap").innerHTML = UI.ICONS.search;
  document.getElementById("exportCsvBtn").innerHTML = `${UI.ICONS.download}<span>Export CSV</span>`;
  document.getElementById("exportPdfBtn").innerHTML = `${UI.ICONS.download}<span>Export PDF</span>`;

  const statusPill = document.getElementById("globalStatusPill");
  const statusText = document.getElementById("globalStatusText");
  const dashErrorWrap = document.getElementById("dashErrorWrap");

  const tableSearch = document.getElementById("tableSearch");
  const filterChips = Array.from(document.querySelectorAll("#filterChips .chip"));
  const pageSizeSelect = document.getElementById("pageSizeSelect");
  const tableBody = document.getElementById("auditTableBody");
  const tableCountBadge = document.getElementById("tableCountBadge");
  const pageInfo = document.getElementById("pageInfo");
  const prevPageBtn = document.getElementById("prevPageBtn");
  const nextPageBtn = document.getElementById("nextPageBtn");
  const selectAllCheckbox = document.getElementById("selectAllCheckbox");
  const bulkBar = document.getElementById("bulkBar");
  const selectedCountEl = document.getElementById("selectedCount");
  const clearSelectionBtn = document.getElementById("clearSelectionBtn");
  const exportSelectedBtn = document.getElementById("exportSelectedBtn");

  let allRows = [];
  let activeFilter = "all";
  let searchQuery = "";
  let sortKey = "timestamp";
  let sortDir = "desc";
  let currentPage = 1;
  let pageSize = 25;
  const expandedIds = new Set();
  const selectedIds = new Set();

  /* ---- KPIs & Charts ---- */
  function renderStats(stats) {
    UI.animateNumber(document.getElementById("statTotal"), stats.total_inspected);
    UI.animateNumber(document.getElementById("statPass"), stats.pass_count);
    UI.animateNumber(document.getElementById("statFail"), stats.fail_count);
    UI.animateNumber(document.getElementById("statRate"), stats.defect_rate, { suffix: "%", decimals: 1 });

    const passShare = stats.total_inspected > 0
      ? `${((stats.pass_count / stats.total_inspected) * 100).toFixed(1)}% pass rate`
      : "No records yet";
    document.getElementById("statPassShare").textContent = passShare;

    document.getElementById("statTopObject").textContent = stats.most_common_object
      ? stats.most_common_object.replace(/_/g, " ")
      : "None";

    const avgEl = document.getElementById("statAvgConf");
    if (stats.avg_confidence != null) {
      UI.animateNumber(avgEl, stats.avg_confidence, { suffix: "%", decimals: 1 });
    } else {
      avgEl.textContent = "—";
    }
    document.getElementById("statCommonMeta").textContent = stats.most_common_defect
      ? `Top: ${stats.most_common_defect.replace(/_/g, " ").replace(/-/g, " ")}`
      : "No defects yet";

    renderSeverity(stats.severity_distribution);
    renderDistribution("objectChart", stats.object_distribution, "pass", "No products logged yet.");
    renderDistribution("defectChart", stats.defect_distribution, "accent", "No defects logged yet.");
  }

  function renderSeverity(sev) {
    const el = document.getElementById("severityChart");
    const levels = [
      { key: "MINOR", cls: "accent" },
      { key: "MAJOR", cls: "warn" },
      { key: "CRITICAL", cls: "fail" },
    ];
    const max = Math.max(...levels.map((l) => (sev && sev[l.key]) || 0), 1);
    el.innerHTML = levels
      .map((l) => {
        const val = (sev && sev[l.key]) || 0;
        return `
          <div class="bar-row" style="cursor:default">
            <span class="bar-row-label">${l.key}</span>
            <span class="bar-track"><span class="bar-fill ${l.cls}" style="width:${(val / max) * 100}%"></span></span>
            <span class="bar-row-value">${val}</span>
          </div>`;
      })
      .join("");
  }

  function renderDistribution(targetId, dist, colorCls, emptyText) {
    const el = document.getElementById(targetId);
    const entries = Object.entries(dist || {}).sort((a, b) => b[1] - a[1]).slice(0, 8);
    if (entries.length === 0) {
      el.innerHTML = `<div class="empty-body" style="padding:18px 4px">${UI.escapeHtml(emptyText)}</div>`;
      return;
    }
    const max = entries[0][1];
    el.innerHTML = entries
      .map(
        ([name, count]) => `
        <button class="bar-row" type="button" data-search-filter="${UI.escapeHtml(name)}" title="Filter table by ${UI.escapeHtml(name)}">
          <span class="bar-row-label">${UI.formatLabel(name)}</span>
          <span class="bar-track"><span class="bar-fill ${colorCls}" style="width:${(count / max) * 100}%"></span></span>
          <span class="bar-row-value">${count}</span>
        </button>`
      )
      .join("");

    el.querySelectorAll("[data-search-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        searchQuery = btn.dataset.searchFilter;
        tableSearch.value = searchQuery;
        currentPage = 1;
        renderTable();
        document.getElementById("auditTable").scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
  }

  function renderTrend(buckets) {
    const wrap = document.getElementById("trendChartWrap");
    if (!buckets || buckets.length < 2) {
      wrap.innerHTML = UI.renderEmptyState({
        icon: "activity",
        title: "Not enough trend points yet",
        body: "Run a few inspections across time windows to populate the pass/fail trend chart.",
        actionHtml: `<a class="btn btn-primary btn-sm" href="/">Start inspecting</a>`,
      });
      return;
    }

    const w = 640;
    const h = 190;
    const padL = 32;
    const padR = 16;
    const padT = 14;
    const padB = 26;
    const pw = w - padL - padR;
    const ph = h - padT - padB;
    const maxY = Math.max(...buckets.map((b) => Math.max(b.pass, b.fail)), 1);
    const stepX = pw / (buckets.length - 1);

    const xAt = (i) => padL + i * stepX;
    const yAt = (v) => padT + ph - (v / maxY) * ph;

    const line = (key) => buckets.map((b, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(b[key]).toFixed(1)}`).join(" ");
    const area = (key) => `${line(key)} L${xAt(buckets.length - 1).toFixed(1)},${(padT + ph).toFixed(1)} L${xAt(0).toFixed(1)},${(padT + ph).toFixed(1)} Z`;

    const gridLines = [0, 0.5, 1]
      .map((f) => {
        const y = padT + ph - f * ph;
        const val = Math.round(f * maxY);
        return `
          <line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="var(--border-subtle)" stroke-dasharray="3 3" />
          <text x="${padL - 6}" y="${y + 4}" text-anchor="end" font-size="10" fill="var(--text-muted)" font-family="var(--font-mono)">${val}</text>
        `;
      })
      .join("");

    const dots = (key, color) =>
      buckets
        .map(
          (b, i) => `<circle cx="${xAt(i).toFixed(1)}" cy="${yAt(b[key]).toFixed(1)}" r="3.5" fill="${color}" stroke="var(--surface)" stroke-width="1.8"><title>${b.time} UTC · ${key.toUpperCase()}: ${b[key]}</title></circle>`
        )
        .join("");

    const xTicks = [0, Math.floor((buckets.length - 1) / 2), buckets.length - 1]
      .filter((v, idx, arr) => arr.indexOf(v) === idx)
      .map(
        (i) => `<text x="${xAt(i).toFixed(1)}" y="${h - 6}" text-anchor="${i === 0 ? "start" : i === buckets.length - 1 ? "end" : "middle"}" font-size="10" fill="var(--text-muted)" font-family="var(--font-mono)">${buckets[i].time}</text>`
      )
      .join("");

    wrap.innerHTML = `
      <svg class="trend-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="Pass and fail trend chart">
        ${gridLines}
        <path d="${area("pass")}" fill="var(--pass-soft)" />
        <path d="${area("fail")}" fill="var(--fail-soft)" />
        <path d="${line("pass")}" fill="none" stroke="var(--pass)" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" />
        <path d="${line("fail")}" fill="none" stroke="var(--fail)" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" />
        ${dots("pass", "var(--pass)")}
        ${dots("fail", "var(--fail)")}
        ${xTicks}
      </svg>
    `;
  }

  function renderHeatmap(rows) {
    const wrap = document.getElementById("heatmapWrap");
    if (!rows.length) {
      wrap.innerHTML = `<div class="empty-body" style="padding:18px 4px">No timestamped inspections yet to render activity density.</div>`;
      return;
    }
    const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    const matrix = Array.from({ length: 7 }, () => Array(24).fill(0));
    let maxVal = 0;

    rows.forEach((r) => {
      const d = new Date(r.timestamp);
      if (Number.isNaN(d.getTime())) return;
      const count = (matrix[d.getDay()][d.getHours()] += 1);
      if (count > maxVal) maxVal = count;
    });

    const cells = [];
    // Hour axis header
    cells.push(`<span></span>`);
    for (let h = 0; h < 24; h += 1) {
      cells.push(`<span class="hm-label" style="text-align:center">${h % 3 === 0 ? `${String(h).padStart(2, "0")}` : ""}</span>`);
    }

    for (let d = 0; d < 7; d += 1) {
      cells.push(`<span class="hm-label">${days[d]}</span>`);
      for (let h = 0; h < 24; h += 1) {
        const count = matrix[d][h];
        const ratio = maxVal > 0 ? count / maxVal : 0;
        const level = count === 0 ? 0 : ratio <= 0.25 ? 1 : ratio <= 0.5 ? 2 : ratio <= 0.75 ? 3 : 4;
        cells.push(`<span class="hm-cell" data-level="${level}" title="${days[d]} ${String(h).padStart(2, "0")}:00 — ${count} inspection(s)"></span>`);
      }
    }

    wrap.innerHTML = `<div class="heatmap-grid" role="img" aria-label="Inspection activity heatmap by day and hour">${cells.join("")}</div>`;
  }

  function renderWarehouseHealth(health) {
    const el = document.getElementById("warehouseOverview");
    statusPill.classList.remove("offline");
    statusPill.classList.add("online");
    statusText.textContent = "SYSTEM ONLINE";

    el.innerHTML = `
      <div class="model-tile">
        <div class="model-tile-head"><span class="model-tile-name">LINE-01 / PHONE-CAM</span><span class="badge badge-pass">ACTIVE</span></div>
        <span class="model-tile-meta">HTTPS · WebSocket live sync</span>
      </div>
      <div class="model-tile">
        <div class="model-tile-head"><span class="model-tile-name">Product model</span><span class="badge ${health.object_model_loaded ? "badge-pass" : "badge-fail"}">${health.object_model_loaded ? "ONLINE" : "MISSING"}</span></div>
        <span class="model-tile-meta">${UI.escapeHtml(health.object_model_name || "N/A")} · ${health.object_classes_count} classes</span>
      </div>
      <div class="model-tile">
        <div class="model-tile-head"><span class="model-tile-name">Rust / corrosion</span><span class="badge ${health.rust_model_loaded ? "badge-pass" : "badge-fail"}">${health.rust_model_loaded ? "ONLINE" : "MISSING"}</span></div>
        <span class="model-tile-meta">rust_corrosion.pt · seg</span>
      </div>
      <div class="model-tile">
        <div class="model-tile-head"><span class="model-tile-name">Steel defects</span><span class="badge badge-pass">ONLINE</span></div>
        <span class="model-tile-meta">best.pt · NEU-DET (${(health.classes || []).length} cls)</span>
      </div>
    `;
  }

  /* ---- Enterprise Table ---- */
  function getFilteredSortedRows() {
    const q = searchQuery.trim().toLowerCase();
    const filtered = allRows.filter((r) => {
      if (activeFilter === "pass" && r.status !== "PASS") return false;
      if (activeFilter === "fail" && r.status !== "FAIL") return false;
      if (["combined", "objects", "rust", "defects"].includes(activeFilter) && (r.mode || "defects") !== activeFilter) {
        return false;
      }
      if (!q) return true;
      const haystack = [r.sku, r.mode, r.status, r.disposition, r.primary_object, r.primary_defect, r.severity]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });

    filtered.sort((a, b) => {
      let va = a[sortKey];
      let vb = b[sortKey];
      if (sortKey === "primary_confidence") {
        va = va == null ? -1 : Number(va);
        vb = vb == null ? -1 : Number(vb);
      } else {
        va = String(va || "").toLowerCase();
        vb = String(vb || "").toLowerCase();
      }
      if (va < vb) return sortDir === "asc" ? -1 : 1;
      if (va > vb) return sortDir === "asc" ? 1 : -1;
      return 0;
    });
    return filtered;
  }

  function updateBulkBar() {
    const n = selectedIds.size;
    selectedCountEl.textContent = String(n);
    bulkBar.classList.toggle("visible", n > 0);
  }

  function renderTable() {
    const rows = getFilteredSortedRows();
    tableCountBadge.textContent = `${rows.length} row${rows.length === 1 ? "" : "s"}`;

    const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
    if (currentPage > totalPages) currentPage = totalPages;
    const startIdx = (currentPage - 1) * pageSize;
    const slice = rows.slice(startIdx, startIdx + pageSize);

    pageInfo.textContent = rows.length
      ? `Showing ${startIdx + 1}–${Math.min(startIdx + pageSize, rows.length)} of ${rows.length}`
      : "No matching records";
    prevPageBtn.disabled = currentPage <= 1;
    nextPageBtn.disabled = currentPage >= totalPages;

    if (slice.length === 0) {
      tableBody.innerHTML = `
        <tr><td colspan="10">
          ${UI.renderEmptyState({
            icon: "search",
            title: allRows.length === 0 ? "No inspections logged yet" : "No rows match your filters",
            body: allRows.length === 0
              ? "Run your first product or surface inspection from the station to populate the audit log."
              : "Try clearing the search query or selecting a different filter chip.",
            actionHtml: allRows.length === 0 ? `<a class="btn btn-primary btn-sm" href="/">Open inspection station</a>` : "",
          })}
        </td></tr>
      `;
      selectAllCheckbox.checked = false;
      updateBulkBar();
      return;
    }

    const html = [];
    slice.forEach((r) => {
      const checked = selectedIds.has(r.id);
      const expanded = expandedIds.has(r.id);
      const conf = r.primary_confidence != null ? `${r.primary_confidence.toFixed(1)}%` : "—";
      html.push(`
        <tr data-row-id="${r.id}">
          <td><input type="checkbox" class="row-check" data-id="${r.id}" ${checked ? "checked" : ""} aria-label="Select inspection ${r.id}" /></td>
          <td><button class="icon-btn expand-btn" type="button" data-id="${r.id}" aria-expanded="${expanded}" aria-label="Toggle details for row ${r.id}" style="width:28px;height:28px;border:none">${UI.ICONS.chevronDown}</button></td>
          <td class="mono" style="font-size:0.74rem;color:var(--text-secondary)">${UI.escapeHtml(UI.formatDateTime(r.timestamp))}</td>
          <td><span class="badge badge-neutral">${UI.escapeHtml((r.mode || "defects").toUpperCase())}</span></td>
          <td class="mono" style="font-size:0.76rem">${r.sku ? UI.escapeHtml(r.sku) : "—"}</td>
          <td><span class="badge ${r.status === "PASS" ? "badge-pass" : "badge-fail"}">${UI.escapeHtml(r.status)}</span></td>
          <td>${UI.dispositionBadge(r.disposition) || "—"}</td>
          <td style="text-transform:capitalize">${r.primary_object ? UI.formatLabel(r.primary_object) : "—"}</td>
          <td style="text-transform:capitalize">${r.primary_defect ? UI.formatLabel(r.primary_defect) : "—"}</td>
          <td class="mono" style="color:var(--accent);font-weight:600">${conf}</td>
        </tr>
      `);

      if (expanded) {
        html.push(`
          <tr class="detail-row">
            <td colspan="10">
              <div class="detail-grid">
                <div><div class="detail-label">Record ID</div><div class="mono">#${r.id}</div></div>
                <div><div class="detail-label">Timestamp (UTC)</div><div class="mono">${UI.escapeHtml(r.timestamp)}</div></div>
                <div><div class="detail-label">SKU / LPN</div><div class="mono">${r.sku ? UI.escapeHtml(r.sku) : "Not assigned"}</div></div>
                <div><div class="detail-label">Severity</div><div>${UI.severityBadge(r.severity, "NONE")}</div></div>
                <div><div class="detail-label">Objects detected</div><div class="mono">${r.objects_found || 0}</div></div>
                <div><div class="detail-label">Defects detected</div><div class="mono">${r.defects_found || 0}</div></div>
              </div>
            </td>
          </tr>
        `);
      }
    });

    tableBody.innerHTML = html.join("");

    // Bind row interactions
    tableBody.querySelectorAll(".row-check").forEach((cb) => {
      cb.addEventListener("change", () => {
        const id = Number(cb.dataset.id);
        if (cb.checked) selectedIds.add(id);
        else selectedIds.delete(id);
        updateBulkBar();
      });
    });

    tableBody.querySelectorAll(".expand-btn").forEach((btn) => {
      btn.style.transform = btn.getAttribute("aria-expanded") === "true" ? "rotate(180deg)" : "";
      btn.addEventListener("click", () => {
        const id = Number(btn.dataset.id);
        if (expandedIds.has(id)) expandedIds.delete(id);
        else expandedIds.add(id);
        renderTable();
      });
    });

    selectAllCheckbox.checked = slice.length > 0 && slice.every((r) => selectedIds.has(r.id));
    updateBulkBar();
  }

  /* ---- Column Resizing ---- */
  function initColumnResizing() {
    document.querySelectorAll(".col-resizer").forEach((handle) => {
      handle.addEventListener("mousedown", (e) => {
        e.stopPropagation();
        const th = handle.parentElement;
        const startX = e.clientX;
        const startW = th.offsetWidth;
        const onMove = (ev) => {
          const nextW = Math.max(60, startW + (ev.clientX - startX));
          th.style.width = `${nextW}px`;
        };
        const onUp = () => {
          document.removeEventListener("mousemove", onMove);
          document.removeEventListener("mouseup", onUp);
        };
        document.addEventListener("mousemove", onMove);
        document.addEventListener("mouseup", onUp);
      });
    });
  }

  /* ---- Bulk Export Selected CSV ---- */
  function exportSelectedCsv() {
    const chosen = allRows.filter((r) => selectedIds.has(r.id));
    if (!chosen.length) return;
    const headers = ["ID", "Timestamp (UTC)", "Mode", "SKU / LPN", "Status", "Disposition", "Severity", "Objects", "Primary Object", "Defects", "Primary Defect", "Confidence (%)"];
    const csvLines = [headers.join(",")];
    chosen.forEach((r) => {
      const vals = [
        r.id,
        r.timestamp,
        r.mode || "defects",
        r.sku || "",
        r.status,
        r.disposition || "",
        r.severity || "",
        r.objects_found || 0,
        r.primary_object || "",
        r.defects_found || 0,
        r.primary_defect || "",
        r.primary_confidence ?? "",
      ].map((v) => `"${String(v).replace(/"/g, '""')}"`);
      csvLines.push(vals.join(","));
    });

    const blob = new Blob([csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `inspections_selected_${chosen.length}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    UI.toast(`Exported ${chosen.length} selected row(s)`, "success");
  }

  /* ---- Event Bindings ---- */
  tableSearch.addEventListener("input", () => {
    searchQuery = tableSearch.value;
    currentPage = 1;
    renderTable();
  });

  filterChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      filterChips.forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      activeFilter = chip.dataset.filter;
      currentPage = 1;
      renderTable();
    });
  });

  document.querySelectorAll("#auditTable thead th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (sortKey === key) sortDir = sortDir === "asc" ? "desc" : "asc";
      else {
        sortKey = key;
        sortDir = key === "timestamp" || key === "primary_confidence" ? "desc" : "asc";
      }
      renderTable();
    });
  });

  pageSizeSelect.addEventListener("change", () => {
    pageSize = Number(pageSizeSelect.value);
    currentPage = 1;
    renderTable();
  });

  prevPageBtn.addEventListener("click", () => {
    if (currentPage > 1) {
      currentPage -= 1;
      renderTable();
    }
  });

  nextPageBtn.addEventListener("click", () => {
    currentPage += 1;
    renderTable();
  });

  selectAllCheckbox.addEventListener("change", () => {
    const rows = getFilteredSortedRows();
    const startIdx = (currentPage - 1) * pageSize;
    const slice = rows.slice(startIdx, startIdx + pageSize);
    slice.forEach((r) => {
      if (selectAllCheckbox.checked) selectedIds.add(r.id);
      else selectedIds.delete(r.id);
    });
    renderTable();
  });

  clearSelectionBtn.addEventListener("click", () => {
    selectedIds.clear();
    renderTable();
  });

  exportSelectedBtn.addEventListener("click", exportSelectedCsv);

  document.getElementById("exportCsvBtn").addEventListener("click", () => {
    UI.toast("Preparing CSV export...", "success", 1800);
  });
  document.getElementById("exportPdfBtn").addEventListener("click", () => {
    UI.toast("Generating PDF report...", "success", 1800);
  });

  // Keyboard shortcuts: "/" focuses search, Esc clears expanded rows
  document.addEventListener("keydown", (e) => {
    const tag = (e.target && e.target.tagName) || "";
    const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    if (!typing && e.key === "/") {
      e.preventDefault();
      tableSearch.focus();
    } else if (e.key === "Escape" && expandedIds.size > 0) {
      expandedIds.clear();
      renderTable();
    }
  });

  async function refresh() {
    try {
      const [statsRes, histRes, trendRes, healthRes] = await Promise.all([
        fetch("/stats"),
        fetch("/history?limit=500"),
        fetch("/trend"),
        fetch("/health"),
      ]);
      if (!statsRes.ok || !histRes.ok || !trendRes.ok || !healthRes.ok) {
        throw new Error("API error");
      }
      const [stats, history, trend, health] = await Promise.all([
        statsRes.json(),
        histRes.json(),
        trendRes.json(),
        healthRes.json(),
      ]);

      dashErrorWrap.hidden = true;
      allRows = history.inspections || [];

      renderStats(stats);
      renderTrend(trend.buckets || []);
      renderHeatmap(allRows);
      renderWarehouseHealth(health);
      renderTable();
    } catch {
      statusPill.classList.remove("online");
      statusPill.classList.add("offline");
      statusText.textContent = "OFFLINE";
      dashErrorWrap.hidden = false;
      dashErrorWrap.innerHTML = UI.renderErrorCallout({
        title: "Dashboard sync interrupted",
        why: "Could not refresh live analytics from the inspection backend.",
        fix: "Confirm the server is running and reload this page; retrying automatically in 6 seconds.",
      });
    }
  }

  initColumnResizing();
  refresh();
  setInterval(refresh, 6000);
})();
