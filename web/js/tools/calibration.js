import { locale, translate } from "../i18n.js";
// Niveaux (calibration) : étape 1 = alignement LUFS (ex-Balance),
// étape 2 facultative = équilibre orchestral Korsakov/Lange (ex-OrchestraCal).
// Question de l'écran : « Quel gain donner à chaque piste ? »

import {
  advanced, api, badge, busy, card, clear, downloadUrl, dropzone, el, filesForm, fmt, icon, notice,
  segmented, selectField, sheetLabel, specControl, stats, switchCtl, toast, toolHeader, upload,
} from "../ui.js";
import { audioImportMessage } from "../imports.js";

const GUIDE = [
  el("h3", {}, translate("Choisir un niveau de référence")),
  el("p", {}, translate("Déposez un fichier audio par piste. Utilisez une piste de référence, la médiane des niveaux mesurés ou une cible fixe en LUFS. Les sons de moins de 400 ms sont mesurés en entier, sans seuil de sélection.")),
  el("h3", {}, translate("Équilibrer les pupitres")),
  el("p", {}, translate("Pour comparer les articulations d’un même instrument, commencez par le seul alignement des niveaux. Pour un orchestre, activez la pondération et vérifiez les instruments reconnus. Une piste sans correspondance garde une pondération neutre.")),
  el("h3", {}, translate("Lire le graphique")),
  el("p", {}, translate("Le cercle vide indique le niveau mesuré et le point plein le niveau prévu après correction. Le trait de référence marque la cible commune. Le tableau détaille la contribution de chaque étape au gain total.")),
  el("h3", {}, translate("Comprendre le plafond de crête")),
  el("p", {}, translate("Si une piste dépasse la limite, le calcul abaisse d’abord la cible commune. Lorsque le recul maximal est atteint, il réduit séparément le gain des pistes encore en excès. La mesure de crête couvre aussi l’attaque ignorée pour le calcul en LUFS.")),
  el("h3", {}, translate("Écouter et exporter")),
  el("p", {}, translate("Comparez la piste avant et après correction ou écoutez le tutti. La commande M exclut une piste du tutti, tout en conservant son fichier individuel. Le ZIP contient les pistes corrigées, les rapports et le tutti si au moins une piste est active.")),
  el("h3", {}, translate("Éviter une double correction")),
  el("p", {}, translate("Importez les fichiers calibrés ou appliquez les gains du rapport aux originaux. Les fichiers calibrés intègrent déjà ces gains.")),
];

/** Libellés plus parlants que ceux de /spec (l'aide du serveur est conservée). */
const LABELS = {
  mode: translate("Aligner sur"), reference: translate("Piste de référence"), fixed_lufs: translate("Cible fixe"), skip_ms: translate("Ignorer le début"),
  step2: translate("Équilibre orchestral"), table: translate("Table de poids"), lam: translate("Intensité de l'équilibre (λ)"),
  lam_estimate: translate("Intensité des poids estimés (λ)"), max_target_drop: translate("Recul max de la cible"), true_peak_limit: translate("Limite de crête (True Peak)"),
};
const KEY_LABELS = { trumpet: translate("Trompette"), trombone: "Trombone", tuba: "Tuba", horn: translate("Cor"), clarinet: translate("Clarinette"), oboe: translate("Hautbois"),
  flute: translate("Flûte"), bassoon: translate("Basson"), strings_section_full: translate("Cordes (pupitre complet)") };
const MODE_HELP = {
  reference: translate("Toutes les pistes prennent le niveau perçu de la piste choisie (en général l'articulation tenue)."),
  mean: translate("Toutes les pistes prennent le niveau médian du lot : une piste aberrante ne déplace pas la cible."),
  fixed: translate("Toutes les pistes visent la valeur saisie, quel que soit leur niveau d'origine."),
};
const isLong = (f) => /(^|[\s_-])(long|longs|sustain|sustains|tenue)($|[\s_-])/i.test(f.label);
const signedDb = (v) => (v === null || v === undefined ? "—" : `${fmt.num(v, 2, true)} dB`);
const plain = (s) => String(s).replace(/−/g, "-"); // texte copié : signe moins ASCII

let cssLoaded = false;

export function mount(root, ctx) {
  if (!cssLoaded) {
    cssLoaded = true;
    document.head.append(el("link", { rel: "stylesheet", href: "/css/tools/calibration.css" }));
  }

  let spec = null;
  let state = null;
  let report = null;
  let exportStatus = null;
  let exportTimer = null;
  let calibrating = false;
  let prefsChanged = false;   // réglages par défaut modifiés dans l'onglet Réglages pendant la session
  let autoRef = null;         // référence choisie d'office (articulation tenue)
  const controls = {};
  let view = "graph";
  try { view = localStorage.getItem("calibration.view") === "table" ? "table" : "graph"; } catch (e) { /* stockage indisponible */ }

  /** Référence réglée, si elle désigne bien un fichier du lot (sinon : premier fichier). */
  const validRef = () => (state?.files || []).some((f) => f.id === state.settings.reference) ? state.settings.reference : null;
  const label = (k) => LABELS[k] || spec?.parameters.find((p) => p.key === k)?.label || k;
  const param = (k) => spec?.parameters.find((p) => p.key === k);

  // =====================================================================
  // Lecteur partagé (A/B + tutti)
  // =====================================================================
  const audio = el("audio", { preload: "none" });
  let current = null; // {kind: "track"|"mix", id, which}
  const nowPlaying = el("div", { class: "cal-now" }, translate("Choisissez une piste (▶ sur une ligne) ou le tutti."));
  const playBtn = el("button", { class: "play", type: "button", "aria-label": translate("Lecture"), title: translate("Lecture / pause") }, icon("i-play"));
  const posRange = el("input", { type: "range", min: 0, max: 1, step: 0.01, value: 0, "aria-label": translate("Position de lecture"), disabled: true });
  const timeText = el("span", { class: "t" }, "0:00 / 0:00");
  const mmss = (s) => (Number.isFinite(s) ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "0:00");
  const abSwitch = segmented([["original", translate("Avant")], ["calibrated", translate("Après")]], "original", (which) => {
    if (which === "calibrated" && !state?.calibration) { toast(translate("Calibrez d'abord le lot pour écouter la version calibrée."), "err"); return false; }
    if (!current) return true;
    if (current.kind === "track" && which === "calibrated" && !state.files.find((f) => f.id === current.id)?.calibrated) {
      toast(translate("La version calibrée est indisponible. Consultez le rapport d’écriture."), "err");
      return false;
    }
    play({ ...current, which }, true, !audio.paused);
    return true;
  });
  abSwitch.title = translate("Avant = fichier d'origine, Après = fichier calibré ; la bascule garde la position de lecture.");

  const updatePlayIcon = () => {
    const on = !audio.paused && !!audio.getAttribute("src");
    clear(playBtn, icon(on ? "i-stop" : "i-play"));
    playBtn.setAttribute("aria-label", on ? "Pause" : translate("Lecture"));
  };
  window.addEventListener("suite:route", (event) => {
    if (event.detail !== "calibration") audio.pause();
  });
  audio.addEventListener("play", updatePlayIcon);
  audio.addEventListener("pause", updatePlayIcon);
  audio.addEventListener("ended", updatePlayIcon);
  audio.addEventListener("loadedmetadata", () => { posRange.max = audio.duration || 1; posRange.disabled = false; });
  audio.addEventListener("timeupdate", () => {
    if (document.activeElement !== posRange) posRange.value = audio.currentTime;
    timeText.textContent = `${mmss(audio.currentTime)} / ${mmss(audio.duration)}`;
  });
  posRange.addEventListener("input", () => { if (audio.getAttribute("src")) audio.currentTime = Number(posRange.value); });
  audio.addEventListener("error", async () => {
    if (!audio.getAttribute("src")) return;
    const source = audio.src;
    let msg = translate("Lecture impossible.");
    try {
      const r = await fetch(audio.src, { headers: { Range: "bytes=0-0" } });
      if (!r.ok) msg = (await r.json().catch(() => ({}))).detail || msg;
      else msg = translate("Lecture impossible : format non lu par ce navigateur.");
    } catch (e) { /* message générique */ }
    if (source !== audio.src) return;
    nowPlaying.textContent = msg;
    toast(msg, "err");
    updatePlayIcon();
  });

  playBtn.addEventListener("click", () => {
    if (audio.getAttribute("src")) {
      if (audio.paused) audio.play().catch(() => {}); else audio.pause();
      return;
    }
    const files = state?.files || [];
    if (!files.length) { toast(translate("Déposez d'abord des fichiers audio."), "err"); return; }
    const ref = files.find((f) => f.id === (state.calibration?.reference || validRef())) || files[0];
    play({ kind: "track", id: ref.id, which: ref.calibrated ? abSwitch.get() : "original" });
  });

  function stopAudio() {
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    current = null;
    posRange.value = 0;
    posRange.disabled = true;
    timeText.textContent = "0:00 / 0:00";
    nowPlaying.textContent = translate("Choisissez une piste (▶ sur une ligne) ou le tutti.");
    updatePlayIcon();
    markPlaying();
  }

  function play(target, keepTime = false, autoplay = true) {
    if (target.which === "calibrated" && !state?.calibration) { toast(translate("Calibrez d'abord le lot."), "err"); return; }
    const t = keepTime ? audio.currentTime : 0;
    current = target;
    abSwitch.set(target.which);
    const which = target.which === "calibrated" ? translate("après calibration") : translate("avant calibration");
    if (target.kind === "mix") {
      audio.src = `/api/calibration/mix?which=${target.which}&v=${state.mix_version}`;
      nowPlaying.textContent = translate`Tutti ${which} — génération possible de quelques secondes`;
      loadMixInfo(target.which);
    } else {
      const f = state.files.find((x) => x.id === target.id);
      audio.src = `/api/calibration/audio/${target.id}?which=${target.which}`;
      nowPlaying.textContent = `${f?.label ?? ""} — ${which}`;
    }
    posRange.disabled = true;
    audio.addEventListener("loadedmetadata", () => { if (t) audio.currentTime = Math.min(t, audio.duration || t); }, { once: true });
    if (autoplay) audio.play().catch(() => {}); else audio.load();
    markPlaying();
  }

  async function loadMixInfo(which) {
    try {
      for (let i = 0; i < 20; i++) {
        const info = await api(`/api/calibration/mix/info?which=${which}&v=${state.mix_version}`);
        if (current?.kind !== "mix" || current.which !== which) return; // l'utilisateur écoute autre chose
        if (info.ready) {
          nowPlaying.textContent = `Tutti ${which === "calibrated" ? translate("après") : translate("avant")} calibration · ${fmt.count(info.files, translate("piste"))} · ${fmt.dur(info.duration)}`
            + (info.attenuation_db ? translate` · atténuation globale ${fmt.db(info.attenuation_db)} (limite ${fmt.num(info.true_peak_limit_db, 1)} dBTP)` : translate(" · aucune atténuation"));
          return;
        }
        await new Promise((r) => setTimeout(r, 700));
      }
    } catch (e) { /* info facultative */ }
  }

  const tuttiBtn = el("button", { class: "btn", type: "button", title: translate("Toutes les pistes non muettes ensemble, version Avant ou Après selon la bascule.") }, icon("i-phones"), translate("Écouter le tutti"));
  tuttiBtn.addEventListener("click", () => {
    const which = abSwitch.get() === "calibrated" && state.calibration ? "calibrated" : "original";
    play({ kind: "mix", which });
  });
  const tuttiDl = el("button", { class: "btn ghost", type: "button", title: translate("Télécharge le tutti correspondant à la bascule Avant / Après (WAV 24 bits).") }, icon("i-down"));
  tuttiDl.setAttribute("aria-label", translate("Télécharger le tutti (WAV)"));
  tuttiDl.addEventListener("click", () => busy(tuttiDl, async () => {
    const which = abSwitch.get() === "calibrated" && state.calibration ? "calibrated" : "original";
    const url = `/api/calibration/mix/download?which=${which}&v=${state.mix_version}`;
    const head = await fetch(url, { headers: { Range: "bytes=0-0" } });
    if (!head.ok) throw new Error((await head.json().catch(() => ({}))).detail || translate("Tutti indisponible."));
    downloadUrl(url);
  }, ""));

  // =====================================================================
  // Réglages
  // =====================================================================
  let settingsTimer;
  let pending = {};
  let inflight = null;
  const settingsBusy = () => Object.keys(pending).length > 0 || !!inflight;

  function pushSettings(patch) {
    Object.assign(pending, patch); // plusieurs réglages modifiés coup sur coup : tous envoyés ensemble
    clearTimeout(settingsTimer);
    settingsTimer = setTimeout(flushSettings, 120);
  }

  async function flushSettings() {
    clearTimeout(settingsTimer);
    while (inflight) { try { await inflight; } catch (e) { /* traité par l'appel d'origine */ } }
    if (!Object.keys(pending).length) return;
    const body = pending;
    pending = {};
    inflight = api("/api/calibration/settings", { json: body });
    try {
      const s = await inflight;
      inflight = null;
      state = s;
    } catch (e) {
      inflight = null;
      toast(e.message, "err");
    }
    if (!settingsBusy()) render(); // sinon un autre envoi suit : on attend sa réponse
  }

  function currentSettings() {
    const out = {};
    for (const [k, c] of Object.entries(controls)) out[k] = c.get();
    return out;
  }

  const calibrateBtn = el("button", { class: "btn primary", type: "button", disabled: true }, translate("Calibrer"));
  calibrateBtn.addEventListener("click", () => doCalibrate(calibrateBtn));

  async function doCalibrate(button) {
    if (calibrating) return;
    calibrating = true;
    render();
    await busy(button, async () => {
      clearTimeout(settingsTimer);
      pending = {};
      while (inflight) { try { await inflight; } catch (e) { /* déjà signalé */ } }
      const r = await api("/api/calibration/calibrate", { json: currentSettings() });
      report = { calibration: r.calibration, report: r.report, daw: r.daw };
      state = r.state;
      const c = r.calibration;
      toast(c.complete ? `${fmt.count(c.written, translate("fichier calibré"), translate("fichiers calibrés"))}` : translate`${fmt.count(c.failures.length, translate("fichier"))} en échec`, c.complete ? "" : "err");
      if (current && !audio.paused) play(current, true); else if (current) stopAudio();
      if (!current) abSwitch.set("calibrated");
    }, translate("Calibration…"));
    calibrating = false;
    render();
    watchExport();
  }

  // ---- contrôles
  const modeSeg = segmented([["reference", translate("Piste de référence")], ["mean", translate("Médiane")], ["fixed", translate("LUFS fixes")]], "reference", (v) => {
    pushSettings({ mode: v });
    updateVisibility();
    if (v === "reference") suggestReference();
  });
  controls.mode = { node: modeSeg, get: () => modeSeg.get(), set: (v) => modeSeg.set(v) };
  const modeHelp = el("div", { class: "field-help", style: { marginTop: "6px" } });

  const refSelect = selectField({ label: LABELS.reference, help: translate("Son niveau mesuré devient la cible de toutes les pistes. Une articulation tenue (Long, Sustain) est choisie d'office si elle existe."),
    options: [["", translate("Premier fichier (ordre alphabétique)")]], value: "", onChange: (v) => { autoRef = null; pushSettings({ reference: v || null }); } });
  controls.reference = { node: refSelect, get: () => refSelect.get() || null, set: (v) => refSelect.set(v || ""), input: true };

  const step2Switch = switchCtl(true, (v) => { pushSettings({ step2: v }); updateVisibility(); }, LABELS.step2);
  controls.step2 = { node: step2Switch, get: () => step2Switch.get(), set: (v) => step2Switch.set(v) };
  const step2Text = el("p");

  const tableSeg = segmented([["forte", "Forte"], ["piano", "Piano"]], "forte", (v) => pushSettings({ table: v }));
  controls.table = { node: tableSeg, get: () => tableSeg.get(), set: (v) => tableSeg.set(v) };
  const tableHelp = el("div", { class: "field-help", style: { marginTop: "4px" } });
  const tableField = el("div", { class: "field" }, el("span", { class: "field-label" }, LABELS.table), el("div", {}, tableSeg), tableHelp);

  const fixedBox = el("div", { class: "cal-sub" });
  const lamBox = el("div", { class: "cal-sub" });
  const percBox = el("div", { class: "cal-sub" });
  const fineBox = el("div", { class: "fields" });
  const staleBox = el("div");

  function makeSpec(key, host) {
    const p = param(key);
    if (!p) return null;
    const node = specControl({ ...p, label: LABELS[key] || p.label }, state.settings[key], (v) => {
      pushSettings({ [key]: v });
      updateVisibility();
    });
    controls[key] = { node, get: () => node.get(), set: (v) => node.set(v), input: true };
    host?.append(node);
    return node;
  }

  function buildSettings() {
    clear(fixedBox); clear(lamBox); clear(percBox); clear(fineBox);
    makeSpec("fixed_lufs", fixedBox);
    makeSpec("lam", lamBox);
    makeSpec("perc_offset", percBox);
    makeSpec("perc_offset_db", percBox);
    for (const k of ["skip_ms", "lam_estimate", "crest_comp", "crest_comp_amount",
                     "max_target_drop", "true_peak_limit"]) makeSpec(k, fineBox);
    tableHelp.textContent = param("table")?.help || "";
    updateVisibility();
  }

  function updateVisibility() {
    const mode = controls.mode.get();
    refSelect.classList.toggle("hidden", mode !== "reference");
    fixedBox.classList.toggle("hidden", mode !== "fixed");
    modeHelp.textContent = MODE_HELP[mode] || "";
    const s2 = controls.step2.get();
    tableField.classList.toggle("disabled", !s2);
    for (const k of ["lam", "lam_estimate"]) controls[k]?.node.classList.toggle("disabled", !s2);
    const po = s2 && controls.perc_offset?.get();
    controls.perc_offset?.node.classList.toggle("disabled", !s2);
    controls.perc_offset_db?.node.classList.toggle("disabled", !po);
    // la compensation des attaques est indépendante de l'étape 2
    const cc = controls.crest_comp?.get();
    controls.crest_comp_amount?.node.classList.toggle("disabled", !cc);
  }

  function syncControls() {
    if (!state) return;
    const files = state.files || [];
    refSelect.setOptions([["", translate("Premier fichier (ordre alphabétique)")], ...files.map((f) => [f.id,
      f.id === autoRef ? translate`${f.label} (articulation tenue, choisie d'office)` : isLong(f) ? translate`${f.label} (articulation tenue)` : f.label])]);
    if (settingsBusy()) { updateVisibility(); return; } // une modification est en route : ne pas l'écraser
    for (const [k, c] of Object.entries(controls)) {
      const v = state.settings[k];
      if (c.input && c.node.contains(document.activeElement)) continue; // ne pas écraser une saisie en cours
      if (k === "reference") c.set(validRef() || "");
      else if (v !== undefined && v !== null) c.set(v);
    }
    updateVisibility();
  }

  // Référence par défaut : l'articulation tenue (« Long », « Sustain ») si elle existe,
  // plutôt que le premier fichier par ordre alphabétique. Une référence déjà choisie est conservée.
  async function suggestReference() {
    if (!state) return;
    try {
      await flushSettings();
      if (state.settings.mode !== "reference" || validRef()) return;
      const pick = state.files.find(isLong);
      if (!pick) return;
      state = await api("/api/calibration/settings", { json: { reference: pick.id } });
      autoRef = pick.id;
      render();
      toast(translate`Référence : « ${pick.label} » (articulation tenue). Modifiable dans les réglages.`);
    } catch (e) { /* le premier fichier reste la référence */ }
  }

  // =====================================================================
  // Fichiers
  // =====================================================================
  const rejectedFiles = el("div", { class: "stack", role: "alert", hidden: true });
  const drop = dropzone({
    title: translate("Déposer des fichiers audio"),
    sub: translate("AIFF, WAV, FLAC ou MP3 · une piste ou une articulation par fichier"),
    accept: ".aif,.aiff,.wav,.flac,.mp3",
    compact: true,
    onFiles: (files) => sendFiles(files),
  });
  ctx.acceptFiles(drop.acceptFiles);

  async function sendFiles(files) {
    rejectedFiles.hidden = true;
    const MEASURE = translate`Mesure de ${fmt.count(files.length, translate("fichier"))} (LUFS, True Peak)…`;
    drop.setBusy(translate("Envoi…"), 0);
    try {
      const r = await upload("/api/calibration/upload", filesForm(files), (f, sent, total) =>
        drop.setBusy(f < 1 ? translate`Envoi : ${fmt.bytes(sent || 0)} / ${fmt.bytes(total || 0)}` : MEASURE, f < 1 ? f : undefined));
      clear(rejectedFiles, r.rejected.map(x => notice("err", `« ${x.name} » — ${audioImportMessage(x.error)}`)));
      rejectedFiles.hidden = !r.rejected.length;
      // Le serveur ne réinitialise la calibration que si au moins une source est ajoutée.
      if (!r.accepted.length) return;
      state = r.state;
      report = null;
      if (current?.which === "calibrated") stopAudio();
      render();
      await suggestReference();
      toast(`${fmt.count(r.accepted.length, translate("fichier ajouté"), translate("fichiers ajoutés"))}`);
      watchExport(); // un nouveau lot invalide le ZIP précédent
    } catch (e) { toast(e.message, "err"); } finally { drop.setBusy(false); }
  }

  const clearBtn = el("button", { class: "btn small ghost danger", type: "button" }, translate("Tout vider"));
  clearBtn.addEventListener("click", async () => {
    if (!confirm(translate("Retirer tous les fichiers et la calibration en cours ?"))) return;
    try {
      state = await api("/api/calibration/clear", { method: "POST" });
    } catch (e) { toast(e.message, "err"); return; }
    report = null;
    autoRef = null;
    rejectedFiles.hidden = true;
    stopAudio();
    if (prefsChanged) { prefsChanged = false; await applyPrefDefaults(); }
    render();
    watchExport();
  });

  const viewSeg = segmented([["graph", translate("Graphique")], ["table", translate("Tableau détaillé")]], view, (v) => {
    view = v;
    try { localStorage.setItem("calibration.view", v); } catch (e) { /* stockage indisponible */ }
    renderLevels();
  });

  const levelsBox = el("div");
  const filesNotes = el("div", { class: "stack" });

  // ---- boutons discrets d'une ligne : écouter, muet, télécharger
  function rowActions(f) {
    const playB = el("button", { class: "btn ghost small", type: "button", title: translate("Écouter dans le lecteur (bascule Avant / Après à droite)"), "aria-label": translate`Écouter ${f.label}` }, icon("i-play"));
    playB.addEventListener("click", () => play({ kind: "track", id: f.id, which: f.calibrated ? abSwitch.get() : "original" }));
    const muteB = el("button", { class: `btn ghost small mute${f.muted ? " on" : ""}`, type: "button", "aria-pressed": String(!!f.muted),
      title: f.muted ? translate("Piste muette : hors du tutti. Cliquer pour la réintégrer") : translate("Retirer cette piste du tutti (son gain ne change pas)") }, "M");
    muteB.addEventListener("click", async () => {
      muteB.disabled = true;
      try {
        const r = await api("/api/calibration/mute", { json: { id: f.id, muted: !f.muted } });
        f.muted = !f.muted;
        state.mix_version = r.mix_version;
        if (r.export) exportStatus = r.export;
      } catch (e) {
        toast(e.message, "err");
        try { state = await api("/api/calibration/state"); } catch (e2) { /* serveur injoignable */ }
      }
      render();
      setTimeout(watchExport, 700); // l'export est relancé côté serveur après 0,5 s
    });
    const dl = f.calibrated
      ? el("a", { class: "btn ghost small", href: `/api/calibration/download/${f.id}`, download: "", title: translate("Télécharger le fichier calibré"), "aria-label": translate`Télécharger ${f.label} calibré` }, icon("i-down"))
      : el("span", { class: "btn ghost small", style: { visibility: "hidden" } });
    return el("div", { class: "cal-act" }, playB, muteB, dl);
  }

  function flagsOf(f) {
    const flags = [];
    const ref = state.calibration ? state.calibration.reference
      : state.settings.mode === "reference" ? (validRef() || state.files[0]?.id) : null;
    const refMode = (state.calibration?.settings.mode ?? state.settings.mode) === "reference";
    if (refMode && ref === f.id) flags.push(el("span", { title: translate("Piste de référence : son niveau sert de cible") }, badge(translate("référence"), "accent")));
    if (f.fallback) flags.push(el("span", { title: translate("Fichier de moins de 400 ms : mesure par repli non gaté") }, badge("court")));
    if (f.peak_limited) flags.push(el("span", { title: translate("Gain réduit pour respecter la limite de True Peak") }, badge(translate("plafonné"), "warn")));
    if (f.error) flags.push(el("span", { title: f.error }, badge(translate("échec"), "err")));
    return flags;
  }

  const beforeOf = (f) => (state.calibration && f.calibration ? f.calibration.lufs_before : f.measured ? f.lufs : null);

  function renderLevels() {
    const files = state?.files || [];
    if (!files.length) { clear(levelsBox); return; }
    if (view === "table") { clear(levelsBox, detailTable(files)); return; }
    const cal = state.calibration;
    // échelle LUFS d'après les données (silence à −120 LUFS exclu), bornes arrondies à 6 dB
    const vals = [];
    for (const f of files) {
      const b = beforeOf(f);
      if (b != null && b > -100) vals.push(b);
      if (f.lufs_after != null && f.lufs_after > -100) vals.push(f.lufs_after);
    }
    if (cal?.target != null) vals.push(cal.target);
    // 1 dB de marge : un point ne colle jamais au bord du graphique
    let lo = vals.length ? Math.floor((Math.min(...vals) - 1) / 6) * 6 : -36;
    let hi = vals.length ? Math.min(0, Math.ceil((Math.max(...vals) + 1) / 6) * 6) : -6;
    while (hi - lo < 12) { if (hi < 0) hi += 6; if (hi - lo < 12) lo -= 6; }
    const stepDb = hi - lo > 48 ? 12 : 6;
    const ticks = [];
    for (let v = lo; v <= hi + 1e-9; v += stepDb) ticks.push(v);
    const pct = (v) => Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100));
    const pos = (v) => `${pct(v)}%`;

    const scale = el("div", { class: "lv-scale" }, el("span"),
      el("div", { class: "cal-ticks" }, ticks.map((v, i) => el("span", { style: { left: pos(v) } }, i === 0 ? `${fmt.num(v, 0)} LUFS` : fmt.num(v, 0)))),
      el("span", { class: "gl" }, "gain"), el("span"));

    const rows = files.map((f) => {
      const before = beforeOf(f);
      const after = f.lufs_after;
      const track = el("div", { class: "track" }, el("div", { class: "axis" }),
        ticks.slice(1, -1).map((v) => el("div", { class: "grid-line", style: { left: pos(v) } })));
      if (before != null && after != null) {
        const a = Math.min(pct(before), pct(after));
        const b = Math.max(pct(before), pct(after));
        track.append(el("div", { class: "move", style: { left: `${a}%`, width: `${b - a}%` } }));
      }
      if (cal?.target != null) track.append(el("div", { class: "target", style: { left: pos(cal.target) }, title: translate`Cible : ${fmt.num(cal.target, 2)} LUFS` }));
      if (before != null) track.append(el("div", { class: "before", style: { left: pos(before) }, title: translate`Avant : ${fmt.num(before, 2)} LUFS` }));
      else track.append(el("div", { class: "before pending", style: { left: "0%" }, title: translate("Mesure en cours…") }));
      if (after != null) track.append(el("div", { class: "after", style: { left: pos(after) }, title: translate`Après : ${fmt.num(after, 2)} LUFS` }));
      const meta = [fmt.dur(f.duration), channelLabel(f.channels),
        before != null ? `${fmt.num(before, 1)}${after != null ? ` → ${fmt.num(after, 1)}` : ""} LUFS` : translate("mesure…")].join(" · ");
      return el("div", { class: `lv${f.muted ? " muted" : ""}`, "data-id": f.id },
        el("div", { class: "lname" }, el("b", {}, f.label), el("div", { class: "lmeta" }, meta),
          flagsOf(f).length ? el("div", { class: "flags" }, flagsOf(f)) : null),
        track,
        el("div", { class: `gain${f.gain_db == null ? " none" : ""}`, title: translate("Correction à ajouter au gain d’origine") }, signedDb(f.gain_db)),
        rowActions(f));
    });

    let targetText = null;
    if (cal) {
      const m = cal.settings.mode;
      const what = m === "reference" ? (cal.reference_label || translate("référence")) : m === "fixed" ? translate("valeur fixe") : translate("médiane du lot");
      targetText = translate`cible : ${what}, ${fmt.num(cal.target, 1)} LUFS${cal.target_drop_db ? translate` (recul de ${fmt.num(cal.target_drop_db, 1)} dB)` : ""}`;
    }
    clear(levelsBox, el("div", { class: "cal-levels" }, scale, el("div", {}, rows)),
      el("div", { class: "legend cal-legend" },
        el("span", {}, el("i", { class: "l-before" }), translate("avant (mesuré)")),
        cal ? el("span", {}, el("i", { class: "l-after" }), translate("après (fichier calibré)")) : null,
        cal ? el("span", {}, el("i", { class: "l-target" }), targetText) : el("span", { class: "muted" }, translate("Lancez la calibration pour comparer les niveaux avant et après correction."))),
      cal?.settings.step2 ? el("div", { class: "field-help", style: { marginTop: "6px" } },
        translate("Avec l'équilibre orchestral, chaque piste finit à « cible + son gain d'équilibre » : le point « après » s'écarte volontairement du trait de cible.")) : null);
  }

  function weightChip(f) {
    const w = f.weight;
    if (!w) return "—";
    const title = [w.label, w.reason, w.basis].filter(Boolean).join(" — ");
    if (w.neutral) return el("span", { title }, badge(translate("neutre"), ""));
    return el("span", { title }, badge(`${w.key} · ${fmt.num(w.weight, 2)}`, w.estimate ? "warn" : "accent"));
  }

  function channelLabel(channels) {
    return channels === 1 ? "mono" : channels === 2 ? translate("stéréo") : channels ? translate`${channels} canaux` : translate("mesure en cours");
  }

  function gainCell(v) {
    if (v === null || v === undefined) return el("span", { class: "muted" }, "—");
    const color = v > 0.05 ? "var(--ok)" : v < -0.05 ? "var(--ink)" : "var(--muted)";
    return el("span", { class: "num", style: { color } }, fmt.num(v, 2, true));
  }

  function detailTable(files) {
    const cal = state.calibration;
    const step2 = cal ? cal.settings.step2 : state.settings.step2;
    const crest = cal ? cal.settings.crest_comp : state.settings.crest_comp;
    const head = [translate("Fichier"), translate("Poids"), translate("LUFS avant"), translate("Ét. 1"), translate("Ét. 2"), ...(crest ? [translate("Attaques")] : []), translate("Gain total"), translate("LUFS après"), translate("Crête après"), ""];
    const titles = {
      [translate("Ét. 1")]: translate("Gain d'alignement LUFS (dB)"), [translate("Ét. 2")]: translate("Gain d'équilibre orchestral (dB)"),
      [translate("Attaques")]: translate("Atténuation des attaques (dB)"), [translate("Gain total")]: translate("Correction totale à appliquer à l’original, en dB"), [translate("LUFS après")]: translate("Loudness du fichier calibré"),
      [translate("Crête après")]: translate("True Peak du fichier calibré (dBTP)"), [translate("Poids")]: translate("Clé de la table de poids reconnue dans le nom (orange = estimé)"),
    };
    const rows = files.map((f) => el("tr", { class: f.muted ? "muted-row" : "" },
      el("td", {}, el("div", { class: "name" }, f.label),
        el("div", { class: "row", style: { gap: "4px", marginTop: "2px" } },
          el("span", { class: "muted", style: { fontSize: "11.5px" } }, `${fmt.dur(f.duration)} · ${channelLabel(f.channels)}`), flagsOf(f))),
      el("td", {}, step2 ? weightChip(f) : el("span", { class: "muted" }, "—")),
      el("td", { class: "r num" }, beforeOf(f) != null ? fmt.num(beforeOf(f), 2) : "…"),
      el("td", { class: "r" }, gainCell(f.gain1_db)),
      el("td", { class: "r" }, step2 ? gainCell(f.gain2_db) : el("span", { class: "muted" }, "—")),
      crest ? el("td", { class: "r" }, gainCell(f.calibration?.crest_comp_db)) : null,
      el("td", { class: "r", style: { fontWeight: 600 } }, gainCell(f.gain_db)),
      el("td", { class: "r num" }, fmt.num(f.lufs_after, 2)),
      el("td", { class: "r num" }, fmt.num(f.calibration?.peak_after, 2)),
      el("td", { class: "r" }, rowActions(f))));
    return el("div", { class: "table-wrap" }, el("table", { class: "table" },
      el("thead", {}, el("tr", {}, head.map((h, i) => el("th", { class: i >= 2 && i < head.length - 1 ? "r" : "", title: titles[h] || null }, h)))),
      el("tbody", {}, rows)));
  }

  function markPlaying() {
    levelsBox.querySelectorAll(".lv").forEach((n) => n.classList.toggle("playing", current?.kind === "track" && n.dataset.id === current.id));
  }

  function renderFilesNotes() {
    const items = [];
    const previous = state.export?.previous;
    if (previous && !state.calibration) {
      const date = new Date(previous.created_at).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" });
      const link = el("a", { class: "link", download: "", href: `/api/calibration/export/download?revision=${encodeURIComponent(previous.revision)}` },
        translate`Télécharger le ZIP du ${date} (${fmt.bytes(previous.size)})`);
      items.push(notice("info", el("span", {}, link, translate(". Le prochain export réussi remplacera cette archive."))));
    }
    if (state.weights_error) items.push(notice("err", translate`Table de poids illisible : ${state.weights_error}`));
    for (const f of state.calibration?.failures || []) items.push(notice("err", `${f.name} — ${audioImportMessage(f.error)}`));
    if (state.calibration?.drop_limited) items.push(notice("warn", translate("Le recul max de la cible est atteint : certaines pistes sont plafonnées individuellement (pastille « plafonné »).")));
    clear(filesNotes, items);
    filesNotes.classList.toggle("hidden", !items.length);
  }

  /** Instruments reconnus d'après les noms (table courante). */
  function recognition() {
    const files = state?.files || [];
    const keys = new Map();
    let unknown = 0;
    for (const f of files) {
      const w = f.weight;
      if (!w || w.neutral) { unknown++; continue; }
      keys.set(w.key, w.label || KEY_LABELS[w.key] || w.key);
    }
    return { n: files.length, keys, unknown };
  }

  function filesSub() {
    const { n, keys, unknown } = recognition();
    if (!n) return translate("Indiquez l’instrument dans le nom du fichier, par exemple « Violin_Long.aiff ».");
    const parts = [translate`${n} fichier${n > 1 ? "s" : ""}`];
    if (keys.size === 1) parts.push(translate`instrument reconnu : ${[...keys.values()][0].toLowerCase()}`);
    else if (keys.size > 1) parts.push(translate`${keys.size} instruments reconnus`);
    if (unknown) parts.push(translate`${unknown} non reconnu${unknown > 1 ? "s" : ""}`);
    return parts.join(" · ");
  }

  function step2Explain() {
    const base = translate("Ajoute l'écart classique entre familles (Korsakov/Lange) : en tutti, une trompette sonne plus fort qu'une flûte. Utile pour un orchestre complet ; inutile pour les articulations d'un seul instrument.");
    const { n, keys, unknown } = recognition();
    if (!n) return base;
    let here;
    if (keys.size === 0) here = translate("Inutile ici : aucun instrument n'est reconnu dans les noms de fichiers (gain d'équilibre 0 dB).");
    else if (keys.size === 1) here = translate`Inutile ici : les ${n > 1 ? translate`${n} fichiers` : translate("fichiers")} sont le même instrument (${[...keys.values()][0].toLowerCase()})${unknown ? translate` ou non reconnus` : ""}.`;
    else here = translate`Utile ici : ${keys.size} instruments différents reconnus${unknown ? translate` ; ${unknown} fichier${unknown > 1 ? "s" : ""} non reconnu${unknown > 1 ? "s" : ""} reste${unknown > 1 ? "nt" : ""} à 0 dB` : ""}.`;
    return `${base} ${here}`;
  }

  function renderStale() {
    if (!state.calibration || !state.stale) { clear(staleBox); staleBox.classList.add("hidden"); return; }
    staleBox.classList.remove("hidden");
    clear(staleBox, notice("warn", [el("b", {}, translate("Réglages modifiés depuis la dernière calibration")),
      translate` (${(state.stale_reasons || []).map(label).join(", ")}). Les gains, le graphique et les fichiers corrigés correspondent encore aux anciens réglages : cliquez « Calibrer » pour les mettre à jour.`]));
  }

  // =====================================================================
  // Aside : gains pour Logic, résumé des cibles
  // =====================================================================
  const logicBox = el("div");
  const copyLink = el("button", { class: "link", type: "button" }, translate("Copier"));
  copyLink.addEventListener("click", () => copyGains());

  function gainsText() {
    if (!report?.daw?.length) return null;
    const lines = [translate("Gains à appliquer aux originaux dans Logic Pro (Utility → Gain), en dB")];
    for (const d of report.daw) lines.push(`${sheetLabel(d.file)}\t${plain(fmt.num(d.gain_db, 2, true))}`);
    return lines.join("\n");
  }

  async function copyGains() {
    const text = gainsText();
    if (!text) { toast(translate("Calibrez d'abord le lot pour obtenir les gains."), "err"); return; }
    try {
      await navigator.clipboard.writeText(text);
    } catch (e) {
      const ta = el("textarea", { style: { position: "fixed", opacity: "0" } });
      ta.value = text;
      document.body.append(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      if (!ok) { toast(translate("Copie impossible : sélectionnez le tableau à la main."), "err"); return; }
    }
    toast(`${fmt.count(report.daw.length, translate("gain copié"), translate("gains copiés"))}`);
  }

  function renderLogic() {
    copyLink.classList.toggle("hidden", !report?.daw?.length);
    if (!report?.daw?.length) {
      clear(logicBox, el("p", { class: "muted", style: { fontSize: "13px" } }, state?.files?.length
        ? translate("Le gain de chaque piste s’affichera après la calibration.")
        : translate("Après la calibration, reportez le gain de chaque piste dans votre mix ou téléchargez les fichiers calibrés.")));
      return;
    }
    clear(logicBox,
      state.stale ? notice("warn", translate("Gains de la dernière calibration : réglages modifiés depuis.")) : null,
      el("table", { class: "logic-table" }, el("tbody", {}, report.daw.map((d) => el("tr", { title: [d.action, d.weight_label].filter(Boolean).join(" · ") },
        el("td", {}, d.file, d.file_written === false ? [" ", badge(translate("échec"), "err")] : null),
        el("td", { class: "v" }, fmt.num(d.gain_db, 2, true), el("small", {}, "dB")))))),
      el("p", { class: "cal-hint" }, translate("Ajoutez ces valeurs au gain des pistes originales. Les fichiers calibrés du ZIP incluent déjà la correction.")));
  }

  const statsBox = el("div");
  const statsCard = card({ title: translate("Résumé des cibles"), icon: "i-calibration", body: statsBox });

  function renderStats() {
    const cal = state.calibration;
    statsCard.classList.toggle("hidden", !cal);
    if (!cal) { clear(statsBox); return; }
    const s2 = cal.settings.step2;
    clear(statsBox, stats([
      [translate("Cible étape 1"), fmt.num(cal.target_step1, 2), "LUFS"],
      [translate("Cible finale"), fmt.num(cal.target, 2), "LUFS"],
      [translate("Recul de la cible"), fmt.num(-cal.target_drop_db, 2, true), "dB"],
      [translate("Fichiers écrits"), `${cal.written}/${cal.tracks}`],
      [translate("Équilibre"), s2 ? `${cal.settings.table} · λ ${fmt.num(cal.settings.lam, Number.isInteger(cal.settings.lam) ? 0 : 2)}` : translate("désactivé")],
      [translate("Poids reconnus"), s2 ? `${cal.counts.table + cal.counts.special}/${cal.tracks}` : "—"],
    ]), el("p", { class: "cal-hint" }, translate`Limite de crête : ${fmt.num(cal.true_peak_limit_db, 1)} dBTP.`));
  }

  // =====================================================================
  // Export ZIP et barre de sortie
  // =====================================================================
  const zipBtn = el("button", { class: "btn primary", type: "button" }, icon("i-down"), translate("Fichiers corrigés (ZIP)"));
  zipBtn.addEventListener("click", () => busy(zipBtn, async () => {
    const st = await api("/api/calibration/export/status");
    if (!st.ready) {
      if (!st.busy && state?.calibration) { try { exportStatus = await api("/api/calibration/export/start", { method: "POST" }); } catch (e) { /* signalé ci-dessous */ } }
      watchExport();
      throw new Error(st.busy || exportStatus?.busy ? translate("Le ZIP est en cours de préparation : réessayez dans un instant.") : st.error ? translate`Échec du ZIP : ${st.error}` : translate("Aucun ZIP disponible : calibrez d'abord le lot."));
    }
    if (st.revision !== exportStatus?.revision) {
      exportStatus = st;
      updateOutput();
      throw new Error(translate("Un nouvel export est disponible. Vérifiez le lot avant de télécharger."));
    }
    downloadUrl(`/api/calibration/export/download?revision=${encodeURIComponent(st.revision)}`);
  }, translate("Téléchargement…")));
  const copyBtn = el("button", { class: "btn", type: "button" }, icon("i-copy"), translate("Copier les gains"));
  copyBtn.addEventListener("click", () => copyGains());
  const nextBtn = el("button", { class: "next", type: "button", onclick: () => ctx.go("sendcal") }, translate("Étape suivante : Réverbération →"));
  const outCalBtn = el("button", { class: "btn primary", type: "button" }, translate("Calibrer"));
  outCalBtn.addEventListener("click", () => doCalibrate(outCalBtn));

  function watchExport() {
    clearTimeout(exportTimer);
    const tick = async () => {
      try {
        exportStatus = await api("/api/calibration/export/status");
        updateOutput();
        if (exportStatus.busy && state?.calibration) exportTimer = setTimeout(tick, 1000);
      } catch (e) {
        if (state?.calibration) {
          exportStatus = { error: translate("État de l’export indisponible.") };
          updateOutput();
        }
      }
    };
    tick();
  }

  function zipState() {
    const s = exportStatus;
    if (!s) return "";
    if (s.busy) return translate("Préparation du ZIP…");
    if (s.ready) return translate`ZIP prêt · ${fmt.bytes(s.size)}`;
    if (s.error) return translate`Échec du ZIP : ${s.error}`;
    return "";
  }

  function updateOutput() {
    if (!state) return;
    const files = state.files || [];
    const cal = state.calibration;
    if (!files.length) {
      ctx.output(null);
      ctx.status(null);
      return;
    }
    if (!cal) {
      outCalBtn.disabled = calibrating;
      ctx.output({ title: translate`${files.length} fichier${files.length > 1 ? "s" : ""} mesuré${files.length > 1 ? "s" : ""}`,
        sub: translate("Choisissez le niveau cible, puis calibrez le lot."), actions: [outCalBtn] });
      ctx.status(translate`${files.length} fichier${files.length > 1 ? "s" : ""} déposé${files.length > 1 ? "s" : ""}`);
      return;
    }
    const peaks = (report?.report || []).filter((r) => r.ok && r.peak_after != null).map((r) => r.peak_after);
    const maxPeak = peaks.length ? Math.max(...peaks) : null;
    const limit = cal.true_peak_limit_db;
    const peakText = maxPeak == null || maxPeak <= limit + 1e-6
      ? translate`aucune crête au-dessus de ${fmt.num(limit, 1)} dBTP`
      : translate`crête max ${fmt.num(maxPeak, 1)} dBTP`;
    const n = report?.daw?.length ?? cal.written;
    const fails = cal.failures?.length ? ` · ${fmt.count(cal.failures.length, translate("échec"))}` : "";
    zipBtn.disabled = calibrating || !!exportStatus?.busy;
    clear(zipBtn, icon("i-down"), exportStatus?.error ? translate("Réessayer l’export") : translate("Fichiers corrigés (ZIP)"));
    zipBtn.title = zipState() || translate("Fichiers calibrés, tutti, rapport et gains pour Logic");
    copyBtn.disabled = !report?.daw?.length;
    ctx.output({
      title: translate`${n} gain${n > 1 ? "s" : ""} calculé${n > 1 ? "s" : ""}, ${peakText}${fails}`,
      sub: state.stale ? translate("Réglages modifiés depuis la calibration : recalibrez pour mettre à jour.") : zipState() || translate("Fichiers corrigés et gains pour Logic"),
      actions: [zipBtn, copyBtn, nextBtn],
    });
    ctx.status(translate`${n} gain${n > 1 ? "s" : ""} calculé${n > 1 ? "s" : ""}${state.stale ? translate(" (à recalibrer)") : ""}`);
  }

  // =====================================================================
  // Table de poids et sources (réglages fins)
  // =====================================================================
  const weightsBox = el("div", { class: "stack" });
  function renderWeights() {
    const W = spec?.weights;
    if (!W) return;
    const rows = [
      ...W.forte.map((e) => ({ ...e, kind: translate("Korsakov (chiffré)"), piano: W.piano.find((x) => x.key === e.key)?.weight })),
      ...W.special.map((e) => ({ ...e, kind: translate("estimé"), piano: e.weight_piano })),
    ];
    const search = el("input", { class: "input", type: "search", placeholder: translate("Filtrer : instrument ou mot de la justification…"), style: { maxWidth: "380px" } });
    const body = el("tbody");
    const draw = () => {
      const q = search.value.trim().toLowerCase();
      clear(body, rows.filter((r) => !q || `${r.key} ${KEY_LABELS[r.key] || ""} ${r.basis}`.toLowerCase().includes(q)).map((r) => el("tr", {},
        el("td", { class: "name" }, KEY_LABELS[r.key] || r.key.replace(/_/g, " ")),
        el("td", { class: "r num" }, fmt.num(r.weight, 2)),
        el("td", { class: "r num" }, fmt.num(r.gain_db, 2, true)),
        el("td", { class: "r num", title: translate("Poids en table « piano » (sans source piano propre : neutre 1,0)") }, fmt.num(r.piano ?? 1, 2)),
        el("td", {}, badge(r.kind, r.kind === translate("estimé") ? "warn" : "accent")),
        el("td", { class: "field-help", style: { maxWidth: "560px" } }, r.basis
          ? (r.basis.length > 220 ? el("details", { class: "more" }, el("summary", {}, `${r.basis.slice(0, 200)}…`), el("div", {}, r.basis)) : r.basis)
          : el("span", { class: "muted" }, "—")))));
    };
    search.addEventListener("input", draw);
    draw();
    const m = W.meta || {};
    clear(weightsBox,
      el("div", { class: "field-label" }, translate("Table de poids et sources (équilibre orchestral)")),
      m.reference_unit ? el("p", { class: "field-help" }, el("strong", {}, translate("Unité : ")), m.reference_unit, ". ", el("strong", {}, translate("Conversion : ")), W.convention, ".") : null,
      m.important ? notice("info", m.important) : null,
      m.regle_de_base ? el("p", { class: "field-help" }, el("strong", {}, translate("Règle : ")), m.regle_de_base) : null,
      el("p", { class: "field-help" }, el("strong", {}, translate("Instruments non reconnus : ")), translate`poids neutre ${fmt.num(W.neutral.weight, 1)} (0 dB). `, W.neutral.policy),
      search,
      el("div", { class: "table-wrap", style: { maxHeight: "420px", border: "1px solid var(--line)", borderRadius: "8px" } }, el("table", { class: "table" },
        el("thead", {}, el("tr", {}, el("th", {}, "Instrument"), el("th", { class: "r" }, translate("Poids forte")), el("th", { class: "r", title: translate("Gain d'équilibre avec λ = 1") }, "Gain"),
          el("th", { class: "r" }, translate("Poids piano")), el("th", {}, translate("Nature")), el("th", {}, translate("Source et justification")))),
        body)),
      m.caveats?.length ? el("details", { class: "more" }, el("summary", {}, translate("Limites connues de la méthode")),
        el("ul", { class: "field-help" }, m.caveats.map((c) => el("li", {}, c)))) : null);
  }

  // =====================================================================
  // Préférences (onglet Réglages)
  // =====================================================================
  async function applyPrefDefaults() {
    const p = { ...(ctx.prefs.calibration || {}) };
    delete p.reference;
    if (!Object.keys(p).length) return;
    try { state = await api("/api/calibration/settings", { json: p }); } catch (e) { /* réglage refusé : on garde l'existant */ }
  }

  ctx.onPrefs?.(async (section) => {
    if (!state) return;
    if (section === "general") { render(); return; }
    if (section !== "calibration") return;
    if (!(state.files || []).length && !state.calibration) {
      await applyPrefDefaults();
      render();
    } else {
      prefsChanged = true;
      toast(translate("Nouveaux réglages par défaut enregistrés : ils s'appliqueront au prochain lot (après « Tout vider »)."));
    }
  });

  // =====================================================================
  // Assemblage
  // =====================================================================
  const [head, guide] = toolHeader({
    tool: "calibration",
    kicker: translate("Mixage · Niveaux"),
    title: translate("Calibrer les niveaux"),
    lead: translate("Choisissez un niveau cible en LUFS, puis ajustez l’équilibre entre les pupitres."),
    input: [translate("Pistes audio"), "i-wave"],
    output: [translate("Gains et pistes calibrées"), "i-logic"],
    guide: GUIDE,
  });

  const filesCard = card({ step: 1, title: translate("Fichiers"), sub: filesSub(), actions: [viewSeg, clearBtn],
    body: el("div", { class: "stack" }, drop, rejectedFiles, filesNotes, levelsBox) });
  const settingsCard = card({ step: 2, title: translate("Réglages"),
    body: el("div", { class: "grid-2" },
      el("div", { class: "cal-seg-wrap" }, el("span", { class: "cal-label" }, translate("Aligner sur")), modeSeg, modeHelp,
        el("div", { class: "cal-sub" }, refSelect), fixedBox),
      el("div", {},
        el("div", { class: "cal-toggle" }, step2Switch, el("div", {}, el("b", {}, LABELS.step2), step2Text)),
        el("div", { class: "cal-sub" }, tableField), lamBox, percBox)),
    foot: el("div", { class: "stack", style: { flex: "1", minWidth: "0" } }, staleBox,
      el("div", { class: "row", style: { justifyContent: "flex-end" } }, calibrateBtn)) });

  const allSettings = el("div", { class: "cal-adv-foot" },
    el("button", { class: "link", type: "button", onclick: () => ctx.go("settings?section=calibration") }, translate("Tous les réglages →")));
  const adv = advanced(translate("Réglages fins"), el("div", { class: "stack" },
    el("p", { class: "field-help" }, translate("Mesure, intensité des poids estimés et protection contre l'écrêtage. Ces réglages s'appliquent au prochain « Calibrer ».")),
    fineBox, el("hr", { style: { border: "0", borderTop: "1px solid var(--line)", margin: "18px 0" } }), weightsBox, allSettings));

  const logicCard = card({ title: translate("À saisir dans Logic"), icon: "i-logic", actions: [copyLink], body: el("div", { class: "cal-logic" }, logicBox) });
  const listenCard = card({ title: translate("Écouter"), icon: "i-phones", body: el("div", {},
    el("div", { class: "cal-player" }, playBtn, abSwitch),
    el("div", { class: "cal-pos" }, posRange, timeText),
    nowPlaying,
    el("p", { class: "cal-hint" }, translate("La bascule garde la position de lecture. Le tutti joue toutes les pistes non muettes ensemble.")),
    el("div", { class: "cal-tutti" }, tuttiBtn, tuttiDl), audio) });

  clear(root, head, guide,
    el("div", { class: "layout" },
      el("div", {}, filesCard, settingsCard, adv),
      el("aside", {}, logicCard, listenCard, statsCard)));

  function render() {
    if (!state) return;
    syncControls();
    const files = state.files || [];
    const active = files.some((f) => !f.muted);
    if (!state.calibration) report = null;
    calibrateBtn.disabled = !files.length || calibrating;
    outCalBtn.disabled = !files.length || calibrating;
    tuttiBtn.disabled = !active;
    tuttiDl.disabled = !active;
    playBtn.disabled = !files.length;
    clearBtn.classList.toggle("hidden", !files.length);
    viewSeg.classList.toggle("hidden", !files.length);
    filesCard.querySelector(".card-sub").textContent = filesSub();
    listenCard.hidden = !files.length;
    filesCard.setStep(files.length ? true : 1);
    settingsCard.setStep(state.calibration && !state.stale ? true : 2);
    step2Text.textContent = step2Explain();
    renderFilesNotes();
    renderLevels();
    renderStale();
    renderLogic();
    renderStats();
    markPlaying();
    updateOutput();
  }

  ctx.output(null);

  return (async () => {
    try {
      [spec, state] = await Promise.all([api("/api/calibration/spec"), api("/api/calibration/state")]);
      buildSettings();
      renderWeights();
      if (state.calibration) {
        try { report = await api("/api/calibration/report"); } catch (e) { report = null; }
        abSwitch.set("calibrated");
      }
      exportStatus = state.export || null;
      render();
      if (!state.calibration) await suggestReference();
      if (state.calibration) watchExport();
    } catch (e) {
      toast(e.message, "err");
      clear(levelsBox, notice("err", translate`Impossible de charger l'outil : ${e.message}`));
    }
  })();
}
