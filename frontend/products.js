(function () {
  "use strict";
  const UI = window.OptiQC;
  UI.initShell({ activePage: "products", breadcrumb: "Products & batches" });

  const statusPill = document.getElementById("globalStatusPill");
  const statusText = document.getElementById("globalStatusText");
  const batchesBody = document.getElementById("batchesBody");
  const productsBody = document.getElementById("productsBody");
  const productSearch = document.getElementById("productSearch");
  const timelineBox = document.getElementById("productTimelineBox");
  const barcodeResult = document.getElementById("barcodeResult");

  async function loadAll() {
    try {
      const q = encodeURIComponent(productSearch.value.trim());
      const [statsRes, batchRes, prodRes] = await Promise.all([
        fetch("/api/v1/products/stats"),
        fetch("/api/v1/batches"),
        fetch(`/api/v1/products?limit=100${q ? `&search=${q}` : ""}`),
      ]);
      const [stats, batches, prods] = await Promise.all([statsRes.json(), batchRes.json(), prodRes.json()]);

      statusPill.classList.remove("offline");
      statusPill.classList.add("online");
      statusText.textContent = "QMS ONLINE";

      UI.animateNumber(document.getElementById("pTotal"), stats.total_products);
      UI.animateNumber(document.getElementById("pToday"), stats.products_today);
      UI.animateNumber(document.getElementById("pActive"), stats.active_products);
      UI.animateNumber(document.getElementById("pPending"), stats.under_inspection);

      const bList = batches.batches || [];
      batchesBody.innerHTML = bList.length
        ? bList.map((b) => `
          <tr>
            <td class="mono">${UI.escapeHtml(b.batch_code)}</td>
            <td>${UI.escapeHtml(b.name)}</td>
            <td><span class="badge badge-neutral">${UI.formatLabel(b.category)}</span></td>
            <td class="mono">${b.product_count} / ${b.target_quantity}</td>
            <td class="mono"><span style="color:var(--pass)">${b.passed_count}</span> / <span style="color:var(--fail)">${b.failed_count}</span></td>
            <td><span class="badge ${b.status === "COMPLETED" ? "badge-pass" : "badge-info"}">${UI.escapeHtml(b.status)}</span></td>
            <td style="display:flex;gap:6px">
              ${b.status !== "COMPLETED" ? `<button class="btn btn-sm" data-complete-batch="${b.id}">Complete</button>` : ""}
              <a class="btn btn-sm" href="/api/v1/batches/${b.id}/export">CSV</a>
            </td>
          </tr>`).join("")
        : `<tr><td colspan="7">${UI.renderEmptyState({ icon: "box", title: "No batches yet", body: "Create a batch above to organize inspected products and export batch reports." })}</td></tr>`;

      batchesBody.querySelectorAll("[data-complete-batch]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const res = await fetch(`/api/v1/batches/${btn.dataset.completeBatch}/complete`, { method: "POST" });
          if (res.ok) {
            UI.toast("Batch marked COMPLETED", "success");
            loadAll();
          }
        });
      });

      const pList = prods.products || [];
      productsBody.innerHTML = pList.length
        ? pList.map((p) => `
          <tr>
            <td class="mono">${UI.escapeHtml(p.product_id)}</td>
            <td><span class="badge badge-neutral">${UI.formatLabel(p.category)}</span></td>
            <td style="text-transform:capitalize">${UI.formatLabel(p.label)}</td>
            <td class="mono">${UI.escapeHtml(p.camera_code)}</td>
            <td class="mono">${p.confidence.toFixed(1)}%</td>
            <td><span class="badge ${p.inspection_status === "PASSED" ? "badge-pass" : p.inspection_status === "FAILED" ? "badge-fail" : "badge-warn"}">${UI.formatLabel(p.inspection_status)}</span></td>
            <td><span class="badge badge-neutral">${UI.formatLabel(p.warehouse_state)}</span></td>
            <td style="display:flex;gap:6px">
              <button class="btn btn-sm" data-view-hist="${UI.escapeHtml(p.product_id)}">History</button>
              <button class="btn btn-sm btn-danger" data-del-prod="${UI.escapeHtml(p.product_id)}">Delete</button>
            </td>
          </tr>`).join("")
        : `<tr><td colspan="8">${UI.renderEmptyState({ icon: "box", title: "No tracked products yet", body: "Run an inspection in Combined or Product mode to auto-generate unique Product IDs." })}</td></tr>`;

      productsBody.querySelectorAll("[data-view-hist]").forEach((btn) => {
        btn.addEventListener("click", () => loadTimeline(btn.dataset.viewHist));
      });
      productsBody.querySelectorAll("[data-del-prod]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const id = btn.dataset.delProd;
          const res = await fetch(`/api/v1/products/${encodeURIComponent(id)}`, { method: "DELETE" });
          if (res.ok) {
            UI.toast(`Deleted ${id}`, "success");
            loadAll();
          }
        });
      });
    } catch {
      statusPill.classList.remove("online");
      statusPill.classList.add("offline");
      statusText.textContent = "OFFLINE";
    }
  }

  async function loadTimeline(productId) {
    const res = await fetch(`/api/v1/products/${encodeURIComponent(productId)}/history`);
    if (!res.ok) return;
    const data = await res.json();
    const events = data.timeline || [];
    timelineBox.innerHTML = `
      <div class="card" style="background:var(--surface-sunken)">
        <div class="card-header" style="margin-bottom:8px">
          <h3 class="card-title mono">${UI.escapeHtml(productId)} · Timeline</h3>
          <button class="btn btn-sm" id="closeTimelineBtn">Close</button>
        </div>
        <div class="timeline">
          ${events.map((e) => `
            <div class="timeline-item">
              <span class="timeline-time">${UI.formatTime(e.created_at)}</span>
              <span class="timeline-dot ${e.status === "PASSED" ? "pass" : e.status === "FAILED" ? "fail" : ""}"></span>
              <div class="timeline-body"><strong>${UI.formatLabel(e.event_type)}</strong> · ${UI.escapeHtml(e.status || "")} ${e.confidence ? `(${e.confidence.toFixed(1)}%)` : ""}</div>
            </div>`).join("")}
        </div>
      </div>`;
    document.getElementById("closeTimelineBtn").addEventListener("click", () => { timelineBox.innerHTML = ""; });
  }

  document.getElementById("batchForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: document.getElementById("batchName").value.trim(),
      category: document.getElementById("batchCategory").value,
      target_quantity: Number(document.getElementById("batchTarget").value) || 100,
    };
    const res = await fetch("/api/v1/batches", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      const data = await res.json();
      UI.toast(`Batch ${data.batch_code} created`, "success");
      UI.pulseElement(document.getElementById("batchForm"));
      e.target.reset();
      loadAll();
    } else {
      UI.toast("Could not create batch", "error");
    }
  });

  document.getElementById("barcodeForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const code = document.getElementById("barcodeInput").value.trim();
    if (!code) return;
    const res = await fetch(`/api/v1/wms/barcode/${encodeURIComponent(code)}`);
    if (!res.ok) {
      barcodeResult.innerHTML = UI.renderErrorCallout({ title: "Not found", why: `No product matched "${code}".`, fix: "Verify the barcode or Product ID." });
      return;
    }
    const p = await res.json();
    barcodeResult.innerHTML = `
      <div class="detection-row">
        <span><strong class="mono">${UI.escapeHtml(p.product_id)}</strong> · ${UI.formatLabel(p.label)} (${UI.formatLabel(p.category)})</span>
        <span class="badge badge-info">${UI.formatLabel(p.warehouse_state)}</span>
      </div>`;
  });

  productSearch.addEventListener("input", loadAll);
  loadAll();
})();
