/* ============================================================================
   OptiQC Live Supervisor Monitor
   Real-time WebSocket mirror + live station health + production timeline
   ============================================================================ */

(function () {
  "use strict";

  const UI = window.OptiQC;
  UI.initShell({ activePage: "monitor", breadcrumb: "Live monitor" });

  const statusPill = document.getElementById("globalStatusPill");
  const statusText = document.getElementById("globalStatusText");
  const receivedCountEl = document.getElementById("receivedCount");
  const lastUpdate = document.getElementById("lastUpdate");
  const monitorCard = document.getElementById("monitorCard");
  const monitorDispBadge = document.getElementById("monitorDispBadge");
  const monitorBody = document.getElementById("monitorBody");
  const stationModels = document.getElementById("stationModels");
  const monitorTimeline = document.getElementById("monitorTimeline");

  let receivedCount = 0;
  const timelineItems = [];

  function setWsState(connected) {
    statusPill.classList.toggle("online", connected);
    statusPill.classList.toggle("live", connected);
    statusPill.classList.toggle("offline", !connected);
    statusText.textContent = connected ? "WS LIVE" : "RECONNECTING";
  }

  function renderWaiting() {
    monitorDispBadge.innerHTML = `<span class="badge badge-info">STANDBY</span>`;
    monitorBody.innerHTML = UI.renderEmptyState({
      icon: "monitor",
      title: "Waiting for incoming frame",
      body: "Open the inspection station on your phone, start the camera, and tap Capture & inspect or enable Live mode.",
      actionHtml: `<a class="btn btn-primary btn-sm" href="/">Open inspection station</a>`,
    });
    monitorTimeline.innerHTML = `<div class="empty-body" style="padding:8px 0">Stream is idle. Incoming checks will appear here automatically.</div>`;
  }

  function renderResult(data) {
    const isPass = data.status === "PASS";
    const objects = data.objects || [];
    const defects = data.defects || [];
    const warnings = (data.quality && data.quality.warnings) || [];

    monitorDispBadge.innerHTML = UI.dispositionBadge(data.disposition);

    const warnHtml = warnings.length
      ? `<div class="callout warn" style="margin-bottom:12px">${UI.ICONS.warn}<div><strong>Quality warning</strong><div>${warnings.map(UI.escapeHtml).join(" · ")}</div></div></div>`
      : "";

    const objectRows = objects
      .map(
        (o) => `
        <div class="detection-row object-row">
          <span class="detection-name">${UI.formatLabel(o.class_name)}<span class="detection-sub">product</span></span>
          <span class="detection-right">
            <span class="badge badge-info">OBJECT</span>
            <span class="detection-conf">${o.confidence.toFixed(1)}%</span>
          </span>
        </div>`
      )
      .join("");

    const defectRows = defects
      .map(
        (d) => `
        <div class="detection-row">
          <span class="detection-name">${UI.formatLabel(d.class_name)}${d.on_object ? `<span class="detection-sub">on ${UI.formatLabel(d.on_object)}</span>` : ""}</span>
          <span class="detection-right">
            ${UI.severityBadge(d.severity)}
            <span class="detection-conf">${d.confidence.toFixed(1)}%</span>
          </span>
        </div>`
      )
      .join("");

    monitorBody.innerHTML = `
      <div class="anim-crossfade">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px">
          <span class="badge ${isPass ? "badge-pass" : "badge-fail"}">${isPass ? "PASS" : "FAIL"}</span>
          <span class="badge badge-neutral">${UI.escapeHtml((data.mode || "combined").toUpperCase())}</span>
          ${data.sku ? `<span class="badge badge-neutral mono">${UI.escapeHtml(data.sku)}</span>` : ""}
          <span class="mono" style="font-size:0.74rem;color:var(--text-muted);margin-left:auto">${objects.length} obj · ${defects.length} def</span>
        </div>
        ${warnHtml}
        <div class="zoomable-wrap anim-mask-reveal">
          <img id="monitorZoomImg" src="data:image/jpeg;base64,${data.annotated_image}" alt="Live mirrored inspection frame" />
        </div>
        ${data.note ? `<p class="field-hint" style="margin:10px 2px 0">${UI.escapeHtml(data.note)}</p>` : ""}
        ${objects.length > 0 || defects.length > 0 ? `<div class="detection-list">${objectRows}${defectRows}</div>` : ""}
      </div>
    `;

    const img = document.getElementById("monitorZoomImg");
    if (img) img.addEventListener("click", () => img.classList.toggle("zoomed"));

    receivedCount += 1;
    UI.animateNumber(receivedCountEl, receivedCount);
    const nowLabel = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    lastUpdate.textContent = `Last update received at ${nowLabel}`;
    UI.pulseElement(monitorCard);

    timelineItems.unshift({ time: nowLabel, data });
    if (timelineItems.length > 8) timelineItems.pop();

    monitorTimeline.innerHTML = timelineItems
      .map(
        (entry) => `
        <div class="timeline-item anim-enter">
          <span class="timeline-time">${UI.escapeHtml(entry.time)}</span>
          <span class="timeline-dot ${entry.data.status === "PASS" ? "pass" : "fail"}"></span>
          <div class="timeline-body">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <strong>${entry.data.defects_found ? `${entry.data.defects_found} defect(s)` : entry.data.objects_found ? `${entry.data.objects_found} product(s)` : "Clear"}</strong>
              ${UI.dispositionBadge(entry.data.disposition)}
            </div>
            <div class="field-hint">${UI.escapeHtml((entry.data.mode || "").toUpperCase())}${entry.data.sku ? ` · ${UI.escapeHtml(entry.data.sku)}` : ""}</div>
          </div>
        </div>`
      )
      .join("");
  }

  async function loadStationHealth() {
    try {
      const res = await fetch("/health");
      const data = await res.json();
      stationModels.innerHTML = `
        <div class="model-tile">
          <div class="model-tile-head"><span class="model-tile-name">LINE-01 Camera</span><span class="badge badge-pass">READY</span></div>
          <span class="model-tile-meta">HTTPS · WebSocket mirror</span>
        </div>
        <div class="model-tile">
          <div class="model-tile-head"><span class="model-tile-name">Product detector</span><span class="badge ${data.object_model_loaded ? "badge-pass" : "badge-fail"}">${data.object_model_loaded ? "ONLINE" : "OFFLINE"}</span></div>
          <span class="model-tile-meta">${UI.escapeHtml(data.object_model_name || "N/A")} · ${data.object_classes_count} classes</span>
        </div>
        <div class="model-tile">
          <div class="model-tile-head"><span class="model-tile-name">Rust / corrosion</span><span class="badge ${data.rust_model_loaded ? "badge-pass" : "badge-fail"}">${data.rust_model_loaded ? "ONLINE" : "OFFLINE"}</span></div>
          <span class="model-tile-meta">rust_corrosion.pt · seg</span>
        </div>
        <div class="model-tile">
          <div class="model-tile-head"><span class="model-tile-name">Steel defects</span><span class="badge badge-pass">ONLINE</span></div>
          <span class="model-tile-meta">best.pt · ${(data.classes || []).length} classes</span>
        </div>
      `;
    } catch {
      stationModels.innerHTML = UI.renderErrorCallout({
        title: "Health check failed",
        why: "Could not read backend status.",
        fix: "Verify the FastAPI server is running.",
      });
    }
  }

  function connect() {
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${protocol}//${location.host}/ws/monitor`);
    socket.addEventListener("open", () => setWsState(true));
    socket.addEventListener("close", () => {
      setWsState(false);
      setTimeout(connect, 2000);
    });
    socket.addEventListener("error", () => setWsState(false));
    socket.addEventListener("message", (event) => {
      const data = JSON.parse(event.data);
      renderResult(data);
    });
  }

  renderWaiting();
  loadStationHealth();
  connect();
})();
