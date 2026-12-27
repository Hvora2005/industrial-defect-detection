(function () {
  "use strict";
  const UI = window.OptiQC;
  UI.initShell({ activePage: "operations", breadcrumb: "Operations & WMS" });

  const statusPill = document.getElementById("globalStatusPill");
  const statusText = document.getElementById("globalStatusText");

  async function loadAll() {
    try {
      const [recsR, alertsR, shiftsR, camsR, facR, lineR, revR, auditR] = await Promise.all([
        fetch("/api/v1/analytics/recommendations"),
        fetch("/api/v1/alerts"),
        fetch("/api/v1/analytics/shifts"),
        fetch("/api/v1/cameras"),
        fetch("/api/v1/factories"),
        fetch("/api/v1/lines"),
        fetch("/api/v1/review-queue"),
        fetch("/api/v1/audit-logs?limit=50"),
      ]);
      const [recs, alerts, shifts, cams, facs, lines, rev, audit] = await Promise.all([
        recsR.json(), alertsR.json(), shiftsR.json(), camsR.json(),
        facR.json(), lineR.json(), revR.json(), auditR.json(),
      ]);

      statusPill.classList.remove("offline");
      statusPill.classList.add("online");
      statusText.textContent = "GOVERNANCE LIVE";

      document.getElementById("recsList").innerHTML = (recs.recommendations || [])
        .map((r) => `
          <div class="detection-row">
            <div><strong style="display:block">${UI.escapeHtml(r.title)}</strong><span class="field-hint">${UI.escapeHtml(r.detail)} ${UI.escapeHtml(r.action)}</span></div>
            <span class="badge ${r.priority === "HIGH" ? "badge-fail" : r.priority === "MEDIUM" ? "badge-warn" : "badge-info"}">${UI.escapeHtml(r.priority)}</span>
          </div>`).join("");

      const aList = alerts.alerts || [];
      document.getElementById("alertCount").textContent = `${aList.filter((a) => !a.acknowledged).length} open`;
      document.getElementById("alertsList").innerHTML = aList.length
        ? aList.slice(0, 8).map((a) => `
          <div class="detection-row">
            <div><strong>${UI.formatLabel(a.alert_type)}</strong><div class="field-hint">${UI.escapeHtml(a.message)}</div></div>
            ${a.acknowledged ? `<span class="badge badge-pass">ACK</span>` : `<button class="btn btn-sm" data-ack="${a.id}">Acknowledge</button>`}
          </div>`).join("")
        : `<div class="empty-body" style="padding:12px 0">No alerts triggered.</div>`;

      document.querySelectorAll("[data-ack]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await fetch(`/api/v1/alerts/${btn.dataset.ack}/ack`, { method: "POST" });
          UI.toast("Alert acknowledged", "success");
          loadAll();
        });
      });

      const s = shifts.shifts || {};
      document.getElementById("shiftGrid").innerHTML = ["morning", "evening", "night"].map((k) => {
        const d = s[k] || { total: 0, pass: 0, fail: 0, defect_rate: 0 };
        return `
          <div class="model-tile">
            <div class="model-tile-head"><span class="model-tile-name" style="text-transform:capitalize">${k} shift</span><span class="badge badge-neutral mono">${d.defect_rate}% fail</span></div>
            <span class="model-tile-meta">Total ${d.total} · Pass ${d.pass} · Fail ${d.fail}</span>
          </div>`;
      }).join("");

      document.getElementById("hierarchyMeta").textContent = `${(facs.factories || []).length} factory · ${(lines.lines || []).length} line`;
      document.getElementById("cameraHealthGrid").innerHTML = (cams.cameras || []).map((c) => `
        <div class="model-tile">
          <div class="model-tile-head"><span class="model-tile-name mono">${UI.escapeHtml(c.camera_code)}</span><span class="badge ${c.status === "ONLINE" ? "badge-pass" : c.status === "OFFLINE" ? "badge-fail" : "badge-warn"}">${UI.escapeHtml(c.status)}</span></div>
          <span class="model-tile-meta">${c.fps} FPS · ${c.latency_ms} ms · ${c.last_heartbeat ? UI.formatTime(c.last_heartbeat) : "No heartbeat"}</span>
        </div>`).join("");

      const rItems = rev.items || [];
      document.getElementById("reviewBody").innerHTML = rItems.length
        ? rItems.map((r) => `
          <tr>
            <td class="mono">#${r.id}</td>
            <td><span class="badge badge-neutral">${UI.escapeHtml(r.mode.toUpperCase())}</span></td>
            <td>${UI.formatLabel(r.primary_label || "—")}</td>
            <td class="mono">${r.confidence.toFixed(1)}%</td>
            <td><span class="badge ${r.status === "DECIDED" ? "badge-pass" : "badge-warn"}">${UI.escapeHtml(r.status)}</span></td>
            <td>${UI.escapeHtml(r.decision || "Pending")}</td>
            <td style="display:flex;gap:6px">
              ${r.status === "PENDING" ? `
                <button class="btn btn-sm" data-decide="${r.id}" data-val="APPROVED">Approve</button>
                <button class="btn btn-sm btn-danger" data-decide="${r.id}" data-val="REJECTED">Reject</button>
              ` : `<span class="field-hint">${UI.escapeHtml(r.reviewer_username || "")}</span>`}
            </td>
          </tr>`).join("")
        : `<tr><td colspan="7">${UI.renderEmptyState({ icon: "shield", title: "Review queue is clear", body: "Low-confidence detections below 55% automatically route here for supervisor sign-off." })}</td></tr>`;

      document.querySelectorAll("[data-decide]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const res = await fetch(`/api/v1/review-queue/${btn.dataset.decide}/decide`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ decision: btn.dataset.val, reviewer_note: "Reviewed from Operations Console" }),
          });
          if (res.ok) {
            UI.toast(`Decision recorded: ${btn.dataset.val}`, "success");
            loadAll();
          }
        });
      });

      const logs = audit.logs || [];
      document.getElementById("auditLogsBody").innerHTML = logs.length
        ? logs.map((l) => `
          <tr>
            <td class="mono" style="font-size:0.74rem">${UI.formatDateTime(l.created_at)}</td>
            <td class="mono">${UI.escapeHtml(l.actor)}</td>
            <td><span class="badge badge-neutral">${UI.escapeHtml(l.role)}</span></td>
            <td class="mono">${UI.escapeHtml(l.action)}</td>
            <td class="mono">${UI.escapeHtml(l.entity_type)}:${UI.escapeHtml(l.entity_id || "")}</td>
            <td class="mono" style="font-size:0.72rem">${UI.escapeHtml(JSON.stringify(l.metadata))}</td>
          </tr>`).join("")
        : `<tr><td colspan="6">${UI.renderEmptyState({ icon: "activity", title: "No audit events yet", body: "Logins, batch changes, product updates, and supervisor decisions are logged here automatically." })}</td></tr>`;
    } catch {
      statusPill.classList.remove("online");
      statusPill.classList.add("offline");
      statusText.textContent = "OFFLINE";
    }
  }

  loadAll();
})();
