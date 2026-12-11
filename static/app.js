/* ScanFlow — logique client (aucune dépendance externe) */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const state = {
    scanPages: [],
    convertFiles: [],
    toolsFiles: [],
    ocrFiles: [],
    filter: "auto",
    format: "pdf",
    tool: "merge",
    camera: { stream: null, facing: "environment" },
    busy: false,
  };

  /* ---------------------------------------------------------------- utils */
  const fmtSize = (bytes) => {
    if (!bytes) return "0 o";
    const units = ["o", "Ko", "Mo", "Go"];
    const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
    return `${(bytes / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
  };

  const ext = (name) => (name.split(".").pop() || "").toLowerCase();

  const iconFor = (name) => {
    const e = ext(name);
    if (e === "jpeg") return "jpg";
    return ["pdf", "docx", "pptx", "txt", "html", "png", "jpg", "zip"].includes(e) ? e : "txt";
  };

  const svg = (id, size = 17) =>
    `<svg style="width:${size}px;height:${size}px"><use href="#${id}"/></svg>`;

  function alertBox(kind, text) {
    const icon = kind === "success" ? "i-check" : kind === "error" ? "i-alert" : "i-info";
    return `<div class="alert ${kind}">${svg(icon, 16)}<div>${text}</div></div>`;
  }

  function setStatus(node, kind, html) {
    if (!node) return;
    if (!kind) { node.innerHTML = ""; return; }
    node.innerHTML = alertBox(kind, html);
  }

  function loadingMarkup(text) {
    return `<span class="spinner"></span> <span>${text}</span>`;
  }

  async function api(url, formData) {
    const res = await fetch(url, { method: "POST", body: formData });
    let data = null;
    try { data = await res.json(); } catch (_) { /* ignore */ }
    if (!res.ok || (data && data.ok === false)) {
      throw new Error((data && data.error) || `Erreur serveur (${res.status})`);
    }
    return data;
  }

  /* ------------------------------------------- action flottante (Android) */
  const FAB_CONFIG = {
    scan: { icon: "i-scan", label: "Créer le PDF", target: "#btn-scan", ready: () => state.scanPages.length > 0 },
    convert: { icon: "i-convert", label: "Convertir", target: "#btn-convert", ready: () => state.convertFiles.length > 0 },
    tools: { icon: "i-tools", label: "Exécuter", target: "#btn-run-tool", ready: () => state.toolsFiles.length > 0 },
    ocr: { icon: "i-ocr", label: "Lancer l'OCR", target: "#btn-ocr", ready: () => state.ocrFiles.length > 0 },
  };
  let currentTab = "scan";

  function refreshFab() {
    const fab = $("#fab");
    if (!fab) return;
    const cfg = FAB_CONFIG[currentTab] || FAB_CONFIG.scan;
    $("#fab-label").textContent = cfg.label;
    $("#fab-icon").innerHTML = `<use href="#${cfg.icon}"/>`;
    fab.classList.toggle("show", Boolean(cfg.ready()));
  }

  $("#fab").addEventListener("click", () => {
    const cfg = FAB_CONFIG[currentTab];
    const target = cfg && $(cfg.target);
    if (target) target.click();
  });

  /* ------------------------------------------------------------- toasts */
  function toast(kind, message, ms = 3800) {
    const wrap = $("#toasts");
    if (!wrap) return;
    const icon = kind === "success" ? "i-check" : kind === "error" ? "i-alert" : "i-info";
    const el = document.createElement("div");
    el.className = `toast ${kind || ""}`;
    el.innerHTML = `${svg(icon, 17)}<div>${message}</div>`;
    wrap.appendChild(el);
    setTimeout(() => {
      el.style.transition = "opacity .25s ease, transform .25s ease";
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      setTimeout(() => el.remove(), 260);
    }, ms);
  }

  /* ---------------------------------------------------------------- tabs */
  const TABS = ["scan", "convert", "tools", "ocr"];

  function activateTab(name) {
    if (!TABS.includes(name)) name = "scan";
    $$(".tab").forEach((tab) => tab.classList.toggle("active", tab.id === `tab-${name}`));
    $$("[data-tab]").forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === name));
    currentTab = name;
    refreshFab();
    if (history.replaceState) {
      const url = new URL(window.location.href);
      url.searchParams.set("tab", name);
      history.replaceState(null, "", url);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  $$("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab));
  });

  const initialTab = new URLSearchParams(window.location.search).get("tab");
  if (initialTab) activateTab(initialTab);

  /* ------------------------------------------------ modèle d'interface
     Une seule application : deux habillages natifs (iOS / Material 3).
     Détection automatique de l'appareil, choix mémorisé, bascule manuelle. */
  const PLATFORM_KEY = "scanflow-platform";
  const uaIsIOS =
    /iPad|iPhone|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const uaIsAndroid = /Android/i.test(navigator.userAgent);
  // Un site dédié peut verrouiller un modèle : /ios ou /android
  const pathSkin = location.pathname.replace(/\/+$/, "");
  const lockedSkin =
    pathSkin === "/ios" ? "ios" : pathSkin === "/android" ? "android" : null;
  const defaultPlatform = lockedSkin || (uaIsIOS ? "ios" : "android");

  function storedPlatform() {
    if (lockedSkin) return lockedSkin;   // le site dédié impose son modèle
    try { return localStorage.getItem(PLATFORM_KEY); } catch (_) { return null; }
  }

  function applyPlatform(mode) {
    const value = mode === "ios" || mode === "android" ? mode : defaultPlatform;
    document.documentElement.classList.remove("platform-ios", "platform-android");
    document.documentElement.classList.add(`platform-${value}`);
    $$("#platform-switch button").forEach((btn) => {
      const on = btn.dataset.platform === value;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    try { localStorage.setItem(PLATFORM_KEY, value); } catch (_) { /* stockage privé */ }
    const apkBtn = $("#btn-apk");
    if (apkBtn) apkBtn.classList.toggle("hidden", value !== "android");
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", value === "ios" ? "#f9f9f9" : "#3b5bff");
    refreshFab();
    return value;
  }

  applyPlatform(storedPlatform() || defaultPlatform);
  if (lockedSkin) {
    const switcher = $("#platform-switch");
    if (switcher) switcher.classList.add("hidden");
    document.title = lockedSkin === "ios"
      ? "ScanFlow iOS — Scanner & convertir"
      : "ScanFlow Android — Scanner & convertir";
    const manifest = document.querySelector('link[rel="manifest"]');
    if (manifest) manifest.href = `/static/manifest-${lockedSkin}.webmanifest`;
  }
  $$("#platform-switch button").forEach((btn) => {
    btn.addEventListener("click", () => {
      const value = applyPlatform(btn.dataset.platform);
      toast("info", value === "ios"
        ? "Modèle iOS (Human Interface Guidelines) appliqué."
        : "Modèle Android (Material 3) appliqué.");
    });
  });


  /* ------------------------------------------------------------ PWA */
  let deferredPrompt = null;
  const installBtn = $("#btn-install");
  const isIOS = /iPhone|iPad|iPod/i.test(navigator.userAgent);
  const isStandalone = () =>
    window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredPrompt = event;
    if (!isStandalone()) installBtn.classList.remove("hidden");
  });

  window.addEventListener("appinstalled", () => {
    installBtn.classList.add("hidden");
    deferredPrompt = null;
    toast("success", "ScanFlow est installé : retrouvez l'icône sur votre écran d'accueil.");
  });

  if (!isStandalone() && (isIOS || /Android/i.test(navigator.userAgent))) {
    installBtn.classList.remove("hidden");
  }

  /* ------------------------- guides d'installation illustrés -------------- */
  const MOCK_SHARE_TOOLBAR = `
    <svg viewBox="0 0 230 64" role="img" aria-label="Barre Safari avec le bouton Partager">
      <rect x="1" y="1" width="228" height="62" rx="12" fill="#fff" stroke="#d8dde7"/>
      <g fill="none" stroke="#98a1b0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M24 26l-6 6 6 6"/><path d="M40 26l6 6-6 6"/>
      </g>
      <circle cx="115" cy="31" r="21" fill="#007aff" opacity=".13" class="pulse-circle"/>
      <g fill="none" stroke="#007aff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
        <path d="M115 19v15"/><path d="M108 25l7-7 7 7"/>
        <path d="M104 33v10a2.5 2.5 0 0 0 2.5 2.5h17A2.5 2.5 0 0 0 126 43V33"/>
      </g>
      <g fill="none" stroke="#98a1b0" stroke-width="2" stroke-linecap="round">
        <rect x="152" y="24" width="14" height="16" rx="2"/><path d="M152 29h14"/>
        <path d="M182 24h12M182 32h12M182 40h12"/>
        <rect x="204" y="24" width="12" height="12" rx="2"/><rect x="208" y="28" width="12" height="12" rx="2"/>
      </g>
      <circle cx="115" cy="31" r="30" fill="none" stroke="#007aff" stroke-width="2" stroke-dasharray="4 4" opacity=".55"/>
    </svg>`;

  const MOCK_SHARE_SHEET = `
    <svg viewBox="0 0 230 132" role="img" aria-label="Menu Partager avec l'option Sur l'écran d'accueil">
      <rect x="1" y="1" width="228" height="130" rx="12" fill="#f7f8fb" stroke="#d8dde7"/>
      <text x="16" y="26" font-family="-apple-system, Segoe UI, sans-serif" font-size="11.5" fill="#6b7280">Copier</text>
      <path d="M12 34h206" stroke="#e5e7ee"/>
      <rect x="6" y="40" width="218" height="34" rx="9" fill="#007aff" opacity=".12"/>
      <g fill="none" stroke="#007aff" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <rect x="18" y="48" width="18" height="18" rx="4"/><path d="M27 52v10M22 57h10"/>
      </g>
      <text x="46" y="61" font-family="-apple-system, Segoe UI, sans-serif" font-size="12.5"
            font-weight="600" fill="#0b57c9">Sur l'écran d'accueil</text>
      <path d="M12 80h206" stroke="#e5e7ee"/>
      <text x="16" y="100" font-family="-apple-system, Segoe UI, sans-serif" font-size="11.5" fill="#6b7280">Imprimer</text>
      <text x="16" y="124" font-family="-apple-system, Segoe UI, sans-serif" font-size="11.5" fill="#6b7280">Ajouter aux favoris</text>
    </svg>`;

  const MOCK_HOME_SCREEN = `
    <svg viewBox="0 0 230 118" role="img" aria-label="Icône ScanFlow sur l'écran d'accueil">
      <rect x="1" y="1" width="228" height="116" rx="12" fill="#eef2fb" stroke="#d8dde7"/>
      <circle cx="66" cy="52" r="30" fill="#007aff" opacity=".16" class="pulse-circle"/>
      <rect x="44" y="30" width="44" height="44" rx="11" fill="#3b5bff"/>
      <g stroke="#fff" stroke-width="3.2" stroke-linecap="round" fill="none">
        <path d="M55 40h-2a2 2 0 0 0-2 2v2M75 40h2a2 2 0 0 1 2 2v2M79 62v2a2 2 0 0 1-2 2h-2M53 62v2a2 2 0 0 0 2 2h2"/>
        <path d="M57 52h18"/>
      </g>
      <text x="66" y="88" text-anchor="middle" font-family="-apple-system, Segoe UI, sans-serif"
            font-size="10.5" font-weight="600" fill="#1f2937">ScanFlow</text>
      <g fill="#c9d4e8">
        <rect x="110" y="30" width="36" height="36" rx="9"/><rect x="156" y="30" width="36" height="36" rx="9"/>
        <rect x="110" y="78" width="36" height="30" rx="8" opacity=".7"/><rect x="156" y="78" width="36" height="30" rx="8" opacity=".5"/>
      </g>
    </svg>`;

  const sharedHint = `<div class="hint-box">Une fois installée : ouverture plein écran, sans barre
    d'adresse, icône sur l'écran d'accueil et caméra accessible en un geste.</div>`;

  function iosGuideHTML() {
    return `
      <p>Sur <b>iPhone / iPad</b>, Apple ne permet pas l'installation en un seul clic :
      deux gestes suffisent depuis <b>Safari</b>.</p>
      <div class="steps">
        <div class="step">
          <span class="num">1</span>
          <div class="body">
            <b>Touchez « Partager »</b>
            <p>Le bouton carré avec une flèche vers le haut, en bas de l'écran.</p>
            <div class="mock">${MOCK_SHARE_TOOLBAR}</div>
          </div>
        </div>
        <div class="step">
          <span class="num">2</span>
          <div class="body">
            <b>Choisissez « Sur l'écran d'accueil »</b>
            <p>Faites défiler le menu, l'option a une icône + dans un carré.</p>
            <div class="mock">${MOCK_SHARE_SHEET}</div>
          </div>
        </div>
        <div class="step">
          <span class="num">3</span>
          <div class="body">
            <b>Touchez « Ajouter »</b>
            <p>L'icône ScanFlow apparaît sur votre écran d'accueil.</p>
            <div class="mock">${MOCK_HOME_SCREEN}</div>
          </div>
        </div>
      </div>
      <div class="ios-note">Astuce : si le menu n'affiche pas l'option, ouvrez cette page
      dans <b>Safari</b> (et non dans l'appareil photo ou un navigateur intégré).</div>
      ${sharedHint}`;
  }

  function androidGuideHTML() {
    return `
      <p>Sur <b>Android</b>, l'installation se fait en un geste depuis Chrome :</p>
      <div class="steps">
        <div class="step">
          <span class="num">1</span>
          <div class="body">
            <b>Touchez « Installer »</b>
            <p>Le bouton en haut de l'écran ou dans la bannière ouvre la demande
            d'installation de Chrome.</p>
          </div>
        </div>
        <div class="step">
          <span class="num">2</span>
          <div class="body">
            <b>Confirmez</b>
            <p>Si Chrome ne propose pas la demande automatique, ouvrez le menu
            <kbd>&#8942;</kbd> puis <kbd>Installer l'application</kbd>
            (ou <kbd>Ajouter à l'écran d'accueil</kbd>).</p>
          </div>
        </div>
      </div>
      <div class="apk-card">
        <div class="apk-card-head">
          <b>Application Android native (.apk)</b>
          <span class="apk-badge">27 Mo</span>
        </div>
        <p>Application Android complète, <b>sans serveur</b> : photos → PDF, PDF → Word /
        PowerPoint / texte / Markdown / HTML / images, et extraction du texte par OCR.</p>
        <a class="btn btn-primary" href="/app-android.apk" download="scanflow-android-2.0.apk">
          <svg><use href="#i-download"/></svg> Télécharger l'APK
        </a>
        <small>Autorisez « Installer des applications inconnues » pour votre navigateur
        lors de l'installation.</small>
      </div>
      ${sharedHint}`;
  }

  function showInstallHelp() {
    $("#install-help").innerHTML = isIOS ? iosGuideHTML() : androidGuideHTML();
    $("#install-modal").classList.add("open");
  }

  function closeInstallHelp() {
    $("#install-modal").classList.remove("open");
  }

  /* --------------------------------- installation en un geste ------------- */
  async function triggerInstall() {
    if (deferredPrompt) {
      deferredPrompt.prompt();
      try {
        const choice = await deferredPrompt.userChoice;
        if (choice.outcome === "accepted") hideInstallUI();
      } catch (_) { /* l'utilisateur a fermé */ }
      deferredPrompt = null;
      return;
    }
    showInstallHelp();
  }

  const installBanner = $("#install-banner");
  const BANNER_KEY = "scanflow-install-banner-dismissed";

  function hideInstallUI() {
    installBtn.classList.add("hidden");
    if (installBanner) installBanner.classList.remove("show");
  }

  function maybeShowBanner() {
    if (!installBanner || isStandalone()) return;
    const mobileLike =
      isIOS || /Android/i.test(navigator.userAgent) ||
      window.matchMedia("(max-width: 900px)").matches;
    if (!mobileLike) return;
    let dismissedAt = 0;
    try { dismissedAt = Number(localStorage.getItem(BANNER_KEY) || 0); } catch (_) {}
    if (Date.now() - dismissedAt < 3 * 24 * 3600 * 1000) return;
    $("#ib-sub").textContent = isIOS
      ? "2 gestes depuis Safari · icône sur l'écran d'accueil"
      : "1 geste · icône sur l'écran d'accueil";
    setTimeout(() => installBanner.classList.add("show"), 1400);
  }

  $("#ib-install").addEventListener("click", triggerInstall);
  $("#ib-close").addEventListener("click", () => {
    installBanner.classList.remove("show");
    try { localStorage.setItem(BANNER_KEY, String(Date.now())); } catch (_) {}
  });
  installBtn.addEventListener("click", triggerInstall);
  $("#install-close").addEventListener("click", closeInstallHelp);
  $("#install-dismiss").addEventListener("click", closeInstallHelp);
  $("#install-modal").addEventListener("click", (event) => {
    if (event.target.id === "install-modal") closeInstallHelp();
  });
  $("#install-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      toast("success", "Lien copié : collez-le dans Safari pour l'ajouter à l'écran d'accueil.");
    } catch (_) {
      toast("info", window.location.href);
    }
  });

  if (!isStandalone() && (isIOS || /Android/i.test(navigator.userAgent))) {
    installBtn.classList.remove("hidden");
  }
  maybeShowBanner();

  if (window.matchMedia("(display-mode: standalone)").matches) hideInstallUI();

  const secureContext =
    location.protocol === "https:" ||
    ["localhost", "127.0.0.1", "0.0.0.0"].includes(location.hostname);
  if ("serviceWorker" in navigator && secureContext) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
    });
  }

  /* ---------------------------------------------------------------- health */
  fetch("/api/health")
    .then((r) => r.json())
    .then((data) => {
      const pill = $("#health-pill");
      const text = $("#health-text");
      if (data.ocr) {
        text.textContent = "Serveur prêt · OCR actif";
      } else {
        pill.classList.add("off");
        text.textContent = "Serveur prêt · OCR indisponible";
      }
    })
    .catch(() => {
      const pill = $("#health-pill");
      pill.classList.add("off");
      $("#health-text").textContent = "Serveur injoignable";
    });

  /* ---------------------------------------------------------------- results */
  function resultCard(file) {
    const kind = file.kind || iconFor(file.name);
    const previewable = ["pdf", "png", "jpg"].includes(kind);
    return `
      <div class="result">
        <div class="ficon ${kind}">${(kind || "?").toUpperCase().slice(0, 3)}</div>
        <div class="meta">
          <b title="${file.name}">${file.name}</b>
          <span>${fmtSize(file.size)}</span>
        </div>
        ${previewable ? `<button class="btn btn-sm btn-ghost" data-preview="${file.url}" data-name="${file.name}">${svg("i-eye", 15)} Aperçu</button>` : ""}
        <a class="btn btn-sm btn-primary" href="${file.url}" download="${file.name}">${svg("i-download", 15)} Télécharger</a>
      </div>`;
  }

  function renderResults(container, data) {
    const files = (data && data.files) || [];
    let html = "";
    if (data && data.warnings && data.warnings.length) {
      html += data.warnings.map((w) => alertBox("info", w)).join("");
    }
    if (data && data.info && data.info.chars !== undefined) {
      html += `<div class="stat-row" style="margin-bottom:12px">
        <div class="stat"><b>${data.info.pages ?? "—"}</b><span>pages</span></div>
        <div class="stat"><b>${(data.info.chars || 0).toLocaleString("fr-FR")}</b><span>caractères</span></div>
        <div class="stat"><b>${(data.info.words || 0).toLocaleString("fr-FR")}</b><span>mots</span></div>
      </div>`;
    }
    if (data && data.info && data.info.ratio !== undefined) {
      html += alertBox("success", `Taille finale : ${fmtSize(data.info.after)} (${data.info.ratio} % de gain).`);
    }
    html += `<div class="results">${files.map(resultCard).join("")}</div>`;
    container.innerHTML = html;
    $$("[data-preview]", container).forEach((btn) => {
      btn.addEventListener("click", () => openPreview(btn.dataset.preview, btn.dataset.name));
    });
  }

  function openPreview(url, name) {
    $("#preview-title").textContent = name || "Aperçu";
    $("#preview-image").src = `/api/download/${url.split("/").pop()}/preview`;
    $("#preview-modal").classList.add("open");
  }

  $("#preview-close").addEventListener("click", () => $("#preview-modal").classList.remove("open"));
  $("#preview-modal").addEventListener("click", (e) => {
    if (e.target.id === "preview-modal") $("#preview-modal").classList.remove("open");
  });

  /* ================================================================ SCAN */
  const FILTERS = [
    { id: "original", label: "Original", swatch: "linear-gradient(135deg,#e4eaf5,#b7c4da)", css: "none" },
    { id: "auto", label: "Auto amélioré", swatch: "linear-gradient(135deg,#f7f9ff,#c3cee6)", css: "grayscale(1) contrast(1.35) brightness(1.1)" },
    { id: "gray", label: "Niveaux de gris", swatch: "linear-gradient(135deg,#cbd1da,#868e9c)", css: "grayscale(1) contrast(1.2) brightness(1.05)" },
    { id: "bw", label: "Noir & blanc", swatch: "linear-gradient(135deg,#ffffff 45%,#111 55%)", css: "grayscale(1) contrast(2.6) brightness(1.14)" },
    { id: "magic", label: "Couleur éclatante", swatch: "linear-gradient(135deg,#ffd166,#06d6a0)", css: "saturate(1.5) contrast(1.12) brightness(1.04)" },
    { id: "eco", label: "Économie d'encre", swatch: "linear-gradient(135deg,#f1f3f6,#c4ccd9)", css: "grayscale(1) contrast(.86) brightness(1.16)" },
  ];

  function renderFilterChips() {
    $("#filter-chips").innerHTML = FILTERS.map(
      (f) => `<button class="chip ${state.filter === f.id ? "active" : ""}" data-filter="${f.id}">
        <span class="swatch" style="background:${f.swatch}"></span>${f.label}</button>`
    ).join("");
    $$("#filter-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        state.filter = chip.dataset.filter;
        renderFilterChips();
        state.scanPages.forEach((p) => renderThumb(p));
      });
    });
  }
  renderFilterChips();

  const filterCss = () => (FILTERS.find((f) => f.id === state.filter) || FILTERS[1]).css;

  function loadImage(file) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("Image illisible")); };
      img.src = url;
    });
  }

  async function drawPage(page, maxSide = 1000) {
    const img = await loadImage(page.file);
    const rot = ((page.rot % 360) + 360) % 360;
    const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
    const w = Math.round(img.width * scale);
    const h = Math.round(img.height * scale);
    const canvas = document.createElement("canvas");
    const swap = rot === 90 || rot === 270;
    canvas.width = swap ? h : w;
    canvas.height = swap ? w : h;
    const ctx = canvas.getContext("2d");
    ctx.save();
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((rot * Math.PI) / 180);
    if (page.previewFilter !== false) ctx.filter = filterCss();
    ctx.drawImage(img, -w / 2, -h / 2, w, h);
    ctx.restore();
    return canvas;
  }

  async function renderThumb(page) {
    try {
      const canvas = await drawPage(page, 620);
      page.thumb = canvas.toDataURL("image/jpeg", 0.82);
      const card = $(`.page-card[data-id="${page.id}"] img`);
      if (card) card.src = page.thumb;
    } catch (err) {
      console.warn(err);
    }
  }

  function renderPages() {
    refreshFab();
    const grid = $("#pages-grid");
    const card = $("#scan-pages-card");
    const settings = $("#scan-settings");
    const count = state.scanPages.length;
    $("#pages-count").textContent = count;
    const navCount = $("#nav-scan-count");
    navCount.textContent = count;
    navCount.classList.toggle("visible", count > 0);
    $("#btn-clear-pages").disabled = count === 0;
    card.classList.toggle("hidden", count === 0);
    settings.classList.toggle("hidden", count === 0);

    grid.innerHTML = state.scanPages.map((p, i) => `
      <div class="page-card" data-id="${p.id}">
        <div class="idx">${i + 1}</div>
        <img src="${p.thumb || ""}" alt="Page ${i + 1}">
        <div class="page-tools">
          <button class="icon-btn" data-act="rot-left" title="Pivoter à gauche">${svg("i-rot-left", 15)}</button>
          <button class="icon-btn" data-act="left" title="Déplacer">${svg("i-left", 15)}</button>
          <button class="icon-btn" data-act="right" title="Déplacer">${svg("i-right", 15)}</button>
          <button class="icon-btn" data-act="rot-right" title="Pivoter à droite">${svg("i-rot-right", 15)}</button>
          <button class="icon-btn danger" data-act="del" title="Supprimer">${svg("i-trash", 15)}</button>
        </div>
      </div>`).join("");

    $$(".page-card").forEach((cardEl) => {
      const id = cardEl.dataset.id;
      const page = state.scanPages.find((p) => p.id === id);
      cardEl.querySelectorAll("[data-act]").forEach((btn) => {
        btn.addEventListener("click", () => handlePageAction(page, btn.dataset.act));
      });
    });
  }

  function handlePageAction(page, action) {
    const index = state.scanPages.indexOf(page);
    if (action === "del") {
      state.scanPages.splice(index, 1);
      renderPages();
      refreshFab();
      return;
    }
    if (action === "left" && index > 0) {
      state.scanPages.splice(index - 1, 0, state.scanPages.splice(index, 1)[0]);
      renderPages();
      return;
    }
    if (action === "right" && index < state.scanPages.length - 1) {
      state.scanPages.splice(index + 1, 0, state.scanPages.splice(index, 1)[0]);
      renderPages();
      return;
    }
    if (action === "rot-left") page.rot -= 90;
    if (action === "rot-right") page.rot += 90;
    renderThumb(page);
  }

  let pageSeq = 0;
  async function addScanPages(fileList) {
    const files = Array.from(fileList).filter((f) => f.type.startsWith("image/"));
    if (!files.length) return;
    const room = 60 - state.scanPages.length;
    if (room <= 0) { setStatus($("#scan-status"), "error", "Limite de 60 pages atteinte."); return; }
    for (const file of files.slice(0, room)) {
      const page = { id: `p${++pageSeq}`, file, name: file.name || `page-${pageSeq}.jpg`, rot: 0, thumb: "" };
      state.scanPages.push(page);
      renderPages();
      renderThumb(page);
    }
    if (files.length > room) {
      setStatus($("#scan-status"), "info", `Seules ${room} page(s) ont été ajoutées (limite 60).`);
    } else {
      setStatus($("#scan-status"), null);
    }
    renderPages();
  }

  $("#scan-input").addEventListener("change", (e) => { addScanPages(e.target.files); e.target.value = ""; });
  $("#btn-pick-scan").addEventListener("click", () => $("#scan-input").click());
  bindDrop("#scan-drop", "#scan-input", addScanPages);
  $("#btn-clear-pages").addEventListener("click", () => {
    state.scanPages = [];
    $("#scan-results").innerHTML = "";
    setStatus($("#scan-status"), null);
    renderPages();
  });

  function bindDrop(dropSel, inputSel, handler) {
    const drop = $(dropSel);
    const input = $(inputSel);
    if (!drop || !input) return;
    drop.addEventListener("click", (e) => { if (e.target !== input) input.click(); });
    ["dragenter", "dragover"].forEach((evt) =>
      drop.addEventListener(evt, (e) => { e.preventDefault(); drop.classList.add("dragover"); }));
    ["dragleave", "drop"].forEach((evt) =>
      drop.addEventListener(evt, (e) => { e.preventDefault(); drop.classList.remove("dragover"); }));
    drop.addEventListener("drop", (e) => {
      if (e.dataTransfer.files.length) handler(e.dataTransfer.files);
    });
  }

  $("#opt-quality").addEventListener("input", (e) => { $("#quality-label").textContent = `${e.target.value} %`; });
  $("#opt-ocr").addEventListener("change", (e) => {
    $("#ocr-options").classList.toggle("hidden", !e.target.checked);
  });

  async function pageToFile(page) {
    const rot = ((page.rot % 360) + 360) % 360;
    if (rot === 0) return page.file;
    const canvas = await drawPage({ ...page, previewFilter: false }, 3200);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.94));
    return new File([blob], page.name.replace(/\.[^.]+$/, "") + "-rot.jpg", { type: "image/jpeg" });
  }

  $("#btn-scan").addEventListener("click", async () => {
    if (!state.scanPages.length || state.busy) return;
    $("#fab").classList.remove("show");
    const btn = $("#btn-scan");
    const status = $("#scan-status");
    state.busy = true;
    btn.disabled = true;
    btn.innerHTML = loadingMarkup("Numérisation en cours…");
    setStatus(status, null);
    $("#scan-results").innerHTML = "";

    try {
      const form = new FormData();
      for (const page of state.scanPages) {
        const file = await pageToFile(page);
        form.append("files", file, page.name.replace(/\.[^.]+$/, "") + ".jpg");
      }
      form.append("filter_mode", state.filter);
      form.append("crop", $("#opt-crop").checked ? "1" : "0");
      form.append("deskew", $("#opt-deskew").checked ? "1" : "0");
      form.append("page_size", $("#opt-page-size").value);
      form.append("orientation", $("#opt-orientation").value);
      form.append("margin", $("#opt-margin").value);
      form.append("quality", $("#opt-quality").value);
      const withOcr = $("#opt-ocr").checked;
      form.append("ocr_text", withOcr ? "1" : "0");
      form.append("ocr_output", $("#opt-ocr-output").value);

      const data = await api("/api/scan", form);
      setStatus(status, "success", `PDF créé${withOcr ? " avec OCR" : ""} — ${data.info.pages} page(s).`);
      renderResults($("#scan-results"), data);
      toast("success", "Document prêt : appuyez sur « Télécharger ».");
    } catch (err) {
      setStatus(status, "error", err.message);
      toast("error", err.message);
    } finally {
      state.busy = false;
      btn.disabled = false;
      btn.innerHTML = `${svg("i-scan")} Créer le PDF`;
      refreshFab();
    }
  });

  /* ------------------------------------------------------------- caméra */
  async function openCamera() {
    const modal = $("#camera-modal");
    modal.classList.add("open");
    setStatus($("#camera-message"), "info", "Initialisation de la caméra…");
    try {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error("Caméra non accessible dans ce contexte (HTTPS requis).");
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: state.camera.facing, width: { ideal: 1920 }, height: { ideal: 1440 } },
        audio: false,
      });
      state.camera.stream = stream;
      const video = $("#camera-video");
      video.srcObject = stream;
      await video.play().catch(() => {});
      setStatus($("#camera-message"), null);
    } catch (err) {
      setStatus($("#camera-message"), "error",
        `Impossible d'ouvrir la caméra : ${err.message}. Utilisez « Importer des images » : sur mobile, cela ouvre l'appareil photo.`);
    }
  }

  function closeCamera() {
    if (state.camera.stream) {
      state.camera.stream.getTracks().forEach((t) => t.stop());
      state.camera.stream = null;
    }
    $("#camera-modal").classList.remove("open");
  }

  // Sur mobile, l'appareil photo natif est plus fiable (et plus rapide) que getUserMedia
  const prefersNativeCamera =
    window.matchMedia("(pointer: coarse)").matches ||
    /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent);

  $("#btn-camera").addEventListener("click", () => {
    if (prefersNativeCamera) {
      $("#scan-camera-input").click();
    } else {
      openCamera();
    }
  });

  $("#scan-camera-input").addEventListener("change", (e) => {
    addScanPages(e.target.files);
    e.target.value = "";
    toast("success", "Photo ajoutée. Cadrez la page suivante quand vous voulez.");
  });
  $("#camera-close").addEventListener("click", closeCamera);
  $("#camera-modal").addEventListener("click", (e) => { if (e.target.id === "camera-modal") closeCamera(); });
  $("#camera-switch").addEventListener("click", async () => {
    state.camera.facing = state.camera.facing === "environment" ? "user" : "environment";
    if (state.camera.stream) state.camera.stream.getTracks().forEach((t) => t.stop());
    state.camera.stream = null;
    await openCamera();
    $("#camera-modal").classList.add("open");
  });
  $("#camera-capture").addEventListener("click", async () => {
    const video = $("#camera-video");
    if (!video.videoWidth) {
      setStatus($("#camera-message"), "error", "La caméra n'est pas encore prête.");
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.95));
    const file = new File([blob], `photo-${Date.now()}.jpg`, { type: "image/jpeg" });
    await addScanPages([file]);
    closeCamera();
  });

  /* ============================================================= CONVERT */
  const FORMATS = [
    { id: "pdf", label: "PDF", badge: "PDF", desc: "depuis Word, images, texte" },
    { id: "docx", label: "Word", badge: "DOC", desc: ".docx modifiable" },
    { id: "pptx", label: "PowerPoint", badge: "PPT", desc: "1 page = 1 diapo" },
    { id: "txt", label: "Texte", badge: "TXT", desc: ".txt brut" },
    { id: "html", label: "HTML", badge: "HTM", desc: "page web" },
    { id: "png", label: "Images PNG", badge: "PNG", desc: "une image par page" },
    { id: "jpg", label: "Images JPG", badge: "JPG", desc: "fichiers plus légers" },
  ];

  function renderFormats() {
    $("#formats-grid").innerHTML = FORMATS.map((f) => `
      <button class="format-card ${state.format === f.id ? "active" : ""}" data-format="${f.id}">
        <span class="ficon ${f.id}">${f.badge}</span>
        <span><b>${f.label}</b><small>${f.desc}</small></span>
      </button>`).join("");
    $$("#formats-grid .format-card").forEach((card) => {
      card.addEventListener("click", () => {
        state.format = card.dataset.format;
        renderFormats();
      });
    });
  }
  renderFormats();

  function renderFileList(containerSel, files, onRemove) {
    const container = $(containerSel);
    if (!files.length) { container.innerHTML = ""; return; }
    container.innerHTML = `<div class="results">${files.map((f, i) => `
      <div class="result">
        <div class="ficon ${iconFor(f.name)}">${iconFor(f.name).toUpperCase().slice(0, 4)}</div>
        <div class="meta"><b title="${f.name}">${f.name}</b><span>${fmtSize(f.size)}</span></div>
        <button class="icon-btn danger" data-rm="${i}" title="Retirer">${svg("i-trash", 16)}</button>
      </div>`).join("")}</div>`;
    container.querySelectorAll("[data-rm]").forEach((btn) => {
      btn.addEventListener("click", () => onRemove(Number(btn.dataset.rm)));
    });
    refreshFab();
  }

  function addFiles(bucket, fileList, listSel, clearSel) {
    const incoming = Array.from(fileList);
    state[bucket] = state[bucket].concat(incoming).slice(0, 30);
    renderFileList(listSel, state[bucket], (i) => {
      state[bucket].splice(i, 1);
      renderFileList(listSel, state[bucket], (j) => { state[bucket].splice(j, 1); });
      $(clearSel).disabled = state[bucket].length === 0;
    });
    $(clearSel).disabled = state[bucket].length === 0;
  }

  // liste de conversion
  const renderConvertList = () => renderFileList("#convert-list", state.convertFiles, (i) => {
    state.convertFiles.splice(i, 1);
    renderConvertList();
    $("#btn-clear-convert").disabled = state.convertFiles.length === 0;
  });
  $("#convert-input").addEventListener("change", (e) => {
    addFiles("convertFiles", e.target.files, "#convert-list", "#btn-clear-convert");
    e.target.value = "";
  });
  $("#btn-pick-convert").addEventListener("click", () => $("#convert-input").click());
  bindDrop("#convert-drop", "#convert-input", (files) => {
    addFiles("convertFiles", files, "#convert-list", "#btn-clear-convert");
  });
  $("#btn-clear-convert").addEventListener("click", () => {
    state.convertFiles = [];
    renderConvertList();
    $("#btn-clear-convert").disabled = true;
    $("#convert-results").innerHTML = "";
    setStatus($("#convert-status"), null);
  });

  $("#btn-convert").addEventListener("click", async () => {
    if (!state.convertFiles.length || state.busy) return;
    const btn = $("#btn-convert");
    const status = $("#convert-status");
    state.busy = true;
    btn.disabled = true;
    btn.innerHTML = loadingMarkup("Conversion en cours…");
    setStatus(status, null);
    $("#convert-results").innerHTML = "";
    try {
      const form = new FormData();
      state.convertFiles.forEach((f) => form.append("files", f, f.name));
      form.append("target", state.format);
      const data = await api("/api/convert", form);
      const label = FORMATS.find((f) => f.id === state.format)?.label || state.format.toUpperCase();
      setStatus(status, "success", `Conversion vers ${label} terminée.`);
      renderResults($("#convert-results"), data);
    } catch (err) {
      setStatus(status, "error", err.message);
    } finally {
      state.busy = false;
      btn.disabled = false;
      btn.innerHTML = `${svg("i-convert")} Convertir`;
    }
  });

  /* =============================================================== TOOLS */
  const TOOLS = [
    { id: "merge", icon: "i-merge", label: "Fusionner", desc: "Assembler plusieurs PDF", params: [], multiple: true, hint: "PDF — au moins 2 fichiers" },
    { id: "split", icon: "i-split", label: "Découper", desc: "Un PDF par page (ZIP)", params: [], multiple: false, hint: "Un PDF" },
    {
      id: "extract", icon: "i-scissors", label: "Extraire des pages", desc: "Garder une sélection", multiple: false, hint: "Un PDF",
      params: [{ key: "pages", label: "Pages à garder", type: "text", placeholder: "ex. 1-3,7", default: "" }],
    },
    {
      id: "compress", icon: "i-compress", label: "Compresser", desc: "Réduire le poids", multiple: false, hint: "Un PDF",
      params: [{
        key: "level", label: "Niveau", type: "select", default: "moyen",
        options: [["moyen", "Moyen — bon compromis"], ["fort", "Fort — poids minimal"]],
      }],
    },
    {
      id: "rotate", icon: "i-rot-right", label: "Pivoter", desc: "Corriger l'orientation", multiple: false, hint: "Un PDF",
      params: [
        { key: "angle", label: "Rotation", type: "select", default: "90", options: [["90", "90° horaire"], ["180", "180°"], ["270", "90° antihoraire"]] },
        { key: "pages", label: "Pages (vide = toutes)", type: "text", placeholder: "ex. 1,3-5", default: "" },
      ],
    },
    {
      id: "watermark", icon: "i-watermark", label: "Filigrane", desc: "Ajouter un texte", multiple: false, hint: "Un PDF",
      params: [{ key: "text", label: "Texte du filigrane", type: "text", default: "CONFIDENTIEL" }],
    },
    {
      id: "protect", icon: "i-lock", label: "Protéger", desc: "Mot de passe", multiple: false, hint: "Un PDF",
      params: [{ key: "password", label: "Mot de passe", type: "password", default: "" }],
    },
    {
      id: "unlock", icon: "i-unlock", label: "Déverrouiller", desc: "Retirer le mot de passe", multiple: false, hint: "Un PDF",
      params: [{ key: "password", label: "Mot de passe actuel", type: "password", default: "" }],
    },
    {
      id: "images", icon: "i-image", label: "PDF → Images", desc: "PNG ou JPG par page", multiple: false, hint: "Un PDF",
      params: [
        { key: "image_format", label: "Format", type: "select", default: "png", options: [["png", "PNG"], ["jpg", "JPG"]] },
        { key: "dpi", label: "Résolution", type: "select", default: "150", options: [["150", "150 DPI"], ["200", "200 DPI"], ["300", "300 DPI"]] },
      ],
    },
    { id: "images-to-pdf", icon: "i-file", label: "Images → PDF", desc: "Un PDF multipage", params: [], multiple: true, hint: "Images (JPG, PNG…)" },
  ];

  function currentTool() {
    return TOOLS.find((t) => t.id === state.tool);
  }

  function renderTools() {
    $("#tools-grid").innerHTML = TOOLS.map((t) => `
      <button class="tool-card ${state.tool === t.id ? "active" : ""}" data-tool="${t.id}">
        <span class="ticon">${svg(t.icon, 18)}</span>
        <b>${t.label}</b><small>${t.desc}</small>
      </button>`).join("");
    $$("#tools-grid .tool-card").forEach((card) => {
      card.addEventListener("click", () => {
        state.tool = card.dataset.tool;
        renderTools();
      });
    });

    const tool = currentTool();
    $("#tools-drop-hint").textContent = tool.hint;
    $("#tools-input").multiple = tool.multiple !== false;
    $("#tool-run-label").textContent = tool.label;
    $("#tools-params").innerHTML = (tool.params || []).map((p) => {
      if (p.type === "select") {
        return `<div class="field"><label>${p.label}</label><select data-param="${p.key}">
          ${p.options.map(([v, l]) => `<option value="${v}" ${v === p.default ? "selected" : ""}>${l}</option>`).join("")}
        </select></div>`;
      }
      return `<div class="field"><label>${p.label}</label>
        <input type="${p.type}" data-param="${p.key}" value="${p.default || ""}" placeholder="${p.placeholder || ""}"></div>`;
    }).join("");
  }
  renderTools();

  const renderToolsList = () => renderFileList("#tools-list", state.toolsFiles, (i) => {
    state.toolsFiles.splice(i, 1);
    renderToolsList();
    $("#btn-clear-tools").disabled = state.toolsFiles.length === 0;
  });
  $("#tools-input").addEventListener("change", (e) => {
    addFiles("toolsFiles", e.target.files, "#tools-list", "#btn-clear-tools");
    e.target.value = "";
  });
  $("#btn-pick-tools").addEventListener("click", () => $("#tools-input").click());
  bindDrop("#tools-drop", "#tools-input", (files) => {
    addFiles("toolsFiles", files, "#tools-list", "#btn-clear-tools");
  });
  $("#btn-clear-tools").addEventListener("click", () => {
    state.toolsFiles = [];
    renderToolsList();
    $("#btn-clear-tools").disabled = true;
    $("#tools-results").innerHTML = "";
    setStatus($("#tools-status"), null);
  });

  $("#btn-run-tool").addEventListener("click", async () => {
    if (!state.toolsFiles.length || state.busy) return;
    const tool = currentTool();
    if (tool.multiple && tool.id === "merge" && state.toolsFiles.length < 2) {
      setStatus($("#tools-status"), "error", "La fusion nécessite au moins deux PDF.");
      return;
    }
    const btn = $("#btn-run-tool");
    const status = $("#tools-status");
    state.busy = true;
    btn.disabled = true;
    btn.innerHTML = loadingMarkup("Traitement…");
    setStatus(status, null);
    $("#tools-results").innerHTML = "";
    try {
      const form = new FormData();
      state.toolsFiles.forEach((f) => form.append("files", f, f.name));
      form.append("action", tool.id);
      $$("#tools-params [data-param]").forEach((input) => form.append(input.dataset.param, input.value));
      const data = await api("/api/tools", form);
      setStatus(status, "success", `${tool.label} : terminé.`);
      renderResults($("#tools-results"), data);
    } catch (err) {
      setStatus(status, "error", err.message);
    } finally {
      state.busy = false;
      btn.disabled = false;
      btn.innerHTML = `${svg("i-tools")} <span id="tool-run-label">${tool.label}</span>`;
    }
  });

  /* ================================================================= OCR */
  const renderOcrList = () => renderFileList("#ocr-list", state.ocrFiles, (i) => {
    state.ocrFiles.splice(i, 1);
    renderOcrList();
    $("#btn-clear-ocr").disabled = state.ocrFiles.length === 0;
  });
  $("#ocr-input").addEventListener("change", (e) => {
    addFiles("ocrFiles", e.target.files, "#ocr-list", "#btn-clear-ocr");
    e.target.value = "";
  });
  $("#btn-pick-ocr").addEventListener("click", () => $("#ocr-input").click());
  bindDrop("#ocr-drop", "#ocr-input", (files) => {
    addFiles("ocrFiles", files, "#ocr-list", "#btn-clear-ocr");
  });
  $("#btn-clear-ocr").addEventListener("click", () => {
    state.ocrFiles = [];
    renderOcrList();
    $("#btn-clear-ocr").disabled = true;
    $("#ocr-results").innerHTML = "";
    setStatus($("#ocr-status"), null);
  });

  $("#btn-ocr").addEventListener("click", async () => {
    if (!state.ocrFiles.length || state.busy) return;
    const btn = $("#btn-ocr");
    const status = $("#ocr-status");
    state.busy = true;
    btn.disabled = true;
    btn.innerHTML = loadingMarkup("Analyse du texte… (peut prendre quelques secondes)");
    setStatus(status, null);
    $("#ocr-results").innerHTML = "";
    try {
      const form = new FormData();
      state.ocrFiles.forEach((f) => form.append("files", f, f.name));
      form.append("output", $("#ocr-output").value);
      form.append("page_range", $("#ocr-range").value);
      form.append("dpi", $("#ocr-dpi").value);
      const data = await api("/api/ocr", form);
      setStatus(status, "success",
        `OCR terminé : ${data.info.pages} page(s), ${(data.info.chars || 0).toLocaleString("fr-FR")} caractères reconnus.`);
      renderResults($("#ocr-results"), data);
    } catch (err) {
      setStatus(status, "error", err.message);
    } finally {
      state.busy = false;
      btn.disabled = false;
      btn.innerHTML = `${svg("i-ocr")} Lancer l'OCR`;
    }
  });

  /* ------------------------------------------------------------- départ */
  renderFileList("#convert-list", [], () => {});
  renderFileList("#tools-list", [], () => {});
  renderFileList("#ocr-list", [], () => {});
  renderPages();
  $$("[data-tab='scan']").forEach((b) => b.classList.add("active"));
})();
