/* ============================================================================
   OptiQC Shared UI Core
   Reusable shell, icons, theme manager, animated counters, toasts, shortcuts
   ============================================================================ */

(function () {
  "use strict";

  const ICONS = {
    brand: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V6a2 2 0 0 1 2-2h3M15 4h3a2 2 0 0 1 2 2v3M20 15v3a2 2 0 0 1-2 2h-3M9 20H6a2 2 0 0 1-2-2v-3"/><rect x="8.5" y="8.5" width="7" height="7" rx="1.5"/></svg>`,
    camera: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8a2 2 0 0 1 2-2h1.5l1.2-1.8a1 1 0 0 1 .83-.45h5a1 1 0 0 1 .83.45L16.5 6H18a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8z"/><circle cx="12" cy="13" r="3.4"/></svg>`,
    monitor: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg>`,
    dashboard: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>`,
    menu: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>`,
    panel: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg>`,
    sun: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/></svg>`,
    moon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A8.5 8.5 0 1 1 11.2 3a6.7 6.7 0 0 0 9.8 9.8z"/></svg>`,
    keyboard: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/></svg>`,
    check: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>`,
    warn: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4M12 17h.01M10.3 3.9 2.6 17.2a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>`,
    error: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/></svg>`,
    chevronDown: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>`,
    search: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>`,
    download: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10l5 5 5-5M4 19h16"/></svg>`,
    upload: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4M7 9l5-5 5 5M4 19h16"/></svg>`,
    stop: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>`,
    capture: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3"/></svg>`,
    live: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round"><path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 7v5l3.5 2"/></svg>`,
    activity: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l3-7 4 14 3-7h4"/></svg>`,
    box: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 4 7.5v9L12 21l8-4.5v-9L12 3z"/><path d="M12 12l8-4.5M12 12v9M12 12 4 7.5"/></svg>`,
    shield: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 4.5 6.5v5.3c0 4.6 3.2 8.2 7.5 9.2 4.3-1 7.5-4.6 7.5-9.2V6.5L12 3z"/></svg>`,
  };

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatLabel(value) {
    return escapeHtml(String(value || "").replace(/_/g, " ").replace(/-/g, " "));
  }

  function formatTime(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    } catch {
      return iso;
    }
  }

  function formatDateTime(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString([], {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
    } catch {
      return iso;
    }
  }

  function dispositionBadge(disp) {
    if (!disp) return "";
    let cls = "badge-neutral";
    if (disp === "ACCEPT" || disp === "IDENTIFIED") cls = "badge-pass";
    else if (disp === "ACCEPT_WITH_NOTE" || disp === "QUARANTINE") cls = "badge-warn";
    else if (disp === "RETURN_TO_VENDOR") cls = "badge-fail";
    else if (disp === "NO_OBJECT") cls = "badge-info";
    return `<span class="badge ${cls}">${formatLabel(disp)}</span>`;
  }

  function severityBadge(sev, fallback = "") {
    if (!sev) {
      return fallback ? `<span class="badge badge-info">${escapeHtml(fallback)}</span>` : "";
    }
    const lower = String(sev).toLowerCase();
    let cls = "badge-info";
    if (lower === "major") cls = "badge-warn";
    else if (lower === "critical") cls = "badge-fail";
    return `<span class="badge ${cls}">${escapeHtml(sev)}</span>`;
  }

  /* ---- Theme Management (Dark / Light persisted) ---- */
  function getStoredTheme() {
    try {
      const saved = localStorage.getItem("optiqc-theme-v2");
      if (saved === "light" || saved === "dark") return saved;
    } catch {}
    return "light";
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("optiqc-theme-v2", theme);
    } catch {}
    const btn = document.getElementById("themeToggleBtn");
    if (btn) {
      const isLight = theme === "light";
      btn.setAttribute("aria-label", isLight ? "Switch to dark theme" : "Switch to light theme");
      btn.setAttribute("aria-pressed", String(isLight));
      btn.innerHTML = isLight ? ICONS.moon : ICONS.sun;
    }
  }

  // Apply immediately on script load to avoid theme flash
  applyTheme(getStoredTheme());

  /* ---- Toast System with aria-live ---- */
  let toastRoot = null;
  function ensureToastRoot() {
    if (!toastRoot) {
      toastRoot = document.createElement("div");
      toastRoot.className = "toast-container";
      toastRoot.setAttribute("role", "status");
      toastRoot.setAttribute("aria-live", "polite");
      document.body.appendChild(toastRoot);
    }
    return toastRoot;
  }

  function toast(message, type = "info", duration = 3200) {
    const root = ensureToastRoot();
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    const icon = type === "success" ? ICONS.check : type === "error" ? ICONS.error : type === "warn" ? ICONS.warn : ICONS.activity;
    el.innerHTML = `<span style="color:var(--${type === "success" ? "pass" : type === "error" ? "fail" : type === "warn" ? "warn" : "accent"});flex-shrink:0">${icon}</span><span>${escapeHtml(message)}</span>`;
    root.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(6px)";
      el.style.transition = "opacity 180ms ease, transform 180ms ease";
      setTimeout(() => el.remove(), 200);
    }, duration);
  }

  /* ---- Animated KPI Number Transition ---- */
  function animateNumber(el, targetValue, options = {}) {
    if (!el) return;
    const { suffix = "", decimals = 0 } = options;
    const target = Number(targetValue);
    if (!Number.isFinite(target)) {
      el.textContent = "—";
      return;
    }
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const prev = Number(el.dataset.numValue);
    el.dataset.numValue = String(target);

    if (reduced || !Number.isFinite(prev) || prev === target) {
      el.textContent = `${target.toFixed(decimals)}${suffix}`;
      return;
    }

    const start = performance.now();
    const duration = 280;
    function frame(now) {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      const val = prev + (target - prev) * eased;
      el.textContent = `${val.toFixed(decimals)}${suffix}`;
      if (t < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function pulseElement(el) {
    if (!el) return;
    el.classList.remove("pulse-confirm");
    void el.offsetWidth;
    el.classList.add("pulse-confirm");
  }

  function renderEmptyState({ icon = "box", title, body, actionHtml = "" }) {
    return `
      <div class="empty-state anim-crossfade">
        <div class="empty-illustration">${ICONS[icon] || ICONS.box}</div>
        <h3 class="empty-title">${escapeHtml(title)}</h3>
        <p class="empty-body">${escapeHtml(body)}</p>
        ${actionHtml}
      </div>
    `;
  }

  function renderErrorCallout({ title, why, fix }) {
    return `
      <div class="callout error anim-crossfade" role="alert">
        ${ICONS.error}
        <div>
          <strong>${escapeHtml(title)}</strong>
          <div>${escapeHtml(why)} ${fix ? `<span>${escapeHtml(fix)}</span>` : ""}</div>
        </div>
      </div>
    `;
  }

  /* ---- Shortcuts Modal ---- */
  function buildShortcutsModal() {
    if (document.getElementById("shortcutsModal")) return;
    const modal = document.createElement("div");
    modal.id = "shortcutsModal";
    modal.className = "modal-backdrop";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "shortcutsTitle");
    modal.innerHTML = `
      <div class="modal-card">
        <div class="card-header">
          <h2 class="card-title" id="shortcutsTitle">Keyboard shortcuts</h2>
          <button class="icon-btn" type="button" id="closeShortcutsBtn" aria-label="Close shortcuts">&times;</button>
        </div>
        <div class="detection-list">
          <div class="detection-row"><span>Focus table search (Dashboard)</span><kbd class="kbd">/</kbd></div>
          <div class="detection-row"><span>Toggle light / dark theme</span><kbd class="kbd">T</kbd></div>
          <div class="detection-row"><span>Open this shortcut guide</span><kbd class="kbd">?</kbd></div>
          <div class="detection-row"><span>Close dialog or collapse panel</span><kbd class="kbd">Esc</kbd></div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);

    const close = () => modal.classList.remove("open");
    modal.addEventListener("click", (e) => {
      if (e.target === modal) close();
    });
    document.getElementById("closeShortcutsBtn").addEventListener("click", close);
  }

  /* ---- Enterprise Shell Initializer ---- */
  function initShell({ activePage, breadcrumb }) {
    const shell = document.getElementById("appShell");
    if (!shell) return;

    const sidebar = document.createElement("aside");
    sidebar.className = "sidebar";
    sidebar.id = "appSidebar";
    sidebar.setAttribute("aria-label", "Primary navigation");
    sidebar.innerHTML = `
      <div class="brand-row">
        <a class="brand-link" href="/" aria-label="OptiQC Home">
          <span class="brand-mark">${ICONS.brand}</span>
          <span class="brand-text">
            <span class="brand-name">OptiQC</span>
            <span class="brand-sub">WMS Vision Suite</span>
          </span>
        </a>
        <button class="icon-btn collapse-btn" type="button" id="collapseSidebarBtn" aria-label="Collapse sidebar">
          ${ICONS.panel}
        </button>
      </div>
      <nav class="sidebar-nav">
        <div class="nav-section-title">Inspection</div>
        <a class="nav-item ${activePage === "inspect" ? "active" : ""}" href="/" ${activePage === "inspect" ? 'aria-current="page"' : ""}>
          ${ICONS.camera}<span>Inspection station</span>
        </a>
        <a class="nav-item ${activePage === "monitor" ? "active" : ""}" href="/monitor" ${activePage === "monitor" ? 'aria-current="page"' : ""}>
          ${ICONS.monitor}<span>Live monitor</span>
        </a>
        <a class="nav-item ${activePage === "dashboard" ? "active" : ""}" href="/dashboard" ${activePage === "dashboard" ? 'aria-current="page"' : ""}>
          ${ICONS.dashboard}<span>Analytics dashboard</span>
        </a>
        <div class="nav-section-title">Enterprise QMS</div>
        <a class="nav-item ${activePage === "products" ? "active" : ""}" href="/products" ${activePage === "products" ? 'aria-current="page"' : ""}>
          ${ICONS.box}<span>Products &amp; batches</span>
        </a>
        <a class="nav-item ${activePage === "steel" ? "active" : ""}" href="/steel" ${activePage === "steel" ? 'aria-current="page"' : ""}>
          ${ICONS.shield}<span>Steel inspection</span>
        </a>
        <a class="nav-item ${activePage === "operations" ? "active" : ""}" href="/operations" ${activePage === "operations" ? 'aria-current="page"' : ""}>
          ${ICONS.activity}<span>Operations &amp; WMS</span>
        </a>
      </nav>
      <div class="sidebar-footer">
        <div class="station-chip">
          <span class="status-dot" style="background:var(--accent)"></span>
          <span class="station-meta">
            <strong>LINE-01 / PHONE-CAM</strong>
            <span class="mono">Local HTTPS · LAN</span>
          </span>
        </div>
      </div>
    `;

    const backdrop = document.createElement("div");
    backdrop.className = "sidebar-backdrop";
    backdrop.id = "sidebarBackdrop";

    const topbar = document.createElement("header");
    topbar.className = "topbar";
    topbar.innerHTML = `
      <div class="topbar-left">
        <button class="icon-btn mobile-menu-btn" type="button" id="mobileMenuBtn" aria-label="Open navigation menu" aria-expanded="false">
          ${ICONS.menu}
        </button>
        <div class="breadcrumbs" aria-label="Breadcrumb">
          <span>OptiQC</span>
          <span aria-hidden="true">/</span>
          <span class="crumb-current">${escapeHtml(breadcrumb)}</span>
        </div>
      </div>
      <div class="topbar-right">
        <div class="status-pill offline" id="globalStatusPill" role="status" aria-live="polite">
          <span class="status-dot"></span>
          <span id="globalStatusText">CONNECTING</span>
        </div>
        <button class="icon-btn" type="button" id="shortcutsBtn" aria-label="Keyboard shortcuts" title="Shortcuts (?)">
          ${ICONS.keyboard}
        </button>
        <button class="icon-btn" type="button" id="themeToggleBtn" aria-label="Toggle theme" title="Toggle theme (T)">
          ${getStoredTheme() === "light" ? ICONS.moon : ICONS.sun}
        </button>
      </div>
    `;

    const main = shell.querySelector(".app-main");
    shell.insertBefore(sidebar, main);
    shell.insertBefore(backdrop, main);
    main.insertBefore(topbar, main.firstChild);

    // Restore desktop sidebar collapse state
    try {
      if (localStorage.getItem("optiqc-sidebar-collapsed") === "1") {
        shell.classList.add("sidebar-collapsed");
      }
    } catch {}

    const collapseBtn = document.getElementById("collapseSidebarBtn");
    if (collapseBtn) {
      collapseBtn.addEventListener("click", () => {
        const collapsed = shell.classList.toggle("sidebar-collapsed");
        try {
          localStorage.setItem("optiqc-sidebar-collapsed", collapsed ? "1" : "0");
        } catch {}
      });
    }

    const mobileBtn = document.getElementById("mobileMenuBtn");
    const closeMobile = () => {
      sidebar.classList.remove("mobile-open");
      backdrop.classList.remove("open");
      if (mobileBtn) mobileBtn.setAttribute("aria-expanded", "false");
    };
    if (mobileBtn) {
      mobileBtn.addEventListener("click", () => {
        const open = sidebar.classList.toggle("mobile-open");
        backdrop.classList.toggle("open", open);
        mobileBtn.setAttribute("aria-expanded", String(open));
      });
    }
    backdrop.addEventListener("click", closeMobile);

    document.getElementById("themeToggleBtn").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
      applyTheme(next);
    });

    buildShortcutsModal();
    document.getElementById("shortcutsBtn").addEventListener("click", () => {
      document.getElementById("shortcutsModal").classList.add("open");
    });

    document.addEventListener("keydown", (e) => {
      const tag = (e.target && e.target.tagName) || "";
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      if (e.key === "Escape") {
        closeMobile();
        const modal = document.getElementById("shortcutsModal");
        if (modal) modal.classList.remove("open");
      } else if (!typing && e.key === "?") {
        e.preventDefault();
        document.getElementById("shortcutsModal").classList.add("open");
      } else if (!typing && (e.key === "t" || e.key === "T")) {
        const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
        applyTheme(next);
      }
    });
  }

  window.OptiQC = {
    ICONS,
    escapeHtml,
    formatLabel,
    formatTime,
    formatDateTime,
    dispositionBadge,
    severityBadge,
    applyTheme,
    toast,
    animateNumber,
    pulseElement,
    renderEmptyState,
    renderErrorCallout,
    initShell,
  };
})();
