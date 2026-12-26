import { locale, translate } from "../i18n.js";
// OCR de PDF : couche texte intégrée ou reconnaissance Vision (macOS), entièrement en local.

import {
  advanced, api, card, checkField, clear, dropzone, el, filesForm, fileLine, fmt, focusSection, icon,
  notice, selectField, textField, toast, toolHeader,
} from "../ui.js";
import { newDocuments } from "../imports.js";

const GUIDE = [
  el("h3", {}, translate("Choisir les pages")),
  el("p", {}, translate("Ajoutez les PDF dans l’ordre souhaité. Indiquez une plage de pages dans les options, par exemple 1-3,7. Le résultat contient uniquement du texte, sans la mise en page ni la notation musicale.")),
  el("h3", {}, translate("Numérisations")),
  el("p", {}, translate("Le texte intégré au PDF est extrait en priorité. Sur macOS, Vision lit les pages sans texte. Sélectionnez les langues présentes et corrigez l’orientation du scan avant de lancer la reconnaissance.")),
  el("h3", {}, translate("Relire les résultats")),
  el("p", {}, translate("Vérifiez les accents, les colonnes et les noms propres. Vous pouvez copier un extrait, récupérer chaque fichier texte ou télécharger le lot au format ZIP.")),
];

/** Langues proposées d'emblée (si le moteur les connaît), avant « + N autres ». */
const COMMON = ["fr-FR", "en-US", "de-DE", "it-IT", "es-ES"];
const DPI_OPTIONS = [["200", translate("200 DPI — rapide")], ["300", translate("300 DPI — recommandé")], ["400", translate("400 DPI — petits caractères")]];

let cssLoaded = false;


export function mount(root, ctx) {
  if (!cssLoaded) {
    document.head.append(el("link", { rel: "stylesheet", href: "/css/tools/ocr.css" }));
    cssLoaded = true;
  }
  const prefs = () => ctx.prefs?.ocr || {};
  let queue = [];
  let ocrOk = true;
  let statusKnown = false;
  let running = false;
  let currentJob = null;
  let vision = true;
  let available = [];     // codes Vision
  let selected = [];      // codes choisis, dans l'ordre
  let showAll = false;
  let langQuery = "";

  // ---------- Noms de langues en français ----------
  let names = null;
  try { names = new Intl.DisplayNames([locale], { type: "language" }); } catch (e) { names = null; }
  /** Nom court (« Allemand ») quand la langue n'existe qu'en une variante, sinon nom complet (« Portugais (Brésil) »). */
  const langName = (code) => {
    try {
      const baseCode = code.split("-")[0];
      const unique = available.filter((a) => a.split("-")[0] === baseCode).length <= 1;
      const n = names?.of(unique ? baseCode : code);
      return n ? `${n[0].toUpperCase()}${n.slice(1)}` : code;
    } catch (e) { return code; }
  };
  /** Code des préférences (« fr », « fr-FR ») → code disponible. */
  const resolve = (code) => {
    const c = String(code).trim().replace("_", "-");
    if (available.includes(c)) return c;
    const short = c.split("-")[0].toLowerCase();
    return available.find((a) => a.toLowerCase() === short || a.toLowerCase().startsWith(`${short}-`)) || null;
  };

  // ---------- En-tête ----------
  const [head, guide] = toolHeader({
    tool: "ocr",
    kicker: "Documents · OCR",
    title: translate("Extraire le texte des PDF"),
    lead: translate("Extrayez le texte intégré au PDF. Sur Mac, Vision peut aussi reconnaître les pages scannées."),
    input: ["PDF", "i-pdf"],
    output: [translate("Texte (.txt)"), "i-pdf"],
    guide: GUIDE,
  });
  const unavailable = el("div");

  // ---------- Documents ----------
  const queueBox = el("div", { class: "ocr-queue" });
  const drop = dropzone({
    title: translate("Déposer des PDF"),
    sub: translate("Un ou plusieurs documents · 100 Mio maximum par PDF"),
    accept: ".pdf",
    onFiles(files) {
      if (running) { toast(translate("Traitement en cours : attendez la fin pour ajouter des fichiers."), "err"); return; }
      const fresh = newDocuments(queue, files);
      const skipped = files.length - fresh.length;
      if (skipped) toast(skipped === 1 ? translate("Un PDF figure déjà dans la liste.") : translate`${skipped} PDF figurent déjà dans la liste.`);
      queue.push(...fresh);
      if (fresh.length) queueChanged();
    },
  });
  ctx.acceptFiles(drop.acceptFiles);
  const clearBtn = el("button", { class: "btn small ghost", type: "button" }, translate("Vider la liste"));
  clearBtn.addEventListener("click", () => { queue = []; queueChanged(); });

  function renderQueue() {
    startBtn.disabled = !queue.length || !ocrOk || !statusKnown || running;
    clearBtn.disabled = running || !queue.length;
    clearBtn.classList.toggle("hidden", !queue.length);
    docsCard.setStep(queue.length ? true : 1);
    clear(queueBox, queue.map((f) => fileLine({
      name: f.name, meta: fmt.bytes(f.size), ic: "i-pdf",
      extra: [el("button", { class: "btn ghost small", type: "button", disabled: running, "aria-label": translate`Retirer ${f.name}`,
        onclick: () => { queue = queue.filter((q) => q !== f); queueChanged(); } }, translate("Retirer"))],
    })));
    renderOutput();
  }

  // ---------- Langues ----------
  const langBox = el("div", { class: "lang", role: "group", "aria-label": translate("Langues du document") });
  const langSearch = el("input", { class: "input small lang-search", type: "search", placeholder: translate("Rechercher une langue…"), "aria-label": translate("Rechercher une langue") });
  langSearch.addEventListener("input", () => { langQuery = langSearch.value.trim().toLowerCase(); renderLangs(); });
  const langAllBox = el("div", { class: "lang lang-all" });
  const langHelp = el("div", { class: "field-help" });

  const chip = (code) => {
    const on = selected.includes(code);
    const b = el("button", { type: "button", class: on ? "on" : "", "aria-pressed": String(on), title: code, disabled: running }, langName(code));
    b.addEventListener("click", () => {
      selected = on ? selected.filter((c) => c !== code) : [...selected, code];
      renderLangs();
    });
    return b;
  };

  function renderLangs() {
    if (!available.length) {
      clear(langBox, el("span", { class: "muted" }, statusKnown ? translate("Aucune langue disponible.") : translate("Chargement des langues…")));
      langSearch.classList.add("hidden");
      clear(langAllBox);
      return;
    }
    const primary = [...selected, ...COMMON.filter((c) => available.includes(c) && !selected.includes(c))];
    const rest = available.filter((c) => !primary.includes(c));
    const more = el("button", { type: "button", class: "more", "aria-expanded": String(showAll) },
      showAll ? translate("Masquer la liste") : translate`+ ${rest.length} autres`);
    more.addEventListener("click", () => { showAll = !showAll; if (!showAll) { langQuery = ""; langSearch.value = ""; } renderLangs(); if (showAll) langSearch.focus(); });
    clear(langBox, primary.map(chip), rest.length ? more : null);
    langSearch.classList.toggle("hidden", !showAll);
    const filtered = rest
      .map((c) => [c, langName(c)])
      .filter(([c, n]) => !langQuery || n.toLowerCase().includes(langQuery) || c.toLowerCase().includes(langQuery))
      .sort((a, b) => a[1].localeCompare(b[1], locale));
    clear(langAllBox, showAll ? (filtered.length ? filtered.map(([c]) => chip(c)) : el("span", { class: "muted" }, translate("Aucune langue ne correspond."))) : null);
    langAllBox.classList.toggle("hidden", !showAll);
    langHelp.textContent = selected.length
      ? translate`${fmt.count(selected.length, translate("langue choisie"), translate("langues choisies"))}. Sélectionnez uniquement les langues présentes dans le document.`
      : translate("Aucune langue choisie : le français et l'anglais seront utilisés par défaut.");
  }

  // ---------- Options ----------
  const p0 = prefs();
  const deskew = checkField({ label: translate("Redresser les pages scannées de travers"), checked: p0.deskew ?? true, help: translate("Détecte l'inclinaison du scan (jusqu'à ±8°) et la corrige avant la reconnaissance.") });
  const clean = checkField({ label: translate("Nettoyer les pages"), checked: !!p0.clean, help: translate("Filtre médian contre les taches et la poussière, puis contraste et netteté renforcés.") });
  const bg = checkField({ label: translate("Supprimer l'arrière-plan (papier jauni, filigrane)"), checked: !!p0.bg, help: translate("Seuillage en noir et blanc pur. Peut effacer un texte très pâle.") });
  const force = checkField({ label: translate("Ignorer le texte déjà présent dans le PDF (forcer l'OCR)"), checked: !!p0.force, help: translate("Reconnaît toutes les pages comme des images, utile si la couche texte est corrompue. Les corrections ci-dessus ne s'appliquent qu'aux pages reconnues par OCR.") });
  const output = selectField({
    label: translate("Fichiers produits"),
    options: [["single", translate("Un fichier .txt par PDF")], ["merge", translate("Un seul .txt pour tous les PDF")]],
    value: p0.output === "merge" ? "merge" : "single",
    help: translate("En mode fusion, le nom du document et le nombre de pages précèdent chaque texte."),
  });
  const rotate = selectField({
    label: translate("Rotation des pages"),
    options: [["0", translate("Aucune")], ["90", translate("90° horaire")], ["180", "180°"], ["270", translate("90° anti-horaire")]],
    value: "0",
    help: translate("À utiliser quand le scan est couché ou à l'envers. S'applique à toutes les pages reconnues par OCR."),
  });
  const pages = textField({
    label: translate("Pages à traiter"),
    placeholder: translate("Toutes"),
    help: translate("Laissez ce champ vide pour traiter le document entier ou indiquez une sélection, par exemple 2,5,9-12."),
  });
  const dpi = selectField({
    label: translate("Résolution de rendu"),
    options: DPI_OPTIONS,
    value: "300",
    help: translate("Une résolution élevée aide à reconnaître les petits caractères et allonge le traitement."),
  });
  const setDpi = (v) => {
    const s = String(v ?? 300);
    dpi.setOptions(DPI_OPTIONS.some(([x]) => x === s) ? DPI_OPTIONS : [...DPI_OPTIONS, [s, translate`${s} DPI — réglage enregistré`]].sort((a, b) => a[0] - b[0]), false);
    dpi.set(s);
  };
  setDpi(p0.dpi);
  const optControls = [deskew, clean, bg, force, output, rotate, pages, dpi];

  function applyPrefs(p) {
    if (running) return;
    deskew.set(p.deskew ?? true); clean.set(!!p.clean); bg.set(!!p.bg); force.set(!!p.force);
    output.set(p.output === "merge" ? "merge" : "single");
    setDpi(p.dpi);
    if (available.length) {
      const fromPrefs = (p.langs || []).map(resolve).filter(Boolean);
      if (fromPrefs.length) selected = [...new Set(fromPrefs)];
      renderLangs();
    }
  }
  ctx.onPrefs?.((section, values) => { if (section === "ocr") applyPrefs(values || {}); });

  // ---------- Lancement ----------
  const startBtn = el("button", { class: "btn primary", type: "button", disabled: true });
  const cancel = el("button", { class: "btn", type: "button" }, translate("Arrêter après cette page"));
  cancel.addEventListener("click", async () => {
    const job = currentJob;
    if (!job) return;
    cancel.disabled = true;
    try {
      await api(`/api/ocr/jobs/${job}/cancel`, { method: "POST" });
      if (job === currentJob) cancel.textContent = translate("Arrêt demandé…");
    } catch (e) {
      if (job === currentJob) { cancel.disabled = false; toast(e.message, "err"); }
    }
  });
  const progressBox = el("div", { class: "ocr-progress hidden" });

  const setLocked = (on) => {
    running = on;
    optControls.forEach((c) => c.querySelectorAll("input, select, textarea").forEach((i) => { i.disabled = on; }));
    renderLangs();
    renderQueue();
  };

  startBtn.addEventListener("click", async () => {
    if (!queue.length || running || !statusKnown || !ocrOk) return;
    const pagesValue = pages.get().trim();
    const form = filesForm(queue, "files", {
      langs: selected.join(","), output: output.get(), rotate: rotate.get(), pages: pagesValue,
      dpi: dpi.get(), deskew: deskew.get(), clean: clean.get(), bg: bg.get(), force: vision && force.get(),
    });
    resetResults(translate("Traitement en cours…"));
    ctx.status(translate("Traitement en cours"));
    setLocked(true);
    drop.setBusy(translate("Traitement en cours : attendez la fin pour ajouter des fichiers."));
    try {
      const { job } = await api("/api/ocr/jobs", { form });
      currentJob = job;
      cancel.disabled = false;
      cancel.textContent = translate("Arrêter après cette page");
      renderOutput();
      await poll(job);
    } catch (e) {
      showError(e.message || String(e));
    } finally {
      drop.setBusy(false);
      currentJob = null;
      progressBox.classList.add("hidden");
      setLocked(false);
    }
  });

  function poll(job) {
    progressBox.classList.remove("hidden");
    renderProgress({ files: queue.length, done_files: 0 });
    return new Promise((resolve) => {
      const tick = async () => {
        try {
          const s = await api(`/api/ocr/jobs/${job}`);
          renderProgress(s);
          if (s.status === "error") {
            toast(s.error || translate("Échec du traitement"), "err");
            showError(s.error || translate("Échec du traitement."));
            resolve();
            return;
          }
          if (s.status === "done" || s.status === "cancelled") {
            renderResults(s);
            resolve();
            return;
          }
        } catch (e) {
          toast(e.message, "err");
          showError(e.message);
          resolve();
          return;
        }
        setTimeout(tick, 700);
      };
      tick();
    });
  }

  function renderProgress(s) {
    const files = s.files || 0;
    const page = s.pages ? translate`Page ${s.page || 0} sur ${s.pages}` : translate("Préparation");
    runningLabel.textContent = translate`${page} · PDF ${Math.min((s.done_files || 0) + 1, files)} sur ${files}`;
    const filePart = files ? ((s.done_files || 0) + (s.pages ? s.page / s.pages : 0)) / files : 0;
    clear(progressBox,
      el("div", { class: "row" },
        el("span", {}, s.file ? `${s.file} — page ${s.page || 0}/${s.pages || "?"}` : translate("Préparation…")),
        el("span", { class: "spacer" }),
        el("span", { class: "muted num" }, `${Math.min((s.done_files || 0) + 1, Math.max(files, 1))}/${fmt.count(files, translate("fichier"))}`)),
      el("div", { class: s.file ? "progress" : "progress indeterminate" }, el("span", { style: { width: `${Math.round(filePart * 100)}%` } })));
  }

  // ---------- Texte reconnu ----------
  let lastResults = null;
  let lastError = null;
  const resultsBox = el("div");
  const resultsSub = el("span");
  const runningLabel = el("span");
  const resultsActions = el("div", { class: "row" });
  const dl = (name) => `/api/ocr/download/${encodeURIComponent(name)}`;

  function resetResults(hint) {
    lastResults = lastError = null;
    resultsCard.setStep(2);
    clear(resultsActions);
    clear(resultsSub);
    clear(resultsBox, el("div", { class: "ocr-placeholder" }, hint));
  }

  function queueChanged() {
    resetResults(queue.length ? translate("Vérifiez les options puis lancez le traitement dans la barre du bas.")
      : translate("Ajoutez des PDF pour extraire le texte ou traiter les pages numérisées."));
    ctx.status(queue.length ? fmt.count(queue.length, translate("document en attente"), translate("documents en attente")) : "");
    renderQueue();
  }

  function showError(message) {
    lastError = message;
    clear(resultsBox, notice("err", message));
    ctx.status(translate("Échec de la dernière reconnaissance"));
  }

  function renderResults(s) {
    const results = s.results || [];
    const okResults = results.filter((r) => !r.error);
    const merged = okResults.length > 1 && okResults.every((r) => r.download === okResults[0].download);
    lastResults = { results, okResults, merged, archive: s.archive, cancelled: s.status === "cancelled" };
    resultsCard.setStep(okResults.length ? true : 2);
    const totalChars = okResults.reduce((n, r) => n + (r.chars || 0), 0);
    const totalPages = okResults.reduce((n, r) => n + (r.pages || 0), 0);
    resultsSub.textContent = okResults.length
      ? `${fmt.count(okResults.length, "document")} · ${fmt.count(totalPages, "page")} · ${fmt.num(s.elapsed, 1)} s`
      : s.status === "cancelled" ? translate("Traitement arrêté.") : translate("Aucun document n’a pu être traité.");
    clear(resultsActions, merged ? el("a", { class: "btn small primary", href: dl(okResults[0].download), download: "" }, icon("i-down", "sm"), translate("Télécharger le .txt fusionné")) : null);
    clear(resultsBox,
      s.status === "cancelled" ? notice("info", translate("Traitement arrêté. Les documents déjà terminés restent disponibles.")) : null,
      merged ? el("div", { class: "field-help" }, translate`${okResults.length} documents réunis dans un fichier texte.`) : null,
      results.map((r) => {
        if (r.error) return el("div", { class: "ocr-doc" }, notice("err", `${r.name} : ${r.error}`));
        const copy = el("button", { class: "btn small", type: "button" }, icon("i-copy", "sm"), translate("Copier"));
        copy.addEventListener("click", async () => {
          try { await navigator.clipboard.writeText(r.text || ""); toast(translate("Texte copié")); } catch (e) { toast(translate("Copie impossible : autorisez l'accès au presse-papiers."), "err"); }
        });
        return el("div", { class: "ocr-doc" },
          el("div", { class: "ocr-doc-head" },
            el("b", {}, r.name),
            el("span", { class: "meta" }, `${fmt.count(r.pages, "page")} · ${fmt.count(r.chars || 0, translate("caractère"))} · ${fmt.num(r.seconds, 1)} s`),
            el("span", { class: "sp" }), copy,
            merged ? null : el("a", { class: "btn small primary", href: dl(r.download), download: "" }, icon("i-down", "sm"), translate("Télécharger"))),
          el("pre", { class: `textout${r.text ? "" : " empty-text"}` }, r.text || translate("(aucun texte reconnu)")));
      }));
    if (s.status === "cancelled") toast(translate("Traitement arrêté."));
    else if (okResults.length) toast(translate`Reconnaissance terminée en ${fmt.num(s.elapsed, 1)} s`);
    else toast(translate("Aucun document n'a pu être traité."), "err");
    ctx.status(okResults.length
      ? `${fmt.count(okResults.length, translate("document traité"), translate("documents traités"))}, ${fmt.count(totalChars, translate("caractère"))}`
      : s.status === "cancelled" ? translate("Traitement arrêté") : translate("Aucun document traité"));
  }

  function renderOutput() {
    if (!statusKnown || !ocrOk || !queue.length) { ctx.output(null); return; }
    if (running) {
      clear(runningLabel, translate("Préparation des documents…"));
      ctx.output({ title: runningLabel, actions: currentJob ? [cancel] : [] });
      return;
    }
    const label = vision ? translate("Reconnaître le texte") : translate("Extraire le texte");
    startBtn.className = "btn primary";
    clear(startBtn, icon("i-ocr"), label);
    if (!lastResults && !lastError) {
      ctx.output({ title: fmt.count(queue.length, translate("document prêt"), translate("documents prêts")),
        sub: translate("Les documents sont traités sur cet ordinateur."), actions: [startBtn] });
      return;
    }
    const review = el("button", { class: "btn", type: "button", onclick: () => focusSection(resultsCard) }, translate("Voir le résultat"));
    if (lastError || !lastResults?.okResults.length) {
      const cancelled = lastResults?.cancelled;
      review.textContent = translate("Voir le détail");
      ctx.output({ title: cancelled ? translate("Traitement arrêté") : translate("Échec de l’extraction"),
        sub: lastError || translate("Vérifiez les documents et la plage de pages."), actions: [review, startBtn] });
      return;
    }
    const { results, okResults, merged, archive, cancelled } = lastResults;
    const total = okResults.reduce((n, r) => n + (r.chars || 0), 0);
    const nErr = results.length - okResults.length;
    const sub = okResults.map((r) => r.name).join(", ");
    const title = [cancelled ? translate("Traitement arrêté") : "", total ? fmt.count(total, translate("caractère")) : translate("Aucun texte détecté"),
      nErr ? translate`${nErr} en échec` : ""].filter(Boolean).join(" · ");
    startBtn.className = "btn";
    startBtn.textContent = translate("Relancer");
    let action;
    if (merged || okResults.length === 1) {
      action = el("a", { class: "btn primary", href: dl(okResults[0].download), download: "" }, icon("i-down"), merged ? translate("Télécharger le .txt fusionné") : translate("Télécharger le .txt"));
    } else {
      action = el("a", { class: "btn primary", href: dl(archive), download: "" }, icon("i-down"), translate("Télécharger le ZIP"));
    }
    ctx.output({ title, sub, actions: [startBtn, review, action] });
  }

  // ---------- Mise en page ----------
  const docsCard = card({
    step: 1, title: "Documents", icon: "i-pdf",
    sub: translate("Les fichiers sont traités dans l'ordre de la liste."),
    actions: [clearBtn],
    body: [
      drop,
      el("div", { class: "ocr-sec" }, queueBox),
      el("div", { class: "ocr-sec" }, el("span", { class: "field-label" }, translate("Langues du document")), langBox, langSearch, langAllBox, langHelp),
      el("div", { class: "ocr-sec ocr-opts" }, deskew, clean, bg, force),
      advanced(translate("Réglages fins"), el("div", { class: "stack" }, rotate, pages, dpi, output,
        el("button", { class: "link", type: "button", onclick: () => ctx.go("settings?section=ocr") }, translate("Tous les réglages →")))),
      progressBox,
    ],
  });
  const resultsCard = card({ step: 2, title: translate("Texte reconnu"), icon: "i-ocr", sub: resultsSub, actions: [resultsActions],
    body: resultsBox });

  clear(root, head, guide, unavailable, el("div", { class: "grid-2" }, docsCard, resultsCard));
  renderLangs();
  queueChanged();

  return api("/api/ocr/status").then((s) => {
    statusKnown = true;
    if (!s.available && s.text_layer) {
      vision = false;
      clear(unavailable, notice("info", translate("Extraction du texte intégré disponible. La reconnaissance des pages numérisées nécessite macOS Vision.")));
      force.set(false);
      for (const ctl of [rotate, deskew, clean, bg, force, dpi]) ctl.hidden = true;
      langBox.parentElement.hidden = true;
      renderQueue();
      return;
    }
    if (!s.available) {
      ocrOk = false;
      clear(unavailable, notice("warn", [el("strong", {}, translate("OCR indisponible. ")), translate`${s.reason || ""} Les autres outils restent utilisables.`]));
      renderLangs();
      renderQueue();
      return;
    }
    available = [...(s.languages || [])];
    const fromPrefs = (prefs().langs || []).map(resolve).filter(Boolean);
    selected = [...new Set(fromPrefs.length ? fromPrefs : (s.default || []).filter((c) => available.includes(c)))];
    renderLangs();
    renderQueue();
  }).catch((e) => {
    statusKnown = true;
    ocrOk = false;
    clear(unavailable, notice("err", translate`Impossible de vérifier le moteur OCR : ${e.message}`));
    renderLangs();
    renderQueue();
  });
}
