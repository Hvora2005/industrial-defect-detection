/* ============================================================================
   OptiQC Live Inspection Station Logic
   Dual/triple model switching, SKU draft autosave, validation, optimistic UI
   ============================================================================ */

(function () {
  "use strict";

  const UI = window.OptiQC;
  UI.initShell({ activePage: "inspect", breadcrumb: "Inspection station" });

  const API_BASE = window.location.origin;
  const DRAFT_KEY = "optiqc-inspect-draft";
  const LIVE_INTERVAL_MS = 2000;
  const MAX_CAPTURE_DIMENSION = 960;

  const MODE_HINTS = {
    combined: "Detects products with YOLO11m first, then inspects surface defects only inside the product box.",
    objects: "Identifies everyday products at 640px (mouse, phone, book, bottle, laptop, etc.).",
    rust: "Detects and segments rust or corrosion on metal parts with severity scoring.",
    defects: "Runs NEU-DET steel-surface defect detection across the full frame.",
  };

  const MODE_DEFAULT_CONF = {
    combined: 35,
    objects: 45,
    rust: 35,
    defects: 35,
  };

  const video = document.getElementById("video");
  const frozenFrame = document.getElementById("frozenFrame");
  const cameraPlaceholder = document.getElementById("cameraPlaceholder");
  const viewfinder = document.getElementById("viewfinder");
  const stageOverlay = document.getElementById("stageOverlay");
  const stageModeLabel = document.getElementById("stageModeLabel");
  const stageFpsLabel = document.getElementById("stageFpsLabel");
  const processingBanner = document.getElementById("processingBanner");

  const startBtn = document.getElementById("startBtn");
  const stopBtn = document.getElementById("stopBtn");
  const captureBtn = document.getElementById("captureBtn");
  const liveModeBtn = document.getElementById("liveModeBtn");
  const uploadInput = document.getElementById("uploadInput");

  const modeTabs = Array.from(document.querySelectorAll(".seg-btn"));
  const modeHint = document.getElementById("modeHint");
  const skuInput = document.getElementById("skuInput");
  const skuError = document.getElementById("skuError");
  const draftBadge = document.getElementById("draftBadge");
  const confSlider = document.getElementById("confSlider");
  const confValue = document.getElementById("confValue");

  const advancedToggle = document.getElementById("advancedToggle");
  const advancedPanel = document.getElementById("advancedPanel");
  const activeModelSummary = document.getElementById("activeModelSummary");

  const statusPill = document.getElementById("globalStatusPill");
  const statusText = document.getElementById("globalStatusText");
  const inspectionCountEl = document.getElementById("inspectionCount");
  const resultCardWrap = document.getElementById("resultCardWrap");
  const resultHeaderBadge = document.getElementById("resultHeaderBadge");
  const resultBody = document.getElementById("resultBody");
  const sessionTimeline = document.getElementById("sessionTimeline");

  const captureCanvas = document.createElement("canvas");
  let mediaStream = null;
  let liveTimer = null;
  let liveBusy = false;
  let inspectionCount = 0;
  let currentMode = "combined";
  const sessionEntries = [];

  // Populate initial button icons cleanly from shared SVG library
  startBtn.innerHTML = `${UI.ICONS.camera}<span>Start camera</span>`;
  stopBtn.innerHTML = `${UI.ICONS.stop}<span>Stop camera</span>`;
  captureBtn.innerHTML = `${UI.ICONS.capture}<span>Capture &amp; inspect</span>`;
  liveModeBtn.innerHTML = `${UI.ICONS.live}<span>Live mode: Off</span>`;
  document.getElementById("uploadLabel").innerHTML = `${UI.ICONS.upload}<span>Upload image</span>`;

  /* ---- Draft Persistence & Inline Validation ---- */
  function loadDraft() {
    try {
      const raw = localStorage.getItem(DRAFT_KEY);
      if (!raw) return;
      const d = JSON.parse(raw);
      if (d.sku) skuInput.value = d.sku;
      if (d.mode && MODE_HINTS[d.mode]) setMode(d.mode, false);
      if (d.conf && Number.isFinite(Number(d.conf))) {
        confSlider.value = d.conf;
        confValue.textContent = `${d.conf}%`;
      }
    } catch {}
  }

  function saveDraft() {
    try {
      localStorage.setItem(
        DRAFT_KEY,
        JSON.stringify({ mode: currentMode, sku: skuInput.value.trim(), conf: Number(confSlider.value) })
      );
      draftBadge.textContent = "Draft saved";
    } catch {}
  }

  function validateSku() {
    const val = skuInput.value.trim();
    if (!val) {
      skuInput.classList.remove("invalid");
      skuError.hidden = true;
      skuError.textContent = "";
      return true;
    }
    if (!/^[A-Za-z0-9\-_/.]+$/.test(val)) {
      skuInput.classList.add("invalid");
      skuError.hidden = false;
      skuError.textContent = "Use letters, numbers, hyphens, underscores, or slashes only.";
      return false;
    }
    skuInput.classList.remove("invalid");
    skuError.hidden = true;
    skuError.textContent = "";
    return true;
  }

  function setMode(mode, applyDefaultConf = true) {
    currentMode = mode;
    modeTabs.forEach((tab) => {
      const active = tab.dataset.mode === mode;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", String(active));
    });
    modeHint.textContent = MODE_HINTS[mode] || "";
    stageModeLabel.textContent = mode.toUpperCase();
    if (applyDefaultConf && MODE_DEFAULT_CONF[mode] != null) {
      confSlider.value = MODE_DEFAULT_CONF[mode];
      confValue.textContent = `${MODE_DEFAULT_CONF[mode]}%`;
    }
    saveDraft();
  }

  /* ---- Initial Empty & Skeleton States ---- */
  function renderInitialEmpty() {
    resultHeaderBadge.innerHTML = "";
    resultBody.innerHTML = UI.renderEmptyState({
      icon: "capture",
      title: "Ready to inspect",
      body: "Capture a camera frame or upload an image to view detections, severity, and WMS disposition.",
    });
    sessionTimeline.innerHTML = `<div class="empty-body" style="padding:8px 0">No captures in this session yet.</div>`;
  }

  function renderLoadingSkeleton() {
    resultHeaderBadge.innerHTML = `<span class="badge badge-info">ANALYZING</span>`;
    resultBody.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:12px" aria-busy="true" aria-label="Analyzing frame">
        <div class="skeleton skel-title"></div>
        <div class="skeleton skel-block" style="height:220px"></div>
        <div class="skeleton skel-line"></div>
        <div class="skeleton skel-line" style="width:72%"></div>
      </div>
    `;
  }

  /* ---- Camera Lifecycle ---- */
  function setCameraUi(running) {
    video.style.display = running ? "block" : "none";
    cameraPlaceholder.style.display = running ? "none" : "flex";
    viewfinder.classList.toggle("active", running);
    stageOverlay.hidden = !running;
    frozenFrame.style.display = "none";
    startBtn.disabled = running;
    stopBtn.disabled = !running;
    captureBtn.disabled = !running;
    liveModeBtn.disabled = !running;
    if (!running) stopLiveMode();
  }

  async function startCamera() {
    try {
      const preferred = {
        video: { facingMode: "environment", width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      };
      try {
        mediaStream = await navigator.mediaDevices.getUserMedia(preferred);
      } catch (err) {
        if (err.name !== "OverconstrainedError") throw err;
        mediaStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      }
      video.srcObject = mediaStream;
      setCameraUi(true);
      UI.toast("Camera connected. Ready for inspection.", "success", 2200);
    } catch (err) {
      let why = "Browser could not open a video device.";
      let fix = "Close other apps using the camera and try again.";
      if (err.name === "NotAllowedError") {
        why = "Camera permission was blocked by your browser.";
        fix = "Enable camera permission in site settings and reload.";
      } else if (err.name === "NotFoundError") {
        why = "No camera hardware was found on this device.";
        fix = "Connect a camera or use Upload image instead.";
      } else if (location.protocol !== "https:" && location.hostname !== "localhost") {
        why = "Mobile browsers require HTTPS for camera access over Wi-Fi.";
        fix = "Open this station using the https:// URL printed by the server.";
      }
      resultBody.innerHTML = UI.renderErrorCallout({ title: "Camera unavailable", why, fix });
      UI.toast("Could not start camera", "error");
    }
  }

  function stopCamera() {
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    setCameraUi(false);
  }

  function startLiveMode() {
    liveModeBtn.classList.add("btn-active");
    liveModeBtn.innerHTML = `${UI.ICONS.live}<span>Live mode: On</span>`;
    stageFpsLabel.textContent = "LIVE · 2s";
    liveTimer = setInterval(async () => {
      if (liveBusy || !mediaStream) return;
      liveBusy = true;
      try {
        const blob = await captureFrameAsBlob();
        await runInspection(blob, "/detect", true);
      } finally {
        liveBusy = false;
      }
    }, LIVE_INTERVAL_MS);
  }

  function stopLiveMode() {
    if (liveTimer) {
      clearInterval(liveTimer);
      liveTimer = null;
    }
    liveBusy = false;
    liveModeBtn.classList.remove("btn-active");
    liveModeBtn.innerHTML = `${UI.ICONS.live}<span>Live mode: Off</span>`;
    stageFpsLabel.textContent = "LAN";
  }

  function toggleLiveMode() {
    if (liveTimer) stopLiveMode();
    else startLiveMode();
  }

  function captureFrameAsBlob() {
    const vw = video.videoWidth || 640;
    const vh = video.videoHeight || 480;
    const scale = Math.min(1, MAX_CAPTURE_DIMENSION / Math.max(vw, vh));
    captureCanvas.width = Math.round(vw * scale);
    captureCanvas.height = Math.round(vh * scale);
    captureCanvas.getContext("2d").drawImage(video, 0, 0, captureCanvas.width, captureCanvas.height);
    return new Promise((resolve) => captureCanvas.toBlob((blob) => resolve(blob), "image/jpeg", 0.85));
  }

  async function captureAndInspect() {
    if (!validateSku()) {
      skuInput.focus();
      return;
    }
    processingBanner.classList.add("active");
    captureBtn.disabled = true;
    renderLoadingSkeleton();
    try {
      const blob = await captureFrameAsBlob();
      await runInspection(blob, "/detect", false);
    } finally {
      processingBanner.classList.remove("active");
      captureBtn.disabled = !mediaStream;
    }
  }

  async function uploadAndInspect(file) {
    if (!validateSku()) {
      skuInput.focus();
      return;
    }
    if (!file.type.startsWith("image/")) {
      resultBody.innerHTML = UI.renderErrorCallout({
        title: "Unsupported file type",
        why: "The selected file is not a recognized image.",
        fix: "Choose a JPEG, PNG, or WebP photo.",
      });
      return;
    }
    processingBanner.classList.add("active");
    renderLoadingSkeleton();
    try {
      await runInspection(file, "/upload", false);
    } finally {
      processingBanner.classList.remove("active");
    }
  }

  async function runInspection(imageBlob, endpoint, silent) {
    const formData = new FormData();
    formData.append("file", imageBlob, "frame.jpg");
    formData.append("mode", currentMode);
    formData.append("conf", (Number(confSlider.value) / 100).toFixed(2));
    const sku = skuInput.value.trim();
    if (sku) formData.append("sku", sku);

    const t0 = performance.now();
    try {
      const res = await fetch(`${API_BASE}${endpoint}`, { method: "POST", body: formData });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = await res.json();
      const elapsedMs = Math.round(performance.now() - t0);

      inspectionCount += 1;
      UI.animateNumber(inspectionCountEl, inspectionCount);
      renderResult(data, elapsedMs);
      prependSessionEntry(data, elapsedMs);

      if (!silent) {
        UI.pulseElement(resultCardWrap);
        UI.toast(
          endpoint === "/upload"
            ? `Upload inspected in ${elapsedMs} ms (${data.disposition || data.status})`
            : `Inspection completed in ${elapsedMs} ms`,
          "success",
          2400
        );
      }
    } catch {
      resultHeaderBadge.innerHTML = `<span class="badge badge-fail">ERROR</span>`;
      resultBody.innerHTML = UI.renderErrorCallout({
        title: "Inspection request failed",
        why: "The station could not reach the local AI server.",
        fix: "Confirm the server is running and this device is on the same Wi-Fi network.",
      });
      if (!silent) UI.toast("Server unreachable", "error");
    }
  }

  function renderResult(data, elapsedMs) {
    const isPass = data.status === "PASS";
    const objects = data.objects || [];
    const defects = data.defects || [];
    const warnings = (data.quality && data.quality.warnings) || [];

    resultHeaderBadge.innerHTML = UI.dispositionBadge(data.disposition);

    const warnHtml = warnings.length
      ? `<div class="callout warn" style="margin-bottom:12px">${UI.ICONS.warn}<div><strong>Capture quality note</strong><div>${warnings.map(UI.escapeHtml).join(" · ")}</div></div></div>`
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

    const metaItems = [
      `<span class="badge ${isPass ? "badge-pass" : "badge-fail"}">${isPass ? "PASS" : "FAIL"}</span>`,
      `<span class="badge badge-neutral">${UI.escapeHtml((data.mode || "combined").toUpperCase())}</span>`,
      data.sku ? `<span class="badge badge-neutral mono">${UI.escapeHtml(data.sku)}</span>` : "",
      elapsedMs ? `<span class="mono" style="font-size:0.72rem;color:var(--text-muted);margin-left:auto">${elapsedMs} ms</span>` : "",
    ].filter(Boolean);

    const detailsSection =
      objects.length > 0 || defects.length > 0
        ? `
        <div class="disclosure">
          <button class="disclosure-trigger" type="button" id="detailsToggle" aria-expanded="true" aria-controls="detailsPanel">
            <span>Detected items (${objects.length} obj · ${defects.length} def)</span>
            ${UI.ICONS.chevronDown}
          </button>
          <div class="disclosure-panel open" id="detailsPanel">
            <div><div class="detection-list">${objectRows}${defectRows}</div></div>
          </div>
        </div>`
        : "";

    resultBody.innerHTML = `
      <div class="anim-crossfade">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px">${metaItems.join("")}</div>
        ${warnHtml}
        <div class="zoomable-wrap anim-mask-reveal">
          <img id="resultImgZoom" src="data:image/jpeg;base64,${data.annotated_image}" alt="Annotated inspection output" />
        </div>
        ${data.note ? `<p class="field-hint" style="margin:10px 2px 0">${UI.escapeHtml(data.note)}</p>` : ""}
        ${detailsSection}
      </div>
    `;

    const img = document.getElementById("resultImgZoom");
    if (img) {
      img.addEventListener("click", () => img.classList.toggle("zoomed"));
    }

    const dToggle = document.getElementById("detailsToggle");
    const dPanel = document.getElementById("detailsPanel");
    if (dToggle && dPanel) {
      dToggle.addEventListener("click", () => {
        const open = dPanel.classList.toggle("open");
        dToggle.setAttribute("aria-expanded", String(open));
      });
    }
  }

  function prependSessionEntry(data, elapsedMs) {
    sessionEntries.unshift({
      time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
      status: data.status,
      mode: data.mode,
      disposition: data.disposition,
      sku: data.sku,
      summary: data.defects_found
        ? `${data.defects_found} defect(s)`
        : data.objects_found
          ? `${data.objects_found} product(s)`
          : "No detections",
      elapsedMs,
    });
    if (sessionEntries.length > 6) sessionEntries.pop();

    sessionTimeline.innerHTML = sessionEntries
      .map(
        (item) => `
        <div class="timeline-item anim-enter">
          <span class="timeline-time">${UI.escapeHtml(item.time)}</span>
          <span class="timeline-dot ${item.status === "PASS" ? "pass" : "fail"}"></span>
          <div class="timeline-body">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <strong>${UI.escapeHtml(item.summary)}</strong>
              ${UI.dispositionBadge(item.disposition)}
              <span class="mono" style="font-size:0.7rem;color:var(--text-muted);margin-left:auto">${item.elapsedMs} ms</span>
            </div>
            <div class="field-hint">${UI.escapeHtml((item.mode || "").toUpperCase())}${item.sku ? ` · ${UI.escapeHtml(item.sku)}` : ""}</div>
          </div>
        </div>`
      )
      .join("");
  }

  async function checkHealth() {
    try {
      const res = await fetch(`${API_BASE}/health`);
      if (!res.ok) throw new Error();
      const data = await res.json();
      statusPill.classList.remove("offline");
      statusPill.classList.add("online");
      const count = [data.defect_model_loaded, data.object_model_loaded, data.rust_model_loaded].filter(Boolean).length;
      statusText.textContent = `${count} MODELS READY`;

      if (typeof data.default_conf === "number") MODE_DEFAULT_CONF.defects = Math.round(data.default_conf * 100);
      if (typeof data.default_object_conf === "number") MODE_DEFAULT_CONF.objects = Math.round(data.default_object_conf * 100);
      if (typeof data.default_rust_conf === "number") MODE_DEFAULT_CONF.rust = Math.round(data.default_rust_conf * 100);

      activeModelSummary.innerHTML = `
        <div class="model-tile">
          <div class="model-tile-head"><span class="model-tile-name">Product</span><span class="badge ${data.object_model_loaded ? "badge-pass" : "badge-fail"}">${data.object_model_loaded ? "ONLINE" : "MISSING"}</span></div>
          <span class="model-tile-meta">${UI.escapeHtml(data.object_model_name || "N/A")} · 80 classes</span>
        </div>
        <div class="model-tile">
          <div class="model-tile-head"><span class="model-tile-name">Rust / Metal</span><span class="badge ${data.rust_model_loaded ? "badge-pass" : "badge-fail"}">${data.rust_model_loaded ? "ONLINE" : "MISSING"}</span></div>
          <span class="model-tile-meta">rust_corrosion.pt · seg</span>
        </div>
        <div class="model-tile">
          <div class="model-tile-head"><span class="model-tile-name">Steel Surface</span><span class="badge badge-pass">ONLINE</span></div>
          <span class="model-tile-meta">best.pt · NEU-DET 6 cls</span>
        </div>
      `;
    } catch {
      statusPill.classList.remove("online");
      statusPill.classList.add("offline");
      statusText.textContent = "SERVER OFFLINE";
    }
  }

  /* ---- Event Listeners ---- */
  modeTabs.forEach((tab) => tab.addEventListener("click", () => setMode(tab.dataset.mode)));
  skuInput.addEventListener("input", () => {
    validateSku();
    saveDraft();
  });
  confSlider.addEventListener("input", () => {
    confValue.textContent = `${confSlider.value}%`;
    saveDraft();
  });

  advancedToggle.addEventListener("click", () => {
    const open = advancedPanel.classList.toggle("open");
    advancedToggle.setAttribute("aria-expanded", String(open));
  });

  startBtn.addEventListener("click", startCamera);
  stopBtn.addEventListener("click", stopCamera);
  captureBtn.addEventListener("click", captureAndInspect);
  liveModeBtn.addEventListener("click", toggleLiveMode);
  uploadInput.addEventListener("change", (e) => {
    const file = e.target.files[0];
    if (file) uploadAndInspect(file);
    uploadInput.value = "";
  });

  renderInitialEmpty();
  loadDraft();
  checkHealth();
})();
