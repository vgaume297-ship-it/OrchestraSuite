import { translate } from "../i18n.js";
// TonalMatch — écran unique : dépôt des fichiers, comparaison A → B, calcul
// automatique de l'égalisation, vérification par réanalyse et exports.

import {
  api, badge, busy, card, clear, dropzone, downloadUrl, el, fileLine, fmt, focusSection, icon,
  notice, numberField, segmented, selectField, slider, stats, textField, toast, toolHeader, upload, filesForm,
} from "../ui.js";
import { audioImportMessage } from "../imports.js";
import { cssVar, drawBroad, drawLoudness, drawSpectrum, offSpectrumEvents } from "../spectrum.js";

const GUIDE = [
  el("h3", {}, translate("Choisir les sources")),
  el("p", {}, translate("A désigne le mix à corriger. Choisissez comme référence B un morceau d’instrumentation proche, ou une cible enregistrée. Pour comparer deux passages, créez deux extraits de même durée.")),
  el("h3", {}, translate("Régler la correction")),
  el("p", {}, translate("Le mode Énergie privilégie les passages soutenus. Tutti cible les sections fortes. Médiane décrit le niveau typique de chaque bande. Le choix du mode s’applique à tous les fichiers entiers.")),
  el("p", {}, translate("Commencez par le profil Standard. Réduisez la force si vous souhaitez conserver davantage du timbre initial. Les écarts dus à l’instrumentation ou à la tessiture peuvent persister après égalisation.")),
  el("h3", {}, translate("Écouter et exporter")),
  el("p", {}, translate("Après une modification des filtres, réappliquez les paramètres puis vérifiez le rendu. L’écoute comparative compense le volume dans la limite de la marge disponible. Le WAV conserve uniquement l’atténuation de sécurité nécessaire.")),
];

const PALETTE = ["--c1", "--c2", "--c3", "--c4", "--c5", "--c6", "--c7", "--c8"];
const TYPES = [["bell", translate("Cloche")], ["low_shelf", translate("Grave (shelf)")], ["high_shelf", translate("Aigu (shelf)")]];

const state = { spec: null, files: [], aId: null, bId: null, eq: null, dirty: false, curves: {}, view: "fine",
  targets: [], targetId: "", targetName: "", blendId: "", blendP: 50,
  profile: "standard", strength: 100,
  mode: "energy", portionId: "", portionSel: null,
  soloFreq: null, hoverFreq: null, soloOn: false };

let context, clearSession, deleteTarget, btnVerify, btnWav, btnApply;
let chartsCard, filtersCard, verifyCard, exportCard, adviceCard, statsCard, responseChart;
let altHeld = false;
let comparison = 0, soloRequest = 0;

function invalidate() {
  comparison++;
  state.eq = null;
  state.dirty = false;
  audioEl.pause();
  audioEl.removeAttribute("src");
  stopSolo();
  renderAll();
}

let root, dropZone, noticeBox, listBox, selA, selB, btnCalc, btnOpt, btnAdd, dirtyBox;
let selProfile, strengthSlider, selTarget, selBlend, blendSlider, blendNote, blendRow, btnSaveTarget, targetForm;
let canvas1, canvas2, legend1, legend2, statsBox, tableBox, warnBox, verifyBox, exportBox, adviceBox;
let audioEl, abSeg, viewSeg, viewNote, modeSeg, draw1 = null, draw2 = null;
let soloEl, soloNote, btnSoloStop;

const MODE_LABELS = { energy: translate("Énergie"), loud: "Tutti", median: translate("Médiane"), range: translate("Portion") };

export function mount(page, ctx) {
  root = page;
  context = ctx;
  const [head, guide] = toolHeader({
    tool: "tonalmatch",
    kicker: translate("Mixage · TonalMatch"),
    title: translate("Égalisation par référence"),
    lead: translate("Comparez votre mix à un fichier ou à une cible enregistrée. Écoutez la correction avant d’exporter les filtres ou le WAV."),
    input: [translate("Mix et référence"), "i-wave"],
    output: [translate("Filtres et WAV corrigé"), "i-tonalmatch"],
    guide: GUIDE,
  });

  dropZone = dropzone({
    title: translate("Déposer les fichiers audio"),
    sub: translate("WAV, AIFF, FLAC, MP3, OGG · plusieurs fichiers à la fois"),
    accept: ".wav,.aif,.aiff,.flac,.mp3,.ogg",
    onFiles: (files) => send(files),
  });
  ctx.acceptFiles(dropZone.acceptFiles);
  clearSession = el("button", { class: "btn small ghost", type: "button" }, translate("Vider la session"));
  clearSession.addEventListener("click", () => busy(clearSession, async () => {
    if (!confirm(translate("Retirer les pistes, les extraits et les rendus de cette session ? Les cibles et les originaux sont conservés."))) return;
    const out = await api("/api/tonalmatch/clear", { method: "POST" });
    state.portionId = state.targetId = state.blendId = "";
    targetForm.style.display = "none";
    applyState(out.state);
    await refreshPair();
    clear(noticeBox);
    toast(translate("Session vidée."));
  }, translate("Suppression…")));
  deleteTarget = el("button", { class: "btn small ghost", type: "button" }, translate("Supprimer la cible"));
  deleteTarget.addEventListener("click", () => busy(deleteTarget, async () => {
    if (!state.targetId || !confirm(translate`Supprimer définitivement la cible « ${state.targetName} » ? Les fichiers audio sont conservés.`)) return;
    await api(`/api/tonalmatch/targets/${encodeURIComponent(state.targetId)}`, { method: "DELETE" });
    state.targetId = state.blendId = "";
    await refreshTargets();
    await refreshPair();
    toast(translate("Cible supprimée."));
  }, translate("Suppression…")));
  noticeBox = el("div", { class: "stack" });
  listBox = el("div", { class: "stack tonal-files" });

  selA = selectField({
    label: translate("Morceau à corriger (A)"), options: [], value: "",
    onChange: (v) => { state.aId = v; refreshPair(); },
  });
  selB = selectField({
    label: translate("Référence (B)"), options: [], value: "",
    onChange: (v) => { state.bId = v; refreshPair(); },
  });
  // bibliothèque de cibles (B3) : réutiliser une référence enregistrée
  selTarget = selectField({
    label: translate("Cible enregistrée"), options: [["", translate("— référence B (fichier)")]], value: "",
    onChange: (v) => { state.targetId = v; onTargetChange(); },
  });
  selBlend = selectField({
    label: translate("Mélanger avec"), options: [["", translate("— aucun —")]], value: "",
    onChange: (v) => { state.blendId = v; fillSelects(); refreshPair(); },
  });
  blendSlider = slider({
    label: translate("Part de la cible mélangée"), min: 0, max: 100, step: 1, value: 50,
    format: (v) => `${v} %`,
    onInput: (v) => { state.blendP = v; updateBlendNote(); },
    onChange: (v) => { state.blendP = v; refreshPair(); },
  });
  blendNote = el("div", { class: "muted", style: { fontSize: "12.5px" } });
  blendRow = el("div", { class: "stack", style: { display: "none" } }, selBlend, blendSlider, blendNote);
  btnSaveTarget = el("button", { class: "btn", type: "button" }, translate("Enregistrer comme cible"));
  btnSaveTarget.addEventListener("click", () => toggleTargetForm());
  targetForm = el("div", { class: "stack", style: { display: "none" } });
  selProfile = selectField({
    label: translate("Profil de correction"), value: state.profile,
    options: [["doux", translate("Doux (±4 dB, 4 filtres max)")], ["standard", translate("Standard (±6 dB, 6 filtres)")],
              ["precis", translate("Précis (±9 dB, 10 filtres)")], ["legacy", translate("Historique (16 filtres)")]],
    onChange: (v) => { state.profile = v; invalidate(); },
  });
  strengthSlider = slider({
    label: translate("Force de la correction"), min: 0, max: 100, step: 5, value: state.strength,
    format: (v) => `${v} %`,
    onInput: (v) => { state.strength = v; },
    onChange: (v) => { state.strength = v; invalidate(); },
  });
  btnCalc = el("button", { class: "btn primary", type: "button" }, translate("Calculer l'égalisation"));
  btnCalc.addEventListener("click", () => busy(btnCalc, compute, translate("Calcul en cours…")).finally(fillSelects));
  btnVerify = el("button", { class: "btn primary", type: "button" }, translate("Vérifier par réanalyse"));
  btnVerify.addEventListener("click", () => busy(btnVerify, verify, translate("Rendu et mesure…")));
  btnApply = el("button", { class: "btn primary", type: "button" }, translate("Réappliquer les paramètres"));
  btnApply.addEventListener("click", () => busy(btnApply, evalFilters, translate("Recalcul…")));
  btnWav = el("button", { class: "btn primary", type: "button" }, icon("i-down"), translate("WAV corrigé"));
  btnWav.addEventListener("click", () => downloadUrl(artifactUrl("wav")));

  canvas1 = el("canvas", { role: "img", "aria-label": translate("Spectre du mix et de la référence"), style: { width: "100%", height: "320px", display: "block" } });
  canvas2 = el("canvas", { role: "img", "aria-label": translate("Correction et écarts résiduels"), style: { width: "100%", height: "230px", display: "block" } });
  legend1 = el("div", { class: "row", style: { flexWrap: "wrap", gap: "12px" } });
  legend2 = el("div", { class: "row", style: { flexWrap: "wrap", gap: "12px" } });
  statsBox = el("div");
  tableBox = el("div");
  warnBox = el("div", { class: "stack" });
  verifyBox = el("div", { class: "stack" }, el("div", { class: "empty" }, translate("Calculez puis vérifiez l'égalisation.")));
  exportBox = el("div");
  audioEl = el("audio", { controls: true, style: { width: "100%" } });
  soloEl = el("audio", { controls: true, style: { width: "100%", display: "none" } });
  soloNote = el("span", { class: "muted", style: { fontSize: "12.5px" } },
    translate("Cliquez sur la courbe pour isoler une bande · Alt maintenu = solo momentané."));
  btnSoloStop = el("button", { class: "btn small", type: "button", style: { display: "none" } }, translate("Quitter le solo"));
  btnSoloStop.addEventListener("click", () => stopSolo());
  audioEl.addEventListener("play", stopSolo);
  audioEl.addEventListener("error", () => {
    if (audioEl.hasAttribute("src")) toast(translate("Écoute indisponible. Relancez la vérification."), "err");
  });
  dirtyBox = el("span", {});
  abSeg = segmented([["a", translate("Mix original")], ["b", translate("Mix corrigé")]], "a", (v) => {
    stopSolo();
    switchAB(v);
  });
  viewSeg = segmented([["fine", translate("Détail")], ["leveled", translate("Écarts")], ["broad", translate("Zones")]], "fine",
    (v) => { state.view = v; drawCharts(); return true; });
  viewNote = el("span", { class: "muted", style: { fontSize: "12.5px", textAlign: "right" } },
    translate("Niveau absolu en dB"));
  // mode d'agrégation (C1/B4) : « Tutti » = seulement les sections fortes
  modeSeg = segmented([["energy", translate("Énergie")], ["loud", "Tutti"], ["median", translate("Médiane")]], "energy",
    (v) => { switchMode(v); return true; });
  const modeRow = el("div", { class: "stack" },
    el("div", { class: "muted", style: { fontSize: "12.5px" } },
      translate("Changer de mode relance l’analyse et efface la correction en cours.")),
    modeSeg);

  const pairCard = card({
    title: translate("Source et référence"), sub: translate("Utilisez une piste ou une cible enregistrée comme référence."), icon: "i-wave",
    body: [el("div", { class: "stack" }, modeRow, selA, selB,
      el("div", { class: "stack", style: { paddingTop: "6px" } }, selTarget, el("div", { class: "row" }, btnSaveTarget, deleteTarget), targetForm, blendRow),
      selProfile, strengthSlider, el("div", { class: "muted", style: { fontSize: "12.5px" } },
      translate("Le WAV inclut uniquement les filtres et l’atténuation de sécurité nécessaire.")))],
  });
  responseChart = el("div", { class: "tonal-response" }, legend2, el("div", { class: "chart-host" }, canvas2));
  chartsCard = card({
    title: translate("Courbes spectrales"),
    sub: translate("Comparez le mix et la référence par fréquence ou par zone."), icon: "i-tonalmatch",
    body: [
      el("div", { class: "row", style: { justifyContent: "space-between", marginBottom: "6px", gap: "10px" } },
        viewSeg, viewNote),
      el("div", { style: { marginBottom: "6px" } }, legend1), el("div", { class: "chart-host" }, canvas1),
      el("div", { class: "row", style: { marginTop: "6px", gap: "8px" } }, soloNote, btnSoloStop),
      soloEl, responseChart],
  });
  statsCard = card({ title: translate("Mesures et dynamique"), icon: "i-sliders", body: [statsBox] });
  adviceBox = el("div", { class: "tonal-notes" });
  adviceCard = card({ title: translate("Points à contrôler à l’écoute"), icon: "i-check", body: [adviceBox] });
  filtersCard = card({
    title: translate("Filtres"), sub: translate("Modifiez les paramètres puis réappliquez-les pour actualiser les courbes."), icon: "i-sliders",
    body: [tableBox, warnBox],
  });
  verifyCard = card({ title: translate("Écoute comparative"), icon: "i-check", body: [verifyBox] });
  exportCard = card({ title: translate("Exporter les réglages"), icon: "i-down", body: [exportBox] });
  const sources = card({ title: translate("Fichiers"), icon: "i-wave", actions: [clearSession], body: [dropZone, noticeBox, listBox] });
  for (const section of [chartsCard, filtersCard, statsCard, adviceCard, verifyCard, exportCard]) {
    section.hidden = true;
    section.tabIndex = -1;
  }
  pairCard.classList.add("tonal-options");
  sources.classList.add("tonal-sources");
  root.append(head, guide,
    el("div", { class: "tonal-work" },
      el("div", { class: "tonal-column" }, sources, chartsCard),
      el("aside", { class: "tonal-column" }, pairCard, verifyCard, exportCard)),
    el("div", { class: "tonal-results" }, filtersCard, statsCard, adviceCard));

  new ResizeObserver(() => { redraw1(); redraw2(); }).observe(canvas1);

  // Alt maintenu = solo momentané (B5) : survolez la courbe, maintenez Alt.
  window.addEventListener("keydown", (ev) => {
    if (root.hidden || root.classList.contains("hidden") || ev.key !== "Alt" || ev.repeat) return;
    if (state.hoverFreq ?? state.soloFreq) ev.preventDefault();   // pas de vol du raccourci navigateur
    altSolo(true);
  });
  window.addEventListener("keyup", (ev) => { if (ev.key === "Alt") altSolo(false); });
  window.addEventListener("blur", () => altSolo(false));
  window.addEventListener("suite:route", (event) => {
    if (event.detail !== "tonalmatch") {
      audioEl.pause();
      altHeld = false;
      stopSolo();
    }
  });

  ctx.onPrefs((section) => { if (section === "general") renderAll(); });
  return load();
}

// ------------------------------------------------------------------ données
async function load() {
  try {
    const [spec, st, tg] = await Promise.all([api("/api/tonalmatch/spec"), api("/api/tonalmatch/state"), api("/api/tonalmatch/targets")]);
    state.spec = spec;
    state.targets = tg.targets || [];
    applyState(st);
    await refreshPair(true);
  } catch (e) {
    clear(noticeBox, notice("err", e.message));
  }
}

function applyState(st) {
  state.files = st.files || [];
  if (state.eq?.id !== st.eq?.id) {
    audioEl.pause();
    stopSolo();
  }
  state.eq = st.eq || null;
  state.dirty = !!st.dirty;
  if (st.mode && st.mode !== state.mode) {
    state.mode = st.mode;
    modeSeg?.set(st.mode);
  }
  if (!state.files.find((f) => f.id === state.aId)) state.aId = state.files[0]?.id || "";
  if (!state.files.find((f) => f.id === state.bId) || state.bId === state.aId) {
    state.bId = state.files.find((f) => f.id !== state.aId)?.id || "";
  }
  if (state.eq?.a && state.files.find((f) => f.id === state.eq.a.id)) {
    state.aId = state.eq.a.id;
    // la référence peut être une cible enregistrée : elle n'appartient pas aux fichiers
    if (state.eq.b && state.files.find((f) => f.id === state.eq.b.id)) state.bId = state.eq.b.id;
  }
  if (state.eq) {
    state.profile = state.eq.profile || "standard";
    state.strength = Math.round(100 * (state.eq.strength ?? 1));
    selProfile.set(state.profile);
    strengthSlider.set(state.strength);
    state.targetId = state.blendId = "";
    const spec = state.eq.target;
    if (typeof spec === "string") state.targetId = spec;
    else if (spec && Array.isArray(spec.blend)) {
      state.targetId = spec.blend[0] || "";
      state.blendId = spec.blend[1] || "";
      if (Number.isFinite(spec.p)) {
        state.blendP = Math.round(spec.p * 100);
        blendSlider?.set(state.blendP);
      }
    }
  }
  renderList();
  renderAll();
}

async function send(files) {
  dropZone.setBusy(translate`Analyse de ${fmt.count(files.length, translate("fichier"))}…`);
  try {
    const out = await upload("/api/tonalmatch/analyze", filesForm(files));
    if (out.accepted.length) toast(`${fmt.count(out.accepted.length, translate("fichier analysé"), translate("fichiers analysés"))}.`);
    const unchanged = state.eq && out.state.eq?.id === state.eq.id;
    const keepEdits = unchanged && state.dirty;
    applyState({ ...out.state, eq: unchanged ? state.eq : null, dirty: keepEdits });
    await refreshPair(true);
    for (const r of out.rejected || []) noticeBox.append(notice("err", `« ${r.name} » — ${audioImportMessage(r.error)}`));
  } catch (e) {
    clear(noticeBox, notice("err", e.message));
  } finally {
    dropZone.setBusy(false);
  }
}

function targetLabel(t) {
  return t.n_tracks > 1 ? translate`${t.name} · ${t.n_tracks} références` : t.name;
}

/** Change le mode d'agrégation de la session (C1/B4) : tous les fichiers réanalysés. */
async function switchMode(mode) {
  if (state.mode === mode) return;
  modeSeg.inert = true;
  try {
    const out = await api("/api/tonalmatch/analyze/mode", { method: "POST", json: { mode } });
    applyState(out.state);
    await refreshPair();
    toast(translate`Fichiers réanalysés en mode ${MODE_LABELS[mode] || mode}.`);
  } catch (e) {
    modeSeg.set(state.mode);
    clear(noticeBox, notice("err", e.message));
  } finally {
    modeSeg.inert = false;
  }
}

function fillSelects() {
  const options = [["", translate("— choisir —")], ...state.files.map((f) => [f.id, f.name])];
  selA.setOptions(options);
  selB.setOptions(options);
  selA.set(state.aId || "");
  selB.set(state.bId || "");
  // bibliothèque de cibles (B3)
  selTarget.setOptions([["", translate("— référence B (fichier)")],
    ...state.targets.map((t) => [t.id, targetLabel(t)])]);
  if (state.targetId && state.targets.some((t) => t.id === state.targetId)) selTarget.set(state.targetId);
  else { state.targetId = ""; selTarget.set(""); }
  selBlend.setOptions([["", translate("— aucun —")],
    ...state.targets.filter((t) => t.id !== state.targetId).map((t) => [t.id, targetLabel(t)])]);
  if (state.blendId && state.targets.some((t) => t.id === state.blendId && t.id !== state.targetId)) {
    selBlend.set(state.blendId);
  } else { state.blendId = ""; selBlend.set(""); }
  state.targetName = state.targets.find((t) => t.id === state.targetId)?.name || "";
  const spec = targetSpec();
  const ok = state.aId && (spec || (state.bId && state.aId !== state.bId && state.files.length >= 2));
  btnCalc.disabled = !ok;
  btnSaveTarget.disabled = !state.files.length;
  clearSession.hidden = !state.files.length;
  deleteTarget.hidden = !state.targetId;
  selA.input.disabled = !state.files.length;
  selB.input.disabled = !state.files.length || !!spec;
  selTarget.input.disabled = !state.targets.length;
  context.status(state.dirty ? translate("Filtres modifiés") : state.eq?.verify ? translate("Rendu vérifié") : state.eq ? translate("Égalisation calculée") :
    state.files.length ? `${state.files.length} source${state.files.length > 1 ? "s" : ""}` : "");
  blendRow.style.display = state.targetId && state.targets.length >= 2 ? "" : "none";
  updateBlendNote();
  renderOutput();
}

// ------------------------------------------------------------------ cibles (B3)
function targetSpec() {
  if (!state.targetId) return null;
  if (state.blendId && state.blendId !== state.targetId) {
    return { blend: [state.targetId, state.blendId], p: state.blendP / 100 };
  }
  return state.targetId;
}

async function targetInfo(spec) {
  if (typeof spec === "string") return (await api(`/api/tonalmatch/targets/${spec}`)).target;
  return (await api("/api/tonalmatch/targets/blend",
    { method: "POST", json: { a: spec.blend[0], b: spec.blend[1], p: spec.p } })).target;
}

function updateBlendNote() {
  if (!blendNote) return;
  const t1 = state.targets.find((t) => t.id === state.targetId);
  const t2 = state.targets.find((t) => t.id === state.blendId);
  clear(blendNote, t1 && t2
    ? translate`${100 - state.blendP} % de « ${t1.name} » + ${state.blendP} % de « ${t2.name} » — la zone de tolérance s'élargit là où les deux divergent.`
    : translate("Choisissez une seconde cible pour mélanger les deux."));
}

async function onTargetChange() {
  fillSelects();
  await refreshPair();
}

async function refreshTargets(selectId) {
  const out = await api("/api/tonalmatch/targets");
  state.targets = out.targets || [];
  if (selectId) state.targetId = selectId;
  fillSelects();
}

function toggleTargetForm() {
  if (targetForm.style.display !== "none") { targetForm.style.display = "none"; return; }
  const bName = state.files.find((f) => f.id === state.bId)?.name || translate("référence");
  const name = textField({ label: translate("Nom de la cible"), value: translate`Cible ${bName}` });
  const boxes = state.files.map((f) => {
    const cb = el("input", { type: "checkbox" });
    cb.checked = f.id === state.bId;
    return { id: f.id, cb, node: el("label", { class: "check", style: { fontSize: "12.5px" } },
      cb, el("span", {}, f.name)) };
  });
  const create = el("button", { class: "btn primary", type: "button" }, translate("Créer la cible"));
  const cancel = el("button", { class: "btn", type: "button" }, translate("Annuler"));
  create.addEventListener("click", () => busy(create, async () => {
    const ids = boxes.filter((b) => b.cb.checked).map((b) => b.id);
    const out = await api("/api/tonalmatch/targets", { method: "POST", json: { name: name.get(), ids } });
    targetForm.style.display = "none";
    await refreshTargets(out.target.id);
    toast(translate`Cible « ${out.target.name} » enregistrée (${fmt.count(out.target.n_tracks, translate("référence"))}).`);
    await refreshPair();
  }, translate("Enregistrement…")));
  cancel.addEventListener("click", () => { targetForm.style.display = "none"; });
  clear(targetForm,
    name,
    el("div", { class: "stack" },
      el("div", { class: "muted", style: { fontSize: "12.5px" } }, translate("Fichiers à combiner (moyenne en dB) :")),
      ...boxes.map((b) => b.node)),
    el("div", { class: "row" }, create, cancel));
  targetForm.style.display = "";
  name.input.focus();
  name.input.select();
}

function renderList() {
  if (!state.files.length) {
    clear(listBox);
    return;
  }
  if (state.portionId && !state.files.some((f) => f.id === state.portionId)) {
    state.portionId = "";                      // fichier retiré : on referme l'outil
    state.portionSel = null;
  }
  clear(listBox, state.files.map((rec) => {
    const a = rec.analysis;
    const role = rec.id === state.aId ? badge(translate("A · morceau"), "ok")
      : !state.targetId && rec.id === state.bId ? badge(translate("B · référence"), "info") : null;
    const open = state.portionId === rec.id;
    const btn = el("button", { class: "btn small", type: "button" }, open ? translate("Fermer") : translate("Portion…"));
    btn.addEventListener("click", () => {
      state.portionId = open ? "" : rec.id;
      state.portionSel = null;
      renderList();
    });
    const node = fileLine({
      name: rec.name,
      meta: portionMeta(a),
      ic: "i-wave",
      extra: [rec.source ? badge("portion", "info") : null, role, btn].filter(Boolean),
    });
    const wrap = el("div", {}, node);
    if (open) wrap.append(portionPanel(rec));
    return wrap;
  }));
}

/** Ce qui est réellement mesuré sur ce fichier (B4) : portion, niveau, énergie, fenêtres. */
function portionMeta(a) {
  const bits = [];
  if (a.range) {
    bits.push(translate`portion ${fmt.dur(a.range[0])}–${fmt.dur(a.range[1])} (${fmt.dur(a.range[1] - a.range[0])})`);
  } else {
    bits.push(fmt.dur(a.duration_s));
  }
  bits.push(a.channels === 1 ? "mono" : translate("stéréo"), fmt.db(a.level_db));
  if (Number.isFinite(a.energy_share)) bits.push(translate`${Math.round(a.energy_share * 100)} % de l'énergie`);
  bits.push(translate`${a.frames_used}/${a.frames_total} fenêtres`);
  return bits.join(" · ");
}

/** Outil de portion (B4) : courbe de loudness, sélection à la souris, analyse. */
function portionPanel(rec) {
  const a = rec.analysis;
  const dur = a.duration_s;
  const sel = state.portionSel || (a.range ? [a.range[0], a.range[1]] : [0, dur]);
  const canvas = el("canvas", {
    style: { width: "100%", height: "96px", display: "block", cursor: "crosshair", touchAction: "none" },
  });
  const in0 = numberField({ label: translate("Début"), min: 0, max: dur, step: 0.1, value: sel[0].toFixed(1), unit: "s" });
  const in1 = numberField({ label: translate("Fin"), min: 0, max: dur, step: 0.1, value: sel[1].toFixed(1), unit: "s" });
  const hint = el("div", { class: "muted", style: { fontSize: "12.5px" } },
    translate("Glissez sur la courbe pour choisir la portion analysée."));
  const current = () => {
    const s = state.portionSel || [Number(in0.get()), Number(in1.get())];
    const t0 = Number.isFinite(s[0]) ? Math.min(Math.max(s[0], 0), dur) : 0;
    const t1 = Number.isFinite(s[1]) ? Math.min(Math.max(s[1], 0), dur) : dur;
    return [t0, t1];
  };
  const redraw = () => drawLoudness(canvas, { points: a.loudness || [], sel: current(), onSel });
  const onSel = (range, done) => {
    state.portionSel = range;
    if (document.activeElement !== in0.input) in0.set(range[0].toFixed(1));
    if (document.activeElement !== in1.input) in1.set(range[1].toFixed(1));
    redraw();
    if (done) hint.textContent = translate`Portion de ${fmt.dur(range[0])} à ${fmt.dur(range[1])} `
      + `(${fmt.dur(range[1] - range[0])}).`;
  };
  in0.input.addEventListener("change", () => { state.portionSel = current(); redraw(); });
  in1.input.addEventListener("change", () => { state.portionSel = current(); redraw(); });
  const go = el("button", { class: "btn primary", type: "button" }, translate("Analyser cette portion"));
  go.addEventListener("click", () => busy(go, async () => {
    const [t0, t1] = current();
    if (!(t1 > t0)) throw new Error(translate("La fin de la sélection doit suivre le début."));
    const out = await api("/api/tonalmatch/analyze/range", { method: "POST", json: { id: rec.id, t0, t1 } });
    const f = out.file;
    state.portionId = "";
    state.portionSel = null;
    applyState(out.state);
    toast(translate`Portion créée : ${f.name} · ${Math.round((f.analysis.energy_share || 0) * 100)} % de l'énergie.`);
    refreshPair();
  }, translate("Analyse…")));
  requestAnimationFrame(redraw);
  return el("div", { class: "stack", style: { padding: "10px 0 4px" } },
    el("div", { class: "muted", style: { fontSize: "12.5px" } },
      translate("Niveau à court terme et intervalle sélectionné")),
    canvas,
    el("div", { class: "row", style: { alignItems: "flex-end", gap: "10px" } },
      el("div", { style: { flex: "1", minWidth: "110px" } }, in0),
      el("div", { style: { flex: "1", minWidth: "110px" } }, in1),
      go),
    hint);
}

// ------------------------------------------------------------------ courbes A/B
async function refreshPair(keep = false) {
  if (!keep) invalidate();
  const version = ++comparison;
  state.curves = {};
  clear(noticeBox);
  renderList();
  fillSelects();
  const { aId, bId } = state;
  const spec = targetSpec();
  if (!aId || (!spec && (!bId || aId === bId))) {
    state.curves = {};
    if (aId && bId && aId === bId && !spec) {
      clear(noticeBox, notice("warn", translate("Le morceau A et la référence B doivent être deux fichiers différents.")));
    }
    drawCharts();
    return;
  }
  try {
    const [ra, rb] = await Promise.all([
      api(`/api/tonalmatch/analysis/${aId}?ratio=12`),
      spec ? targetInfo(spec) : api(`/api/tonalmatch/analysis/${bId}?ratio=12`)]);
    if (version !== comparison) return;
    state.curves = {
      a: ra.analysis.bands,
      b: spec ? { centers: rb.centers, curve: rb.curve } : rb.analysis.bands,
    };
    clear(noticeBox);
  } catch (e) {
    if (version !== comparison) return;
    clear(noticeBox, notice("err", e.message));
  }
  drawCharts();
}

// ------------------------------------------------------------------ calcul
async function compute() {
  const version = comparison;
  const spec = targetSpec();
  if (!state.aId) throw new Error(translate("Choisissez le morceau à corriger (A)."));
  if (!spec && (!state.bId || state.aId === state.bId)) {
    throw new Error(translate("Choisissez A et B (deux fichiers différents), ou une cible enregistrée."));
  }
  const body = spec ? { a: state.aId, target: spec } : { a: state.aId, b: state.bId };
  body.profile = state.profile;
  body.strength = state.strength / 100;
  const out = await api("/api/tonalmatch/eq/compute", { method: "POST", json: body });
  if (version !== comparison) return;
  audioEl.pause();
  stopSolo();
  state.eq = out.eq;
  state.dirty = false;
  renderAll();
  if (!root.classList.contains("hidden")) focusSection(chartsCard);
  toast(translate`Égalisation calculée avec ${fmt.count(state.eq.stats.n_filters, translate("filtre"))}.`);
}

async function evalFilters() {
  const version = comparison;
  const out = await api("/api/tonalmatch/eq/eval", { method: "POST", json: { filters: readTable(), eq_id: state.eq.id } });
  if (version !== comparison) return;
  audioEl.pause();
  stopSolo();
  state.eq = out.eq;
  state.dirty = false;
  renderAll();
}

function readTable() {
  return (state.eq?.filters || []).map((f) => ({
    type: f.type, freq: Number(f.freq), gain: Number(f.gain), q: Number(f.q),
  }));
}

// ------------------------------------------------------------------ vérification
async function verify() {
  const version = comparison;
  const out = await api("/api/tonalmatch/eq/verify", { method: "POST", json: { eq_id: state.eq.id } });
  if (version !== comparison) return;
  audioEl.pause();
  stopSolo();
  state.eq = out.eq;
  renderAll();
  const v = state.eq.verify;
  if (!root.classList.contains("hidden")) focusSection(verifyCard);
  toast(translate`Écart mesuré après correction de ${fmt.num(v.rms_residual, 2)} dB RMS.`);
}

// ------------------------------------------------------------------ rendu
function shortcut(text, section) {
  const button = el("button", { class: "btn", type: "button" }, text);
  button.addEventListener("click", () => focusSection(section));
  return button;
}

function artifactUrl(route, params = {}) {
  const query = new URLSearchParams({ eq_id: state.eq.id, ...params });
  return `/api/tonalmatch/eq/${route}?${query}`;
}

function renderOutput() {
  const eq = state.eq;
  filtersCard.hidden = !eq;
  exportCard.hidden = !eq?.filters.length || state.dirty;
  verifyCard.hidden = !eq?.verify || state.dirty;
  statsCard.hidden = !eq || state.dirty;
  adviceCard.hidden = !eq?.advice?.length || state.dirty;
  responseChart.hidden = !eq || state.dirty;
  warnBox.hidden = state.dirty;
  if (!state.files.length) { context.output(null); return; }
  if (!eq) {
    context.output({
      title: btnCalc.disabled ? translate("Choisissez le mix et sa référence") : translate("Sources prêtes pour la comparaison"),
      sub: translate("A désigne le mix à corriger. B peut être un fichier ou une cible."),
      actions: [btnCalc],
    });
    return;
  }
  if (state.dirty) {
    context.output({ title: translate("Filtres modifiés"), sub: translate("Réappliquez les filtres pour actualiser l’analyse."), actions: [btnApply] });
    return;
  }
  const verified = !!eq.verify;
  const residual = verified ? eq.verify.rms_residual : eq.stats.rms_final;
  const actions = [shortcut(translate("Filtres"), filtersCard)];
  if (verified) actions.push(shortcut(translate("Écoute A/B"), verifyCard), btnWav);
  else if (eq.filters.length) actions.push(btnVerify);
  else actions.push(shortcut(translate("Mesures"), statsCard));
  context.output({
    title: translate`Écart ${verified ? translate("mesuré") : translate("estimé")} · ${fmt.num(eq.stats.rms_initial, 2)} → ${fmt.num(residual, 2)} dB RMS`,
    sub: `${fmt.count(eq.filters.length, translate("filtre"))} · ${eq.stats.reason}`,
    actions,
  });
}

function renderAll() {
  fillSelects();
  drawCharts();
  renderStats();
  renderAdvice();
  renderTable();
  renderWarnings();
  renderExports();
  renderVerify();
}

// ------------------------------------------------------------------ en mots (B6)
const ADVICE_ICONS = { zone: "i-tonalmatch", ecart: "i-sliders", variation: "i-wave", placement: "i-check" };

function renderAdvice() {
  if (!adviceBox) return;
  const items = state.eq?.advice || [];

  clear(adviceBox, items.map((it) => el("div", { class: "tonal-note" },
    icon(ADVICE_ICONS[it.kind] || "i-tonalmatch"),
    el("span", { style: { fontSize: "13px", lineHeight: "1.5" } }, it.message))));
}

function color(name, i) { return cssVar(PALETTE[i], "#2f5bd3"); }

/** Libellé de fréquence : 440 Hz / 1,2 kHz / 8 kHz. */
function hzLabel(f) {
  if (f >= 1000) return `${fmt.num(f / 1000, f < 10000 ? 1 : 0)} kHz`;
  return `${fmt.num(f, 0)} Hz`;
}

function dot(colorCss, label) {
  return el("span", { class: "row", style: { gap: "6px", fontSize: "12.5px", color: "var(--muted)" } },
    el("span", { style: { width: "12px", height: "12px", borderRadius: "3px", background: colorCss, display: "inline-block" } }),
    el("span", {}, label));
}

function drawCharts() {
  const eq = state.dirty ? null : state.eq;
  chartsCard.hidden = !eq && !state.curves.a;
  const ca = eq?.centers || state.curves.a?.centers || [];
  const cA = eq?.a_curve || state.curves.a?.curve || [];
  const cB = eq?.b_curve || state.curves.b?.curve || [];
  const lines1 = [];
  const lines2 = [];
  const bands1 = [];
  const leveled = state.view === "leveled" && !!eq?.tolerance;
  const broad = state.view === "broad" && !!eq?.stats?.zones_before;

  if (state.view === "fine" || (!leveled && !broad)) {
    if (cA.length) lines1.push({ centers: ca, values: cA, color: color("cA", 0), width: 2 });
    if (cB.length) lines1.push({ centers: ca, values: cB, color: color("cB", 1), width: 2 });
    if (eq?.theo?.length) lines1.push({ centers: ca, values: eq.theo, color: color("c3", 2), width: 2, dash: [6, 4] });
  } else if (leveled) {
    // Leveled (B1) : 0 dB = conformité à la cible, bande = tolérance de B,
    // courbe de A = écart, EQ proposée superposée, écart après correction.
    bands1.push({ x: ca, lo: eq.tolerance.map((t) => -t), hi: eq.tolerance,
      color: "rgba(47,91,211,.13)" });
    lines1.push({ centers: ca, values: eq.gap, color: color("cA", 0), width: 2 });
    if (eq.eq_curve?.length) lines1.push({ centers: ca, values: eq.eq_curve, color: color("c4", 3), width: 2, dash: [6, 4] });
    if (eq.residual?.length) lines1.push({ centers: ca, values: eq.residual, color: color("c5", 4), width: 1.6 });
  }
  if (eq?.eq_curve?.length) lines2.push({ centers: ca, values: eq.eq_curve, color: color("c4", 3), width: 2 });
  if (eq?.residual?.length) lines2.push({ centers: ca, values: eq.residual, color: color("c5", 4), width: 1.6 });
  if (eq?.verify?.residual?.length) {
    lines2.push({ centers: ca, values: eq.verify.residual, color: color("c6", 5), width: 2.4, dash: [2, 3] });
  }

  clear(viewNote);
  if (state.view === "fine") {
    viewNote.append(translate("Niveau absolu en dB"));
  } else if (state.view === "leveled") {
    viewNote.append(leveled ? translate("0 dB = conformité à la cible, pas 0 dBFS")
      : translate("Calculez l’égalisation pour voir les écarts."));
  } else {
    viewNote.append(broad ? translate("Écart moyen par zone (dB)")
      : translate("Calculez l’égalisation pour voir les zones."));
  }

  const refTarget = eq ? eq.b?.kind === "target" : !!state.targetId;
  const refName = nameOf(eq?.b, state.targetName || "B");
  const refKind = refTarget ? translate("cible") : translate("référence");
  clear(legend1,
    broad ? dot(color("c4", 3), translate("4 zones : écart signé moyen avant / après"))
      : leveled ? dot(color("cA", 0), translate("Écart A − B (0 dB = conforme)")) : null,
    !broad && (leveled ? eq?.eq_curve?.length : cA.length)
      ? dot(leveled ? color("c4", 3) : color("cA", 0),
        leveled ? translate("Correction proposée") : translate`${nameOf(eq?.a, "A")} · morceau`) : null,
    !broad && !leveled && cB.length ? dot(color("cB", 1), `${refName} · ${refKind}`) : null,
    !broad && leveled ? dot(color("c5", 4), translate("Écart après correction")) : null,
    !broad && !leveled && eq?.theo?.length ? dot(color("c3", 2), translate("A corrigé (théorique)")) : null,
    leveled && eq?.tolerance ? dot("rgba(47,91,211,.35)", translate("Zone de tolérance de B")) : null);
  clear(legend2,
    eq?.eq_curve?.length ? dot(color("c4", 3), translate("Correction calculée (dB)")) : null,
    eq?.residual?.length ? dot(color("c5", 4), translate("Écart résiduel (théorique)")) : null,
    eq?.verify?.residual?.length ? dot(color("c6", 5), translate("Écart résiduel (mesuré sur le fichier)")) : null);

  draw1 = ca.length && !broad
    ? { lines: lines1, bands: bands1, xRange: [16, 22000], onClick: onSpectrumClick, onMove: onSpectrumMove,
        cursor: state.soloFreq }
    : null;
  draw2 = lines2.length ? { lines: lines2, xRange: [16, 22000] } : null;
  redraw1();
  redraw2();
}

function nameOf(entry, fallback) {
  return entry?.name || fallback;
}

function redraw1() {
  if (!canvas1) return;
  if (!state.dirty && state.view === "broad" && state.eq?.stats?.zones_before) {
    offSpectrumEvents(canvas1);                    // plus de clic solo sur ce tracé
    const st = state.eq.stats;
    drawBroad(canvas1, { labels: st.zone_labels, before: st.zones_before, after: st.zones_after });
    return;
  }
  draw1 ? drawSpectrum(canvas1, draw1) : blank(canvas1);
}
function redraw2() { if (canvas2) draw2 ? drawSpectrum(canvas2, draw2) : blank(canvas2); }

function blank(canvas) {
  const ctx = canvas.getContext("2d");
  ctx && ctx.clearRect(0, 0, canvas.width, canvas.height);
}

function renderStats() {
  const eq = state.eq;
  if (!eq) {
    clear(statsBox, el("div", { class: "empty" }, translate("Choisissez A et B, puis calculez l'égalisation.")));
    return;
  }
  const st = eq.stats;
  const v = eq.verify;
  const items = [
    [translate("Écart initial"), `${fmt.num(st.rms_initial, 2)}`, "dB RMS"],
    [translate("Résiduel"), `${fmt.num(st.rms_final, 2)}`, "dB RMS"],
    [translate("Bandes dans la zone"),
      st.conformity_before == null ? translate("Sans objet")
        : `${fmt.num(st.conformity_before, 0)} % → ${fmt.num(st.conformity_after, 0)} %`, ""],
    [translate("Hors zone"), st.out_of_zone_rms_before == null ? translate("Sans objet")
      : `${fmt.num(st.out_of_zone_rms_before, 2)} → ${fmt.num(st.out_of_zone_rms_after, 2)}`, "dB RMS"],
    [translate("Filtres"), `${st.n_filters} / ${st.max_filters}`, ""],
  ];
  if (!v && eq.makeup_gain_db != null)
    items.push([translate("Gain estimé avant vérification"),
      `${eq.makeup_gain_db > 0 ? "+" : ""}${fmt.num(eq.makeup_gain_db, 2)}`, "dB (LUFS)"]);
  if (v) items.push(
    [translate("Bandes dans la zone (mesuré)"),
      v.conformity == null ? translate("Sans objet")
        : `${fmt.num(v.conformity_before, 0)} % → ${fmt.num(v.conformity, 0)} %`, ""],
    [translate("Résiduel mesuré"), `${fmt.num(v.rms_residual, 2)}`, "dB RMS"],
    [translate("True Peak après"), `${fmt.num(v.true_peak_after_db, 2)}`, "dBTP"]);
  // tableau des 4 zones (C5) : écart signé moyen avant → après
  if (st.zones_before) {
    st.zone_labels.forEach((lab, i) => {
      const b = st.zones_before[i], a = st.zones_after && st.zones_after[i];
      const fmtz = (x) => (x == null ? "–" : `${x > 0 ? "+" : ""}${fmt.num(x, 1)}`);
      items.push([lab, `${fmtz(b)} → ${fmtz(a)}`, "dB"]);
    });
  }
  // indicateurs (B2) : A vs B, affichés pour expliquer ce qu'une EQ ne corrige pas
  if (eq.extras?.a) {
    const labels = { psr_db: "PSR", lra_db: "LRA", crest_low_db: translate("Crête des graves"),
      corr_lr: translate("Corrélation L/R"), side_mid_db: "Side/Mid" };
    for (const [k, lab] of Object.entries(labels)) {
      const va = eq.extras.a[k], vb = eq.extras.b?.[k];
      if (va == null && vb == null) continue;
      const f = (x) => (x == null ? "n/a" : `${fmt.num(x, k === "corr_lr" ? 2 : 1)}`);
      items.push([lab, `${f(va)} (A) · ${f(vb)} (B)`, ""]);
    }
  }
  clear(statsBox,
    stats(items),
    el("div", { class: "row", style: { marginTop: "10px" } },
      badge(st.reason, st.target_met ? "ok" : "warn"),
      eq.offset_db ? badge(translate`décalage de comparaison ${eq.offset_db > 0 ? "+" : ""}${fmt.num(eq.offset_db, 1)} dB (non appliqué)`, "") : null));
}

// ------------------------------------------------------------------ table des filtres
function renderTable() {
  const eq = state.eq;
  if (!eq) {
    clear(tableBox, el("div", { class: "empty" }, translate("Aucun calcul.")));
    return;
  }
  const head = el("tr", {},
    el("th", {}, "#"), el("th", {}, "Type"), el("th", { style: { textAlign: "right" } }, translate("Fréquence")),
    el("th", { style: { textAlign: "right" } }, "Gain"), el("th", { style: { textAlign: "right" } }, "Q"), el("th", {}));
  const [cap, qMin, qMax] = { doux: [4, .5, 1.5], standard: [6, .5, 2.5], precis: [9, .5, 4], legacy: [40, .3, 18] }[state.profile];
  const rows = eq.filters.map((f, i) => {
    const type = el("select", { class: "input" },
      TYPES.map(([v, l]) => el("option", { value: v }, l)));
    type.value = f.type;
    type.addEventListener("change", () => { f.type = type.value; markDirty(); });
    const freq = num(f.freq, 1, Math.min(20000, eq.rate / 2 - 1), 0.1, (v) => { f.freq = v; markDirty(); });
    const gain = num(f.gain, -cap, cap, 0.1, (v) => { f.gain = v; markDirty(); });
    const q = num(f.q, qMin, qMax, 0.01, (v) => { f.q = v; markDirty(); });
    [type, freq, gain, q].forEach((input, j) => input.setAttribute("aria-label", translate`${["Type", translate("Fréquence"), "Gain", translate("Facteur Q")][j]} du filtre ${i + 1}`));
    const del = el("button", { class: "btn", type: "button", title: translate("Retirer ce filtre") }, "✕");
    del.addEventListener("click", () => { eq.filters.splice(i, 1); markDirty(); renderTable(); });
    return el("tr", {},
      el("td", {}, String(i + 1)),
      el("td", {}, type),
      el("td", { style: { textAlign: "right" } }, freq),
      el("td", { style: { textAlign: "right" } }, gain),
      el("td", { style: { textAlign: "right" } }, q),
      el("td", {}, del));
  });
  const foot = el("div", { class: "row", style: { marginTop: "10px" } },
    btnOpt = el("button", { class: "btn", type: "button" }, translate("Recalculer automatiquement")),
    btnAdd = el("button", { class: "btn", type: "button" }, translate("Ajouter une cloche")),
    dirtyBox);
  btnOpt.addEventListener("click", () => {
    if (!state.dirty || confirm(translate("Remplacer les réglages manuels par les filtres automatiques ?"))) {
      busy(btnOpt, compute, translate("Optimisation…"));
    }
  });
  btnAdd.disabled = eq.filters.length >= eq.stats.max_filters;
  btnAdd.addEventListener("click", () => {
    eq.filters.push({ i: eq.filters.length + 1, type: "bell", type_label: translate("Cloche"), freq: 1000, gain: 0, q: 1.0 });
    markDirty();
    renderTable();
  });
  clear(dirtyBox, state.dirty ? badge(translate("modifié · à réappliquer"), "warn") : badge(translate("appliqué aux courbes"), "ok"));
  clear(tableBox,
    el("div", { class: "table-wrap" }, el("table", { class: "table" }, el("thead", {}, head), el("tbody", {}, rows))),
    el("div", { class: "muted", style: { fontSize: "12.5px", marginTop: "8px" } },
      translate`Ce profil accepte des gains de −${cap} à +${cap} dB et un facteur Q de ${fmt.num(qMin, 1)} à ${fmt.num(qMax, 1)}.`),
    foot);
}

function num(value, min, max, step, onChange) {
  const input = el("input", { class: "input", type: "number", min: String(min), max: String(max),
    step: String(step), value: String(Number(value).toFixed(step < 0.1 ? 2 : 1)),
    style: { width: "88px", textAlign: "right" } });
  input.addEventListener("change", () => {
    const v = input.valueAsNumber;
    if (!Number.isFinite(v)) { input.value = String(value); return; }
    value = Math.min(max, Math.max(min, v));
    input.value = String(value);
    onChange(value);
  });
  return input;
}

function markDirty() {
  comparison++;
  state.dirty = true;
  state.eq.verify = null;
  audioEl.pause();
  stopSolo();
  context.status(translate("Filtres modifiés"));
  renderOutput();
  drawCharts();
  clear(dirtyBox, badge(translate("modifié · à réappliquer"), "warn"));
}

// ------------------------------------------------------------------ alertes
function renderWarnings() {
  const eq = state.eq;
  const warns = eq?.warnings || [];
  clear(warnBox);
  if (!warns.length) {
    return;
  }
  clear(warnBox, warns.map((w) => notice(
    w.kind === "gain_eleve" || w.kind === "info_absente" ||
    w.kind === "ecart_non_corrigeable" || w.kind === "coupure_codec" || w.kind === "correction_partielle" || w.kind === "indicateur" ? "warn" : "info", w.message)));
}

// ------------------------------------------------------------------ vérification / A/B
function renderVerify() {
  const eq = state.eq;
  const v = eq?.verify;
  if (!v || state.dirty) {
    clear(verifyBox);
    return;
  }
  if (audioEl.dataset.eq !== eq.id) {
    audioEl.dataset.eq = eq.id;
    audioEl.src = artifactUrl("preview", { which: "a" });
    abSeg.set("a");
  }
  clear(verifyBox,
    abSeg, audioEl,
    el("small", { class: "muted" }, translate("L’écoute compense la différence de volume. Le WAV conserve le niveau de sortie après sécurité.")),
    el("div", { class: "stack" },
      stats([
        [translate("Bandes dans la zone (mesuré)"),
          v.conformity == null ? translate("Sans objet")
            : `${fmt.num(v.conformity_before, 0)} % → ${fmt.num(v.conformity, 0)} %`, ""],
        [translate("Hors zone mesuré"),
          v.out_of_zone_rms == null ? translate("Sans objet")
            : `${fmt.num(v.out_of_zone_rms_before, 2)} → ${fmt.num(v.out_of_zone_rms, 2)}`, "dB RMS"],
        [translate("Résiduel mesuré"), `${fmt.num(v.rms_residual, 2)}`, "dB RMS"],
        [translate("Sécurité incluse dans le WAV"), `${v.safety_gain_db > 0 ? "+" : ""}${fmt.num(v.safety_gain_db, 2)}`, "dB"],
        [translate("Gain sur la source après EQ"),
          v.channel_gain_db == null ? "–"
            : `${v.channel_gain_db > 0 ? "+" : ""}${fmt.num(v.channel_gain_db, 2)}`, "dB"],
        [translate("LUFS corrigé"), `${fmt.num(v.ab.lufs_corrected, 1)}`, "LUFS"],
      ]),
      el("div", { class: "row" },
        badge(`True Peak ${fmt.num(v.true_peak_before_db, 1)} → ${fmt.num(v.true_peak_after_db, 1)} dBTP`,
          v.true_peak_after_db <= v.target_tp_db + 0.05 ? "ok" : "warn"),
        badge(translate`Gain de préécoute ${fmt.db(v.ab.preview_gain_db)}`, "")),
      el("p", { class: "field-help" }, translate("Sur la piste source, appliquez le gain une seule fois après le dernier égaliseur. Le WAV exporté contient déjà les filtres et l’atténuation de sécurité."))));
}

function switchAB(which) {
  const t = audioEl.currentTime;
  const playing = !audioEl.paused;
  audioEl.src = artifactUrl("preview", { which });
  audioEl.onloadedmetadata = () => {
    audioEl.currentTime = Math.min(t, audioEl.duration || t);
  };
  if (playing) audioEl.play().catch(() => {});
}

// ------------------------------------------------------- solo de bande (B5)
/** Source du solo selon le segment A/B : original ou corrigé (jamais la cible). */
function soloSource() {
  return abSeg?.get() === "a" ? "a" : "corrected";
}

function onSpectrumMove(f) { state.hoverFreq = f; }

async function onSpectrumClick(f) {
  state.soloFreq = Math.round(f);
  redraw1();
  await startSolo(state.soloFreq);
}

async function startSolo(f) {
  if (!state.eq || state.dirty) { toast(translate("Calculez l’égalisation avant d’isoler une bande.")); return; }
  const request = ++soloRequest;
  const which = state.eq.verify ? soloSource() : "a";
  const url = artifactUrl("solo", { which, f, q: 1 });
  try {
    const res = await api(url, { raw: true });          // 422 → message lisible
    const blob = await res.blob();
    if (request !== soloRequest || root.classList.contains("hidden")) return;
    if (soloEl.dataset.url) URL.revokeObjectURL(soloEl.dataset.url);
    const objUrl = URL.createObjectURL(blob);
    audioEl.pause();
    soloEl.dataset.url = objUrl;
    soloEl.style.display = "";
    soloEl.src = objUrl;
    soloEl.currentTime = 0;
    state.soloOn = true;
    soloEl.play().catch(() => {});
    btnSoloStop.style.display = "";
    clear(soloNote, translate`Solo ${hzLabel(f)} · ${which === "a" ? "A (original)" : translate("corrigé")} — même niveau d'écoute.`);
  } catch (e) {
    toast(e.message, "err");
  }
}

function stopSolo() {
  soloRequest++;
  soloEl.pause();
  soloEl.removeAttribute("src");
  soloEl.style.display = "none";
  if (soloEl.dataset.url) URL.revokeObjectURL(soloEl.dataset.url);
  delete soloEl.dataset.url;
  state.soloOn = false;
  btnSoloStop.style.display = "none";
  clear(soloNote, translate("Cliquez sur la courbe pour isoler une bande · Alt maintenu = solo momentané."));
}

/** Alt maintenu : solo momentané de la bande survolée (relâchement = arrêt). */
async function altSolo(down) {
  if (down) {
    if (state.soloOn) return;
    const f = state.hoverFreq ?? state.soloFreq;
    if (!f) return;
    altHeld = true;
    state.soloFreq = Math.round(f);
    redraw1();
    await startSolo(state.soloFreq);
  } else if (altHeld) {
    altHeld = false;
    stopSolo();
  }
}

// ------------------------------------------------------------------ exports
function renderExports() {
  const eq = state.eq;
  if (!eq || state.dirty || !eq.filters.length) {
    clear(exportBox, el("div", { class: "empty" }, translate("Aucun calcul à exporter.")));
    return;
  }
  const exp = (fmtKey, label) => {
    const b = el("button", { class: "btn", type: "button" }, label);
    b.addEventListener("click", () => downloadUrl(artifactUrl("export", { fmt: fmtKey })));
    return b;
  };
  clear(exportBox,
    el("div", { class: "row" }, exp("txt", translate("Texte")), exp("csv", "CSV"), exp("json", "JSON"), exp("logic", translate("Fiche Logic Pro"))),
    el("p", { class: "muted", style: { marginTop: "8px" } },
      translate("La fiche Logic Pro répartit les filtres sur les bandes 2 à 7 de chaque Channel EQ. La réanalyse active le téléchargement du WAV.")));
}
