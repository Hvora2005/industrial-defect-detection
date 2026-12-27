(function () {
  "use strict";
  const UI = window.OptiQC;
  UI.initShell({ activePage: "steel", breadcrumb: "Steel inspection" });

  const statusPill = document.getElementById("globalStatusPill");
  const statusText = document.getElementById("globalStatusText");
  const steelTypeChart = document.getElementById("steelTypeChart");
  const steelTimeline = document.getElementById("steelTimeline");
  const steelBody = document.getElementById("steelBody");
  const steelSearch = document.getElementById("steelSearch");

  async function loadAll() {
    try {
      const q = steelSearch.value.trim();
      const [aRes, listRes] = await Promise.all([
        fetch("/api/v1/steel/analytics"),
        q ? fetch(`/api/v1/steel/search?q=${encodeURIComponent(q)}`) : fetch("/api/v1/steel?limit=100"),
      ]);
      const a = await aRes.json();
      const listData = await listRes.json();
      const rows = listData.steel_products || listData.results || [];

      statusPill.classList.remove("offline");
      statusPill.classList.add("online");
      statusText.textContent = "STEEL MODULE LIVE";

      UI.animateNumber(document.getElementById("sTotal"), a.steel_count);
      UI.animateNumber(document.getElementById("sActive"), a.active_steel_items);
      UI.animateNumber(document.getElementById("sDone"), a.completed_inspection);
      UI.animateNumber(document.getElementById("sPending"), a.pending_inspection);

      const entries = Object.entries(a.steel_type_distribution || {}).sort((x, y) => y[1] - x[1]);
      if (entries.length) {
        const max = entries[0][1];
        steelTypeChart.innerHTML = entries.map(([name, val]) => `
          <div class="bar-row" style="cursor:default">
            <span class="bar-row-label">${UI.formatLabel(name)}</span>
            <span class="bar-track"><span class="bar-fill accent" style="width:${(val / max) * 100}%"></span></span>
            <span class="bar-row-value">${val}</span>
          </div>`).join("");
      } else {
        steelTypeChart.innerHTML = `<div class="empty-body" style="padding:16px 0">Upload a steel image to detect plates, coils, sheets, rods, pipes, billets, or bars.</div>`;
      }

      steelTimeline.innerHTML = rows.length
        ? rows.slice(0, 5).map((r) => `
          <div class="timeline-item">
            <span class="timeline-time">${UI.formatTime(r.timestamp)}</span>
            <span class="timeline-dot"></span>
            <div class="timeline-body"><strong class="mono">${UI.escapeHtml(r.steel_id)}</strong> · ${UI.formatLabel(r.steel_type)} <span class="badge badge-neutral">${UI.escapeHtml(r.status)}</span></div>
          </div>`).join("")
        : `<div class="empty-body" style="padding:12px 0">No steel items tracked yet.</div>`;

      steelBody.innerHTML = rows.length
        ? rows.map((r) => `
          <tr>
            <td class="mono">${UI.escapeHtml(r.steel_id)}</td>
            <td style="text-transform:capitalize">${UI.formatLabel(r.steel_type)}</td>
            <td class="mono">${r.width} × ${r.height}</td>
            <td class="mono">${r.surface_area}</td>
            <td class="mono">${r.orientation_deg}°</td>
            <td class="mono">${r.confidence.toFixed(1)}%</td>
            <td class="mono">${UI.escapeHtml(r.camera)}</td>
            <td><span class="badge badge-info">${UI.escapeHtml(r.status)}</span></td>
          </tr>`).join("")
        : `<tr><td colspan="8">${UI.renderEmptyState({ icon: "shield", title: "No steel records yet", body: "Click 'Detect steel image' above to run ROI-filtered steel shape detection and tracking." })}</td></tr>`;
    } catch {
      statusPill.classList.remove("online");
      statusPill.classList.add("offline");
      statusText.textContent = "OFFLINE";
    }
  }

  document.getElementById("steelUploadInput").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch("/api/v1/steel/detect", { method: "POST", body: fd });
    if (res.ok) {
      const data = await res.json();
      UI.toast(`Detected ${data.detected_count} steel item(s)`, "success");
      loadAll();
    } else {
      UI.toast("Steel detection failed", "error");
    }
    e.target.value = "";
  });

  steelSearch.addEventListener("input", loadAll);
  loadAll();
})();
