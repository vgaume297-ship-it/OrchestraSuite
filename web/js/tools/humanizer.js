import { translate, translateError } from "../i18n.js";
// Humanizer : vélocité, micro-timing, swing, dérive, CC de phrasé, courbes de phrase.
// Modèle envoyé au serveur : réglages globaux (bloc « default ») + surcharges par piste (« tracks »).
// L'écran compose ces réglages à partir d'un caractère (Discret, Naturel, Expressif),
// d'une intensité, d'une cohérence d'ensemble, de multiplicateurs par famille d'instruments,
// puis des réglages fins et des surcharges explicites par piste.

import {
  advanced, api, b64ToBlob, badge, busy, card, checkField, clear, downloadBlob, dropzone, el, fileLine, fmt,
  icon, notice, numberField, segmented, selectField, specControl, stats, textField, toast, toolHeader, upload,
} from "../ui.js";
import { midiImportMessage } from "../imports.js";
import { CurveEditor } from "../curve.js";
import { Player, PianoRoll, parseMidi } from "../midi.js";

const LS_KEY = "suite.humanizer.v2";
const LS_OLD = "suite.humanizer.v1";

const GUIDE = [
  el("h3", {}, translate("Choisir un point de départ")),
  el("p", {}, translate("Importez un MIDI ou ouvrez le résultat du tri des articulations. Sélectionnez un caractère de jeu. L’intensité agit sur l’amplitude des variations. La cohésion règle la part de mouvement commune aux musiciens.")),
  el("h3", {}, translate("Protéger les commandes de jeu")),
  el("p", {}, translate("Vérifiez les notes très graves signalées. Certaines banques s’en servent pour changer d’articulation. Excluez-les du traitement après avoir vérifié la tessiture de la piste.")),
  el("h3", {}, translate("Travailler par famille ou par piste")),
  el("p", {}, translate("Ajustez le placement et la dynamique des familles, puis précisez les exceptions piste par piste. Une valeur définie sur une piste remplace le réglage collectif correspondant.")),
  el("h3", {}, translate("Dessiner une phrase")),
  el("p", {}, translate("Réglez l’attraction vers la courbe au-dessus de zéro pour guider la vélocité. Les contrôleurs CC1 et CC11 existants peuvent fournir le tracé initial. L’assistant est facultatif.")),
  el("h3", {}, translate("Comparer deux versions")),
  el("p", {}, translate("Lancez l’humanisation avec ⌘ Entrée ou Ctrl Entrée. Comparez les attaques et les vélocités avec le lecteur et la grille de notes. Le timbre du lecteur est synthétique. Vérifiez le rendu avec votre banque de sons.")),
  el("h3", {}, translate("Reproduire une variante")),
  el("p", {}, translate("Conservez le MIDI source, les réglages et la graine du résultat. À version identique du moteur, ces trois éléments permettent de retrouver la même variation.")),
];

// ---------------------------------------------------------------------------
// Caractères : jeux de valeurs réelles du moteur (intensité 50 % = ces valeurs)
// ---------------------------------------------------------------------------

const CHARS = [
  { id: "discret", title: translate("Discret"), text: translate("Légères variations de vélocité et de placement. Aucune dérive du tempo."),
    ensemble: 0.6, beats: 1,
    values: { velocity_std: 4, velocity_walk: 0.7, accent_strength: 3, timing_std_ms: 5, timing_walk: 0.6, drift_amount: 0, swing: 0 } },
  { id: "naturel", title: translate("Naturel"), text: translate("Reprend les valeurs de vélocité, de placement et de phrasé définies dans Réglages."),
    ensemble: null, beats: 1, values: {} },  // = valeurs par défaut du moteur (ou celles de l'onglet Réglages)
  { id: "expressif", title: translate("Expressif"), text: translate("Accents plus marqués, décalages plus amples et dérive progressive du placement."),
    ensemble: 0.7, beats: 1,
    values: { velocity_std: 12, velocity_walk: 0.75, accent_strength: 9, timing_std_ms: 14, timing_walk: 0.6,
      timing_noise_model: "arfima", arfima_d: 0.3, drift_amount: 15, drift_step_ms: 800, ensemble_walk: 0.7, swing: 0 } },
];

// Amplitudes mises à l'échelle par le curseur « Intensité »
const SCALED = ["velocity_std", "timing_std_ms", "accent_strength", "drift_amount", "cc_std", "generate_cc_range", "curve_residual_noise_std"];

// ---------------------------------------------------------------------------
// Familles d'instruments (d'après le nom de piste, puis le programme General MIDI)
// ---------------------------------------------------------------------------

const FAMILIES = [
  { id: "cordes", label: translate("Cordes"), on: true, dyn: 100, pla: 100 },
  { id: "bois", label: translate("Bois"), on: true, dyn: 100, pla: 100 },
  { id: "saxophones", label: "Saxophones", on: true, dyn: 100, pla: 100 },
  { id: "cuivres", label: translate("Cuivres"), on: true, dyn: 100, pla: 100 },
  { id: "rythmique", label: translate("Rythmique"), on: true, dyn: 100, pla: 75 },
  { id: "percussions", label: translate("Percussions"), on: false, dyn: 100, pla: 100 },
  { id: "autres", label: translate("Autres"), on: true, dyn: 100, pla: 100 },
];

const RULES = [
  ["percussions", /\b(drums?|batterie|kit|perc|percussions?|cymbals?|cymbales?|snare|caisse claire|hi-?hat|charleston|toms?|kick|grosse caisse|congas?|bongos?|timbales?|timbal|timpani|cowbell|claves?|guiro|shakers?|maracas?|tambourin|tambourine|pandeiro|triangle|castagnettes?|castanets|gong|tam-tam|cajon|agogo|woodblocks?|temple blocks?|cabasa|chimes|cloches)\b/],
  ["saxophones", /sax/],
  ["bois", /\b(flutes?|flauto|piccolo|ottavino|oboes?|hautbois|cor anglais|english horn|clarinets?|clarinettes?|clarinetto|bassoons?|bassons?|fagott|contrabassoon|contrebasson|recorder|woodwinds?|bois|fl|ob|cl|bsn)\b/],
  ["cuivres", /\b(trumpets?|trompettes?|tromba|trombones?|horns?|cors?|corno|tubas?|cornet|flugel|flugelhorn|bugle|euphonium|brass|cuivres|tpt|tbn|hn)\b/],
  ["basse_cordes", /\b(contrabass(es)?|contrebasses?|double bass)\b/],
  ["cordes", /\b(violins?|violons?|violino|violas?|altos?|cellos?|violoncelles?|violoncello|harp|harpe|strings|cordes|vln|vla|vc|vlc)\b/],
  ["rythmique", /\b(piano|pno|guitars?|guitares?|gtr|bass|basse|upright|keys|keyboards?|clavier|organ|orgue|rhodes|wurli(tzer)?|clavinet|e-?piano|synth|vibraphone|vibes|marimba|xylophone|glockenspiel|glock|celesta|accordion|accordeon|banjo|ukulele|mandolin)\b/],
];

// Note la plus grave jouable (MIDI) : au-dessous, des notes isolées sont probablement des keyswitches
const LOWEST = [
  [/piccolo|ottavino/, 74], [/bass flute|flute basse/, 48], [/alto flute|flute alto/, 55], [/flute|flauto/, 59],
  [/cor anglais|english horn/, 52], [/oboe|hautbois/, 58],
  [/bass clarinet|clarinette basse/, 34], [/clarinet|clarinette/, 50],
  [/contrabassoon|contrebasson/, 21], [/bassoon|basson|fagott/, 34],
  [/soprano sax/, 56], [/alto sax/, 49], [/tenor sax/, 44], [/bass sax/, 32], [/bari|baryton/, 36], [/sax/, 32],
  [/bass trombone|trombone basse/, 33], [/trombone/, 40], [/tuba/, 26], [/trumpet|trompette|cornet|flugel|bugle/, 52],
  [/horn|\bcors?\b/, 34],
  [/violin|violon/, 55], [/viola|\baltos?\b/, 48], [/cello|violoncelle/, 36], [/contrabass|contrebasse|double bass|upright/, 24],
  [/harp|harpe/, 23], [/guitar|guitare/, 38], [/bass|basse/, 23],
  [/piano|keys|clavier|organ|orgue|synth|celesta/, 21],
];

const NOTE_NAMES = ["C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B"];
/** Nom de note à la convention Logic (do central = C3 = 60). */
const noteName = (p) => `${NOTE_NAMES[p % 12]}${Math.floor(p / 12) - 2}`;
const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

function gmFamily(program) {
  if (program === 0 || program === null || program === undefined) return null; // 0 : ambigu (valeur par défaut)
  if (program <= 39) return "rythmique";
  if (program === 47) return "percussions";
  if (program <= 51) return "cordes";
  if (program <= 55) return "autres";
  if (program <= 63) return "cuivres";
  if (program <= 67) return "saxophones";
  if (program <= 79) return "bois";
  if (program >= 112 && program <= 119) return "percussions";
  return null;
}

function detectFamily(t, jazzy) {
  if (t.batterie) return "percussions";
  const n = norm(t.nom);
  for (const [fam, re] of RULES) {
    if (!re.test(n)) continue;
    if (fam === "basse_cordes") return jazzy ? "rythmique" : "cordes";
    return fam;
  }
  return gmFamily(t.programme) || "autres";
}

/** Seuil keyswitch d'une piste : {threshold} si ses notes les plus graves sont sous la tessiture, sinon null. */
function keyswitchInfo(t) {
  if (t.batterie || t.pitch_min === null || t.pitch_min === undefined) return null;
  const n = norm(t.nom);
  const hit = LOWEST.find(([re]) => re.test(n));
  const threshold = hit ? hit[1] - 2 : 24;
  return t.pitch_min < threshold ? { threshold } : null;
}

function parseCcList(text) {
  return String(text || "").split(/[\s,;]+/).map((s) => parseInt(s, 10)).filter((n) => Number.isInteger(n) && n >= 0 && n <= 127);
}

// Paramètres affichés seulement sous condition
const VISIBLE_IF = {
  velocity_base: (g) => g.velocity_mode === "replace",
  arfima_d: (g) => g.timing_noise_model === "arfima",
  timing_walk: (g) => g.timing_noise_model !== "arfima",
  swing_unit: (g) => g.swing > 0,
  swing_ratio: (g) => g.swing > 0,
  drift_seed: (g) => g.drift_amount > 0,
  drift_step_ms: (g) => g.drift_amount > 0,
  cc_std: (g) => (g.humanize_cc || []).length > 0,
  cc_walk: (g) => (g.humanize_cc || []).length > 0,
  generate_cc_mode: (g) => (g.generate_cc || []).length > 0,
  generate_cc_base: (g) => (g.generate_cc || []).length > 0,
  generate_cc_range: (g) => (g.generate_cc || []).length > 0,
  generate_cc_walk: (g) => (g.generate_cc || []).length > 0,
  generate_cc_resolution_ms: (g) => (g.generate_cc || []).length > 0,
  generate_cc_phrase_seconds: (g) => (g.generate_cc || []).length > 0,
  legato_gap_threshold_ms: (g) => !!g.preserve_legato,
  curve_max_llm_phrases: (g) => g.curve_generation_method === "llm",
};

/** Contrôle d'un paramètre Humanizer (types du serveur : float|int|bool|enum|list_int). */
function paramControl(p, value, onChange) {
  if (p.type === "list_int") {
    const node = textField({ label: p.label, help: translate`${p.help} Exemple : « 1, 11 ».`, value: (value || []).join(", "), placeholder: translate("aucun"),
      onChange: (t) => onChange(parseCcList(t)) });
    const rawSet = node.set;
    node.get = () => parseCcList(node.input.value);
    node.set = (v) => rawSet((v || []).join(", "));
    return node;
  }
  if ((p.type === "int" || p.type === "float") && (p.nullable || p.min === null)) {
    return numberField({ label: p.label, help: p.help, min: p.min ?? undefined, max: p.max ?? undefined, step: p.step || 1,
      value, placeholder: p.nullable ? translate("automatique") : "", unit: p.unit, onChange });
  }
  const mapped = {
    ...p,
    type: p.type === "bool" ? "boolean" : p.type === "int" ? "integer" : p.type === "float" ? "number" : p.type,
    choices: p.options || undefined,
    unit: p.unit === translate("note MIDI") ? "" : p.unit,
  };
  return specControl(mapped, value, onChange);
}

function describeValue(p, v) {
  if (v === null || v === undefined || v === "") return translate("automatique");
  if (Array.isArray(v)) return v.length ? v.map((n) => `CC${n}`).join(", ") : translate("aucun");
  if (typeof v === "boolean") return v ? translate("oui") : translate("non");
  const opt = (p.options || []).find((o) => String(o.value) === String(v));
  if (opt) return opt.label;
  return `${typeof v === "number" ? fmt.num(v, Number.isInteger(v) ? 0 : 2).replace(/([,.]\d*?)0+$/, "$1").replace(/[,.]$/, "") : v}${p.unit && p.unit !== translate("note MIDI") ? ` ${p.unit}` : ""}`;
}

const sameValue = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function mount(root, ctx) {
  if (!document.querySelector('link[href="/css/tools/humanizer.css"]')) {
    document.head.append(el("link", { rel: "stylesheet", href: "/css/tools/humanizer.css" }));
  }
  root.classList.add("hum");

  let spec = null;
  let globals = {};             // bloc « default » effectivement envoyé
  let tracks = [];
  let fileInfo = null;
  let processing = false;
  let uploading = false;
  let revision = 0;
  let original = null;          // MIDI analysé côté navigateur
  let result = null;            // {parsed, stats, graine, ...}
  let dirty = false;            // réglages modifiés depuis le dernier résultat
  let aiAbort = null;
  const globalControls = {};
  const openTracks = new Set();

  // État de l'écran (enregistré dans le navigateur)
  const ui = {
    char: "naturel",
    custom: null,               // {label, values} : suggestion IA ou réglages importés
    intensity: 50,
    ensemble: null,             // 0–100 ; null = valeur du caractère
    fine: {},                   // réglages fins modifiés à la main (priment sur le caractère)
    fam: Object.fromEntries(FAMILIES.map((f) => [f.id, { on: f.on, dyn: f.dyn, pla: f.pla }])),
  };
  // État propre au fichier chargé
  let manual = {};              // indice -> {clé: valeur} (réglages par piste explicites)
  let ksOff = {};               // indice -> true : keyswitches NON protégés (case décochée)
  let famOv = {};               // indice -> famille choisie à la main

  const llmFeature = (k) => ctx.prefs?.llm?.features?.[k] !== false;
  const paramOf = (key) => spec.params.find((p) => p.key === key);

  // ---------- Persistance ----------
  function save() {
    try {
      localStorage.setItem(LS_KEY, JSON.stringify({ ui, file: fileInfo ? { source_id: fileInfo.source_id, manual, ksOff, famOv } : null }));
    } catch (e) { /* stockage indisponible */ }
  }
  function restore() {
    try {
      const v2 = JSON.parse(localStorage.getItem(LS_KEY) || "null");
      if (v2) return v2;
      const v1 = JSON.parse(localStorage.getItem(LS_OLD) || "null");   // ancienne page : réglages globaux complets
      if (v1?.globals) return { legacyGlobals: v1.globals };
    } catch (e) { /* illisible */ }
    return null;
  }

  // ---------- Composition des réglages globaux ----------
  function engineBase() {
    const out = { ...spec.defaults };
    for (const [k, v] of Object.entries(ctx.prefs?.humanizer || {})) if (k in spec.defaults) out[k] = v;
    return out;
  }
  function clampParam(key, v) {
    const p = paramOf(key);
    if (!p || typeof v !== "number" || p.min === null || p.max === null) return v;
    return Math.min(p.max, Math.max(p.min, v));
  }
  function charEnsemble(id) {
    if (id === "custom") return ui.custom?.values?.ensemble_coherence ?? spec.defaults.ensemble_coherence;
    const c = CHARS.find((x) => x.id === id);
    return c?.ensemble ?? engineBase().ensemble_coherence;
  }
  /** Réglages d'un caractère, mis à l'échelle par l'intensité (sans les réglages fins). */
  function composeChar(id = ui.char, intensity = ui.intensity) {
    let g;
    if (id === "custom" && ui.custom) {
      g = { ...spec.defaults, ...ui.custom.values };
    } else {
      const c = CHARS.find((x) => x.id === id) || CHARS[1];
      g = { ...engineBase(), ...c.values };
      const tempo = fileInfo?.global?.tempo_bpm;
      if (tempo && !("downbeat_period" in (ctx.prefs?.humanizer || {}))) {
        g.downbeat_period = Math.round((60 / tempo) * c.beats * 100) / 100;   // temps forts calés sur le tempo du fichier
      }
    }
    const f = intensity / 50;
    for (const k of SCALED) if (typeof g[k] === "number") g[k] = Math.round(g[k] * f * 10) / 10;
    g.ensemble_coherence = id === ui.char && ui.ensemble !== null ? ui.ensemble / 100 : charEnsemble(id);
    for (const k of Object.keys(g)) g[k] = clampParam(k, g[k]);
    return g;
  }
  function compose() {
    const g = { ...composeChar(), ...ui.fine };
    if (!llmFeature("humanizer_curves")) g.curve_generation_method = "heuristic";
    return g;
  }

  // ---------- Pistes : famille, keyswitches, surcharges ----------
  let jazzy = false;
  // Groupement : quand « Grouper les pistes d'un même instrument » est cochée, les pistes d'un même
  // instrument (suffixe d'articulation en moins) partagent famille et réglages propres : on les
  // traite comme UNE unité, représentée par sa première piste (le moteur fait de même).
  function unitOf(t) {
    if (globals?.group_same_instrument) {
      const g = (fileInfo?.groupes || []).find((x) => x.pistes.includes(t.indice));
      if (g) return g.pistes.map((i) => tracks.find((x) => x.indice === i)).filter(Boolean);
    }
    return [t];
  }
  const leadOf = (t) => unitOf(t)[0];
  /** Réglages propres d'une unité : ceux de ses pistes fusionnés, la première piste l'emportant
   *  (des réglages posés piste par piste avant le groupement ne sont donc pas perdus). */
  function unitManual(unit) {
    return unit.length === 1 ? (manual[unit[0].indice] || {})
      : Object.assign({}, ...[...unit].reverse().map((m) => manual[m.indice] || {}));
  }
  /** Rapatrie les réglages propres du groupe sur sa première piste avant de les modifier. */
  function adoptManual(unit) {
    const merged = { ...unitManual(unit) };
    for (const m of unit.slice(1)) delete manual[m.indice];
    manual[unit[0].indice] = merged;
    return merged;
  }
  const famOf = (t) => { const l = leadOf(t); return famOv[l.indice] || l._fam; };
  function autoOverrides(t) {
    const o = {};
    const fs = ui.fam[famOf(t)] || { on: true, dyn: 100, pla: 100 };
    if (!fs.on) o.enabled = false;
    else {
      if (fs.dyn !== 100) o.velocity_std = clampParam("velocity_std", Math.round(globals.velocity_std * fs.dyn) / 100);
      if (fs.pla !== 100) o.timing_std_ms = clampParam("timing_std_ms", Math.round(globals.timing_std_ms * fs.pla) / 100);
    }
    if (t._ks && !ksOff[t.indice]) o.exclude_below = t._ks.threshold;
    return o;
  }
  function trackConfig(t) { return { ...autoOverrides(t), ...unitManual(unitOf(t)) }; }
  function buildConfig() {
    const tracksCfg = {};
    for (const t of tracks) {
      const o = trackConfig(t);
      if (Object.keys(o).length) tracksCfg[t.indice] = o;
    }
    return { default: { ...globals }, tracks: tracksCfg };
  }
  function unitsOf() {
    const seen = new Set(), out = [];
    for (const t of tracks) {
      const u = unitOf(t);
      if (seen.has(u[0].indice)) continue;
      seen.add(u[0].indice);
      out.push(u);
    }
    return out;
  }
  const manualCount = () => unitsOf().filter((u) => Object.keys(unitManual(u)).length).length;

  // ---------- Rafraîchissement central ----------
  function refresh({ keepGroup = false } = {}) {
    globals = compose();
    renderChars();
    renderDose();
    renderFamilies();
    renderGroupInfo();
    if (!keepGroup && spec) renderGroup();
    renderFineSummary();
    renderCurveSide();
    revision++;
    if (result) dirty = true;
    renderOutput();
    save();
  }

  // =====================================================================
  // Carte « Fichier »
  // =====================================================================
  const fileBox = el("div", { class: "stack" });
  const drop = dropzone({
    title: translate("Déposer un fichier MIDI"),
    sub: translate(".mid ou .midi · un fichier de 50 Mio maximum"),
    accept: ".mid,.midi",
    multiple: false,
    onFiles: ([file]) => loadFile(file),
  });
  ctx.acceptFiles(drop.acceptFiles);
  const changeLink = el("button", { class: "link hidden", type: "button", onclick: () => drop.querySelector("input[type=file]").click() }, translate("Changer de fichier"));
  const importError = el("div", { class: "notice err", role: "alert", hidden: true });
  const fileCard = card({ title: translate("Fichier MIDI"), step: 1, actions: [changeLink], body: el("div", { class: "stack" }, drop, fileBox, importError) });

  async function loadFile(file) {
    if (uploading || processing) { toast(translate("Attendez la fin du calcul pour changer de fichier.")); return; }
    if (fileInfo && (result || manualCount() || curve.hasCurves()) &&
      !confirm(translate("Remplacer le MIDI en cours ? Les réglages par piste, les courbes et le résultat actuel seront retirés de la session."))) return;
    const fd = new FormData();
    fd.append("file", file, file.name);
    uploading = true;
    changeLink.disabled = true;
    importError.hidden = true;
    renderOutput();
    drop.classList.remove("hidden");
    drop.setBusy(translate("Envoi…"), 0);
    try {
      const r = await upload("/api/humanizer/upload", fd, (f) => {
        if (f >= 1) drop.setBusy(translate("Analyse du fichier…")); else drop.setBusy(translate`Envoi… ${Math.round(f * 100)} %`, f);
      });
      try { original = parseMidi(await file.arrayBuffer()); } catch (e) { original = null; toast(translate`Aperçu indisponible : ${e.message}`, "err"); }
      applyFile(r, null);
      toast(`${fmt.count(r.global.nb_pistes, translate("piste"))}, ${r.global.nb_notes} notes`);
    } catch (e) {
      importError.textContent = midiImportMessage(file.name, e.message, fileInfo);
      importError.hidden = false;
    } finally {
      uploading = false;
      changeLink.disabled = false;
      drop.setBusy(false);
      renderFile();
      renderOutput();
    }
  }

  function applyFile(r, savedFile) {
    aiAbort?.abort();
    fileInfo = r;
    tracks = r.pistes;
    result = null;
    dirty = false;
    player.stop(true);
    setPlayIcon(false);
    view.set("original");
    curve.set([]);                              // courbes remises à zéro au changement de fichier
    openTracks.clear();
    clear(aiOut);                               // suggestions IA rattachées à l'ancien fichier
    jazzy = tracks.some((t) => t.batterie || /sax|guitar|guitare|drums?|batterie|conga|bongo|cowbell/.test(norm(t.nom)));
    for (const t of tracks) { t._fam = detectFamily(t, jazzy); t._ks = keyswitchInfo(t); }
    const same = savedFile && savedFile.source_id === r.source_id;
    manual = same ? savedFile.manual || {} : {};
    ksOff = same ? savedFile.ksOff || {} : {};
    famOv = same ? savedFile.famOv || {} : {};
    listenCard.setStep(4);
    renderFile();
    refresh();
    syncCurveCount();
    renderResult();
    ctx.status(translate`${r.global.nb_pistes} pistes chargées`);
  }

  function renderFile() {
    listenCard.hidden = !fileInfo;
    if (!fileInfo) {
      drop.classList.remove("hidden");
      changeLink.classList.add("hidden");
      clear(fileBox);
      return;
    }
    drop.classList.add("hidden");
    changeLink.classList.remove("hidden");
    fileCard.setStep(true);
    const g = fileInfo.global;
    const meta = [translate`${g.nb_pistes} piste${g.nb_pistes > 1 ? "s" : ""}`, fmt.count(g.nb_notes, "note"), fmt.dur(g.duree_s),
      g.tempo_bpm ? `${fmt.num(g.tempo_bpm, g.tempo_bpm % 1 ? 1 : 0)} bpm${g.changements_tempo > 1 ? translate` (+${g.changements_tempo - 1} changement${g.changements_tempo > 2 ? "s" : ""})` : ""}` : null,
      g.mesure].filter(Boolean).join(" · ");
    const ksTracks = tracks.filter((t) => t._ks);
    const items = [];
    for (const t of ksTracks) {
      const cb = el("input", { type: "checkbox" });
      cb.checked = !ksOff[t.indice];
      cb.addEventListener("change", () => { if (cb.checked) delete ksOff[t.indice]; else ksOff[t.indice] = true; refresh({ keepGroup: true }); renderFile(); renderTracks(); });
      items.push(el("div", { class: "check-item ks-item" },
        el("span", { class: `dot ${cb.checked ? "warn" : "info"}` }, icon("i-alert")),
        el("div", {}, el("b", {}, translate`${t.nom} : notes très graves dès ${noteName(t.pitch_min)} (${t.pitch_min})`),
          el("p", {}, translate`Sous la tessiture habituelle de l'instrument : keyswitches probables. Cochée, les notes sous ${noteName(t._ks.threshold)} (${t._ks.threshold}) sont laissées intactes (ni déplacées ni modifiées).`)),
        el("label", { title: translate("Surcharge « Ignorer les notes sous » de cette piste") }, cb, translate("laissées intactes"))));
    }
    const empty = tracks.filter((t) => !t.notes);
    if (empty.length) items.push(el("div", { class: "check-item" }, el("span", { class: "dot info" }, icon("i-info")),
      el("div", {}, el("b", {}, translate`${empty.length} piste${empty.length > 1 ? "s" : ""} sans note`), el("p", {}, translate("Conservation à l’identique."))), el("span")));
    const perc = tracks.filter((t) => famOf(t) === "percussions");
    if (perc.length) items.push(el("div", { class: "check-item" }, el("span", { class: "dot info" }, icon("i-info")),
      el("div", {}, el("b", {}, translate`${perc.length} piste${perc.length > 1 ? "s" : ""} de percussions`),
        el("p", {}, `${perc.map((t) => t.nom).join(", ")}. ${ui.fam.percussions.on ? translate("Humanisées avec la famille Percussions.") : translate("Non touchées par défaut : activez la famille Percussions (carte 2) pour les humaniser.")}`)), el("span")));
    clear(fileBox,
      fileLine({ name: fileInfo.nom, meta, extra: ksTracks.length ? [badge(translate`${ksTracks.length} piste${ksTracks.length > 1 ? "s" : ""} avec keyswitches probables`, "warn")] : [] }),
      original ? null : notice("info", translate("L’aperçu du MIDI est indisponible. Vous pouvez tout de même traiter le fichier.")),
      items.length ? el("div", { class: "checks" }, items) : null);
  }

  // =====================================================================
  // Carte 2 « Caractère »
  // =====================================================================
  const charsBox = el("div", { class: "chars", role: "radiogroup", "aria-label": translate("Caractère de jeu") });
  const customNote = el("div", { class: "start-note hidden" });
  const PATTERN = [0.3, -0.7, 0.9, -0.2, -0.8, 0.5, -0.4, 0.7];

  function vizBars(g) {
    const acc = g.accent_strength || 0, std = g.velocity_std || 0;
    return PATTERN.map((r, i) => {
      const h = 48 + (i % 2 === 0 ? acc * 2.5 : -acc * 0.8) + r * std * 3.2;
      return el("i", { style: { height: `${Math.max(6, Math.min(100, h))}%` } });
    });
  }
  function renderChars() {
    if (!spec) return;
    clear(charsBox, CHARS.map((c) => {
      const on = ui.char === c.id;
      const g = composeChar(c.id);
      const b = el("button", { type: "button", class: `char${on ? " on" : ""}`, role: "radio", "aria-checked": String(on),
        title: translate`Variation de vélocité ${fmt.num(g.velocity_std, 1)} · imprécision ${fmt.num(g.timing_std_ms, 1)} ms · accent ${fmt.num(g.accent_strength, 1, true)}${g.swing ? ` · swing ${fmt.num(g.swing, 2)}` : ""}${g.drift_amount ? translate` · dérive ${fmt.num(g.drift_amount, 1)} ms` : ""}` },
        el("b", {}, c.title), el("span", {}, c.text), el("div", { class: "viz", "aria-hidden": "true" }, vizBars(g)));
      b.addEventListener("click", () => selectChar(c.id));
      return b;
    }));
    customNote.classList.toggle("hidden", ui.char !== "custom");
    if (ui.char === "custom") {
      clear(customNote, icon("i-spark", "sm"), el("span", {}, translate("Point de départ : "), el("b", {}, ui.custom?.label || translate("réglages personnalisés")),
        translate(". Choisissez un caractère ci-dessus pour revenir aux préréglages.")));
    }
  }
  function selectChar(id) {
    ui.char = id;
    if (id !== "custom") ui.custom = null;
    ui.ensemble = Math.round(charEnsemble(id) * 100);
    refresh();
  }

  function doseRow(label, { min = 0, max = 100, value, onInput, onChange }) {
    const input = el("input", { type: "range", min, max, step: 1, "aria-label": label });
    input.value = value;
    const out = el("span", { class: "val" });
    input.addEventListener("input", () => onInput(+input.value));
    input.addEventListener("change", () => onChange(+input.value));
    const row = el("div", { class: "dose" }, el("b", {}, label), input, out);
    row.input = input; row.out = out;
    return row;
  }
  const intensityRow = doseRow(translate("Intensité"), {
    value: ui.intensity,
    onInput: (v) => { ui.intensity = v; globals = compose(); renderChars(); renderDose(); },
    onChange: (v) => { ui.intensity = v; refresh(); },
  });
  const ensembleRow = doseRow("Ensemble", {
    value: 55,
    onInput: (v) => { ui.ensemble = v; globals = compose(); renderDose(); },
    onChange: (v) => { ui.ensemble = v; refresh(); },
  });
  const ensText = (v) => (v < 20 ? translate("chaque pupitre seul") : v < 45 ? translate("peu liés") : v < 75 ? translate("pupitres liés") : translate("tout l'orchestre ensemble"));
  function renderDose() {
    if (!spec) return;
    if (document.activeElement !== intensityRow.input) intensityRow.input.value = ui.intensity;
    const f = ui.intensity / 50;
    intensityRow.out.textContent = `${ui.intensity} % · ${ui.intensity === 50 ? "nominal" : `×${fmt.num(f, 2)}`}`;
    const ens = Math.round((globals.ensemble_coherence ?? 0) * 100);
    if (document.activeElement !== ensembleRow.input) ensembleRow.input.value = ens;
    ensembleRow.out.textContent = `${ens} % · ${ensText(ens)}`;
  }

  const charCard = card({ title: translate("Caractère"), sub: translate("Choisissez un profil, puis ajustez l’intensité et la coordination."), step: 2,
    body: el("div", {}, charsBox, customNote, intensityRow,
      el("p", { class: "hint" }, translate("À 50 %, le profil conserve ses valeurs. À 100 %, l’amplitude des variations double dans les limites du moteur.")),
      ensembleRow,
      el("p", { class: "hint" }, translate("À 100 %, les pupitres partagent la même courbe de nuances. À 0 %, chacun évolue indépendamment."))) });

  // =====================================================================
  // Carte 3 « Par famille » + réglages par piste
  // =====================================================================
  const famBox = el("div");
  const tracksPanel = el("div", { class: "tracks-panel hidden" });
  const tracksLink = el("button", { class: "link", type: "button" }, translate("Réglages par piste (0)"));
  tracksLink.addEventListener("click", () => {
    const hidden = tracksPanel.classList.toggle("hidden");
    tracksLink.setAttribute("aria-expanded", String(!hidden));
    if (!hidden) renderTracks();
  });

  function famRange(value, disabled, label, onChange) {
    const input = el("input", { type: "range", min: 0, max: 200, step: 5, disabled, "aria-label": label });
    input.value = value;
    const out = el("span", { class: "num" }, `${value} %`);
    input.addEventListener("input", () => { out.textContent = `${input.value} %`; });
    input.addEventListener("change", () => onChange(+input.value));
    return el("div", { class: "rng" }, input, out);
  }
  function renderFamilies() {
    if (!spec) return;
    if (!tracks.length) {
      clear(famBox, el("div", { class: "empty" }, translate("Chargez un fichier : ses pistes seront regroupées par famille d'après leur nom.")));
      tracksLink.textContent = translate("Réglages par piste (0)");
      return;
    }
    const rows = [];
    for (const f of FAMILIES) {
      const members = tracks.filter((t) => famOf(t) === f.id);
      if (!members.length) continue;
      const s = ui.fam[f.id];
      const cb = el("input", { type: "checkbox", "aria-label": translate`Humaniser la famille ${f.label}` });
      cb.checked = s.on;
      cb.addEventListener("change", () => { s.on = cb.checked; refresh({ keepGroup: true }); renderFile(); if (!tracksPanel.classList.contains("hidden")) renderTracks(); });
      const names = members.map((t) => t.nom);
      const label = members.length <= 3 ? names.join(", ") : translate`${members.length} pistes`;
      rows.push(el("div", { class: `fam${s.on ? "" : " off"}` },
        cb, el("b", {}, f.label),
        famRange(s.dyn, !s.on, translate`Dynamique ${f.label}`, (v) => { s.dyn = v; refresh({ keepGroup: true }); }),
        famRange(s.pla, !s.on, translate`Placement ${f.label}`, (v) => { s.pla = v; refresh({ keepGroup: true }); }),
        el("span", { class: "tracks", title: names.join("\n") }, s.on ? label : translate`${label} · non touchées`)));
    }
    clear(famBox,
      el("div", { class: "fam head" }, el("span"), el("span", {}, translate("Famille")), el("span", {}, translate("Dynamique")), el("span", {}, translate("Placement")), el("span", {}, translate("Pistes"))),
      rows);
    tracksLink.textContent = translate`Réglages par piste (${manualCount()})`;
  }

  function renderTracks() {
    if (tracksPanel.classList.contains("hidden")) return;
    if (!tracks.length) { clear(tracksPanel, el("div", { class: "empty" }, translate("Chargez un fichier pour voir ses pistes."))); return; }
    const rows = [];
    for (const unit of unitsOf()) {
      const t = unit[0];                                   // piste représentante
      const multi = unit.length > 1;
      const label = multi ? (fileInfo.groupes.find((g) => g.pistes[0] === t.indice)?.nom || t.nom) : t.nom;
      const ov = unitManual(unit);
      const auto = autoOverrides(t);
      const famOn = auto.enabled !== false;
      const enabled = ov.enabled ?? famOn;
      const cb = el("input", { type: "checkbox", title: multi ? translate("Humaniser ce groupe de pistes") : translate("Humaniser cette piste") });
      cb.checked = enabled;
      cb.addEventListener("change", () => {
        const o = adoptManual(unit);
        if (cb.checked === famOn) delete o.enabled; else o.enabled = cb.checked;
        refresh({ keepGroup: true });
        renderTracks();
      });
      const famSel = el("select", { class: "input fam-select", "aria-label": translate`Famille de ${label}` },
        FAMILIES.map((f) => el("option", { value: f.id }, f.label)));
      famSel.value = famOf(t);
      famSel.addEventListener("change", () => {
        if (famSel.value === t._fam) delete famOv[t.indice]; else famOv[t.indice] = famSel.value;
        for (const m of unit.slice(1)) delete famOv[m.indice];
        refresh({ keepGroup: true });
        renderFile();
        renderTracks();
      });
      const n = Object.keys(ov).filter((k) => k !== "enabled").length;
      const isOpen = openTracks.has(t.indice);
      const toggle = el("button", { class: `btn small${n ? " primary" : ""}`, type: "button", "aria-expanded": String(isOpen) }, n ? translate`Réglages propres (${n})` : translate("Réglages propres"));
      toggle.addEventListener("click", () => { isOpen ? openTracks.delete(t.indice) : openTracks.add(t.indice); renderTracks(); });
      const sum = (k) => unit.reduce((a, m) => a + (m[k] || 0), 0);
      const lo = (k) => Math.min(...unit.filter((m) => m[k] !== null && m[k] !== undefined).map((m) => m[k]));
      const hi = (k) => Math.max(...unit.filter((m) => m[k] !== null && m[k] !== undefined).map((m) => m[k]));
      const hasVel = unit.some((m) => m.vel_min !== null && m.vel_min !== undefined);
      const hasPitch = unit.some((m) => m.pitch_min !== null && m.pitch_min !== undefined);
      const ccs = [...new Set(unit.flatMap((m) => m.cc))].sort((x, y) => x - y);
      const ks = unit.some((m) => m._ks);
      const members = unit.map((m) => `#${m.indice} ${m.nom}`).join("\n");
      rows.push(el("tr", { class: enabled ? "" : "muted-row" },
        el("td", { class: "c" }, cb),
        el("td", { class: "num muted", title: members }, multi ? `${unit[0].indice}–${unit[unit.length - 1].indice}` : t.indice),
        el("td", {}, el("span", { class: "name", title: multi ? members : undefined }, label),
          multi ? [" ", badge(translate`${unit.length} pistes liées`, "accent")] : null, t.batterie ? [" ", badge(translate("batterie"))] : null),
        el("td", {}, famSel),
        el("td", { class: "r num" }, sum("notes")),
        el("td", { class: "r num" }, hasVel ? `${lo("vel_min")}–${hi("vel_max")}` : "—"),
        el("td", { class: "r num", title: ks ? translate("Notes très graves : keyswitches probables") : translate("Hauteurs MIDI (60 = do central, C3)") },
          hasPitch ? `${lo("pitch_min")}–${hi("pitch_max")}` : "—", ks ? [" ", badge(translate("keyswitch ?"), "warn")] : null),
        el("td", { class: "num muted" }, ccs.length ? ccs.join(", ") : "—"),
        el("td", { class: "r" }, toggle)));
      if (isOpen) rows.push(el("tr", { class: "sub" }, el("td", { colspan: 9 }, overrideEditor(unit, label))));
    }
    clear(tracksPanel, el("div", { class: "table-wrap", style: { maxHeight: "520px" } }, el("table", { class: "table" },
      el("thead", {}, el("tr", {},
        el("th", { class: "c", title: translate("Décochée : piste recopiée sans changement") }, translate("Active")), el("th", {}, "#"), el("th", {}, translate("Piste")),
        el("th", { title: translate("Famille détectée d'après le nom ; modifiable") }, translate("Famille")),
        el("th", { class: "r" }, "Notes"), el("th", { class: "r" }, translate("Vélocités")), el("th", { class: "r", title: translate("Hauteurs MIDI (60 = do central)") }, translate("Hauteurs")),
        el("th", {}, translate("CC présents")), el("th", {}))),
      el("tbody", {}, rows))));
  }

  function overrideEditor(unit, label) {
    const t = unit[0];
    const multi = unit.length > 1;
    const ov = adoptManual(unit);
    const auto = autoOverrides(t);
    const candidates = spec.params.filter((p) => p.scope === "piste" && p.key !== "enabled" && !(p.key in ov));
    const add = selectField({
      label: multi ? translate("Ajouter un réglage propre à ce groupe") : translate("Ajouter un réglage propre à cette piste"),
      options: [["", translate("Choisir un paramètre…")], ...candidates.map((p) => [p.key, `${spec.groups.find((g) => g.id === p.group)?.label} — ${p.label}`])],
      value: "",
      onChange: (key) => {
        if (!key) return;
        const p = paramOf(key);
        ov[key] = auto[key] ?? globals[key] ?? p.default;
        refresh({ keepGroup: true });
        renderTracks();
      },
    });
    const autoKeys = Object.keys(auto).filter((k) => k !== "enabled" && !(k in ov));
    const items = Object.keys(ov).filter((k) => k !== "enabled").map((key) => {
      const p = paramOf(key);
      if (!p) return null;
      const c = paramControl(p, ov[key], (v) => { ov[key] = v; refresh({ keepGroup: true }); });
      const remove = el("button", { class: "btn ghost small", type: "button", title: translate("Revenir au réglage global ou de la famille") }, translate("Retirer"));
      remove.addEventListener("click", () => { delete ov[key]; refresh({ keepGroup: true }); renderTracks(); });
      const ref = key in auto ? translate`Réglage automatique (famille, keyswitches) : ${describeValue(p, auto[key])}` : translate`Réglage global : ${describeValue(p, globals[key] ?? p.default)}`;
      return el("div", { class: "stack ov-box" }, c, el("div", { class: "row" }, el("span", { class: "field-help" }, ref), el("span", { class: "spacer" }), remove));
    });
    return el("div", { class: "stack" },
      el("div", { class: "field-help" }, multi
        ? translate`Les valeurs ci-dessous remplacent le réglage global et celui de la famille pour le groupe « ${label} » : elles s'appliquent aux ${unit.length} pistes liées (${unit.map((m) => m.nom).join(", ")}).`
        : translate`Les valeurs ci-dessous remplacent le réglage global et celui de la famille pour « ${t.nom} » uniquement.`),
      autoKeys.length ? el("div", { class: "field-help" }, translate`Déjà appliqué automatiquement : ${autoKeys.map((k) => `${paramOf(k)?.label} = ${describeValue(paramOf(k), auto[k])}`).join(" · ")}.`) : null,
      items.length ? el("div", { class: "fields" }, items) : null,
      el("div", { style: { maxWidth: "420px" } }, add));
  }

  // Pistes d'un même instrument (une piste par articulation) : humanisées comme une seule
  const groupInfo = el("div", { class: "hint" });
  const groupCb = checkField({
    label: translate("Grouper les pistes d'un même instrument"),
    help: translate("Saxophone alto Legato et Saxophone alto Staccato sont traitées comme une seule piste : même dynamique, même placement, mêmes CC. ")
      + translate("Seul le suffixe d'articulation est ignoré : saxophone alto ≠ saxophone ténor, violons 1 ≠ violons 2. ")
      + translate("Dans « Réglages par piste », ces pistes ne forment alors qu'une ligne, aux réglages communs."),
    checked: false,
    onChange: (v) => { setFine("group_same_instrument", v); refresh({ keepGroup: true }); renderFile(); renderTracks(); },
  });
  function renderGroupInfo() {
    if (!spec) return;
    const on = !!globals.group_same_instrument;
    groupCb.set(on);
    const groups = fileInfo?.groupes || [];
    const nameOf = (i) => tracks.find((t) => t.indice === i)?.nom || `#${i}`;
    clear(groupInfo, !fileInfo ? null
      : !groups.length ? el("span", {}, translate("Aucun instrument réparti sur plusieurs pistes dans ce fichier."))
      : [el("b", {}, translate`${groups.length} instrument${groups.length > 1 ? "s" : ""} sur plusieurs pistes${on ? translate(" : humanisés ensemble") : translate(" (case décochée : humanisés séparément)")}`),
        el("ul", { class: "field-help" }, groups.map((g) => el("li", { title: g.pistes.map(nameOf).join("\n") },
          translate`${g.nom} — ${g.pistes.length} pistes`)))]);
  }
  const groupBox = el("div", { class: "stack", style: { marginBottom: "14px" } }, groupCb, groupInfo);

  const famCard = card({ title: translate("Familles et pistes"), sub: translate("Les noms des pistes déterminent leur famille par défaut."), step: 3,
    body: el("div", {}, groupBox, famBox,
      el("p", { class: "hint" }, translate("Dynamique : variation de vélocité ; Placement : imprécision des attaques. 100 % = valeurs du caractère, 50 % = deux fois moins, 200 % = deux fois plus. Décochée, une famille est recopiée sans changement.")),
      el("p", { class: "hint" }, translate("Une piste peut sortir de sa famille avec ses propres réglages : "), tracksLink),
      tracksPanel) });

  // =====================================================================
  // Aside « Courbe de nuances »
  // =====================================================================
  const curveCanvas = el("canvas", { class: "chart", style: { width: "100%", cursor: "crosshair", borderRadius: "8px" } });
  const phraseLabel = el("span", { class: "num" }, "1/1");
  const curveMetaBox = el("div", { class: "hint" });
  const curve = new CurveEditor(curveCanvas, { height: 150, onChange: () => renderCurveNav() });
  const prevBtn = el("button", { class: "btn small", type: "button", "aria-label": translate("Phrase précédente") }, "‹");
  const nextBtn = el("button", { class: "btn small", type: "button", "aria-label": translate("Phrase suivante") }, "›");
  prevBtn.addEventListener("click", () => { curve.go(-1); renderCurveNav(); });
  nextBtn.addEventListener("click", () => { curve.go(1); renderCurveNav(); });
  const genBtn = el("button", { class: "btn small", type: "button" }, translate("Générer depuis le fichier"));
  const methodSeg = segmented([["heuristic", translate("Heuristique")], ["llm", translate("IA")]], "heuristic", (v) => {
    ui.fine.curve_generation_method = v;
    refresh();
    return true;
  });
  const curveHint = el("p", { class: "hint" }, translate("La méthode IA transmet les descriptions de phrases au service configuré. Les appels OpenRouter peuvent être facturés."));
  const methodRow = el("div", { class: "row" }, el("span", { class: "muted", style: { fontSize: "12.5px" } }, translate("Méthode")), methodSeg);
  function reportCurves(meta, track) {
    const generated = meta.filter((m) => m.method === "llm").length;
    const failure = meta.find((m) => m.llm_error);
    const summary = translate`${fmt.count(meta.length, "phrase")} · IA ${generated} · calcul local ${meta.length - generated}`;
    toast([track, summary, translateError(failure?.llm_error)].filter(Boolean).join(" · "), failure ? "warn" : "ok");
  }

  genBtn.addEventListener("click", () => busy(genBtn, async () => {
    if (!fileInfo) throw new Error(translate("Chargez d'abord un fichier."));
    const method = llmFeature("humanizer_curves") ? globals.curve_generation_method : "heuristic";
    const source = fileInfo;
    const r = await api("/api/humanizer/curves", { json: {
      source_id: source.source_id,
      method, phrase_seconds: globals.ensemble_phrase_seconds, max_phrases: globals.curve_max_llm_phrases,
    } });
    if (fileInfo !== source) return;
    if (r.piste_reference === null || r.piste_reference === undefined) throw new Error(translate("Aucune piste mélodique exploitable pour générer une courbe."));
    curve.set(r.curves, r.meta);
    curveRef = r.nom_piste_reference;
    renderCurveNav();
    reportCurves(r.meta, r.nom_piste_reference);
    if (!(globals.curve_target_strength > 0)) {
      ui.fine.curve_target_strength = 0.5;
      refresh();
      toast(translate("« Attraction vers la courbe » réglée à 0,5 pour que la courbe agisse."));
    }
  }, translate("Génération…")));
  const resetPhrase = el("button", { class: "btn small ghost", type: "button" }, translate("Effacer la phrase"));
  resetPhrase.addEventListener("click", () => curve.resetCurrent());
  const resetAll = el("button", { class: "btn small ghost", type: "button" }, translate("Ne pas utiliser"));
  resetAll.title = translate("Efface toutes les phrases : les nuances écrites sont conservées");
  resetAll.addEventListener("click", () => { curve.resetAll(); curveRef = null; renderCurveNav(); });
  let curveRef = null;
  let strengthCtl = null;
  const strengthBox = el("div");

  function syncCurveCount() {
    const dur = fileInfo?.global?.duree_s || 0;
    curve.setCount(Math.max(1, Math.ceil(dur / (globals.ensemble_phrase_seconds || 6))));
    renderCurveNav();
  }
  function renderCurveNav() {
    phraseLabel.textContent = `Phrase ${curve.index + 1}/${curve.phrases.length}`;
    const P = globals.ensemble_phrase_seconds || 6;
    phraseLabel.title = `${fmt.num(curve.index * P, 1)} s → ${fmt.num((curve.index + 1) * P, 1)} s`;
    prevBtn.disabled = curve.index <= 0;
    nextBtn.disabled = curve.index >= curve.phrases.length - 1;
    const meta = (curve.meta || []).find((m) => m.phrase === curve.index);
    const labels = { cc: translate("issue des CC existants"), heuristic: translate("heuristique (contour mélodique et densité)"), llm: translate("proposée par le modèle"), heuristic_fallback: translate("heuristique (modèle indisponible)"), vide: translate("aucune note dans cette phrase") };
    clear(curveMetaBox, meta ? [
      translate`Origine : ${labels[meta.method] || meta.method}${curveRef ? translate`, d'après « ${curveRef} »` : ""}.`,
      meta.justifications?.length ? el("ul", {}, meta.justifications.map((j) => el("li", {}, `${fmt.num(j.x * 100, 0)} % → ${j.y} : ${j.texte}`))) : null,
      meta.llm_error ? ` (${translateError(meta.llm_error)})` : null,
    ] : translate("Dessinez pour forcer un crescendo ; une phrase non dessinée garde ses nuances. Clic : ajouter un point · glisser : déplacer ou tracer · Maj+clic : supprimer un point."));
  }
  function renderCurveSide() {
    if (!spec) return;
    methodRow.classList.toggle("hidden", !llmFeature("humanizer_curves"));
    methodSeg.set(globals.curve_generation_method);
    curveHint.hidden = globals.curve_generation_method !== "llm" || !llmFeature("humanizer_curves");
    const p = paramOf("curve_target_strength");
    if (!strengthCtl) {
      strengthCtl = paramControl(p, globals.curve_target_strength, (v) => { setFine("curve_target_strength", v); refresh(); });
      strengthBox.append(strengthCtl);
    } else strengthCtl.set(globals.curve_target_strength);
    genBtn.disabled = !fileInfo;
  }

  const curveAside = el("aside", {}, card({ title: translate("Courbe de nuances"), icon: "i-humanizer",
    sub: translate("vélocité cible au fil de chaque phrase"),
    body: el("div", {}, curveCanvas,
      el("div", { class: "phrase-nav" }, prevBtn, phraseLabel, nextBtn, el("span", { class: "sp" }), resetPhrase),
      curveMetaBox,
      el("div", { class: "stack", style: { marginTop: "12px" } }, methodRow, curveHint, el("div", { class: "row" }, genBtn, resetAll), strengthBox,
        el("p", { class: "hint" }, translate("Durée d'une phrase : réglage « Durée d'une phrase » (Réglages fins, onglet Ensemble).")))) }));

  // =====================================================================
  // Carte 4 « Écouter et comparer »
  // =====================================================================
  const rollCanvas = el("canvas", { class: "roll" });
  const roll = new PianoRoll(rollCanvas, 300);
  const playBtn = el("button", { class: "play", type: "button", "aria-label": translate("Écouter"), disabled: true }, icon("i-play"));
  const timeLabel = el("span", { class: "num muted" }, "0:00");
  function setPlayIcon(on) {
    clear(playBtn, icon(on ? "i-stop" : "i-play"));
    playBtn.setAttribute("aria-label", on ? translate("Arrêter") : translate("Écouter"));
  }
  const player = new Player({
    onTick: (t, d) => { roll.draw({ playhead: t }); timeLabel.textContent = `${mmss(t)} / ${mmss(d)}`; },
    onEnd: () => { setPlayIcon(false); roll.draw({ playhead: 0 }); updateTime(); },
  });
  const overlayCb = el("input", { type: "checkbox" });
  overlayCb.addEventListener("change", redrawRoll);
  const overlay = el("label", { title: translate("Contour gris : notes d'origine, pour voir les décalages") }, overlayCb, translate("Superposer l'original"));
  const view = segmented([["original", "Original"], ["humanized", translate("Humanisé")]], "original", (v) => {
    if (v === "humanized" && !result) { toast(translate("Humanisez d'abord le fichier.")); return false; }
    if (v === "original" && !original) { toast(translate("Aperçu de l’original indisponible.")); return false; }
    redrawRoll();
    playBtn.disabled = !shown();
    updateTime();
    if (player.playing) { player.stop(true); startPlay(); }
    return true;
  });
  function shown() { return view.get() === "humanized" && result ? result.parsed : original; }
  function updateTime() { const s = shown(); timeLabel.textContent = s ? `0:00 / ${mmss(s.duration)}` : "0:00"; }
  function redrawRoll() {
    roll.draw({ main: shown(), ghost: overlayCb.checked && view.get() === "humanized" && result ? original : null,
      emptyText: fileInfo && !original && !result ? translate("Aperçu de l’original indisponible") : translate("Chargez un fichier MIDI pour afficher les notes") });
  }
  function startPlay() { player.play(shown()); if (player.playing) setPlayIcon(true); }
  playBtn.addEventListener("click", () => { if (player.playing) player.stop(); else startPlay(); });

  const seedInput = numberField({ label: translate("Graine"), step: 1, placeholder: translate("aléatoire"),
    help: translate("Vide : une nouvelle variante à chaque passage. Pour reproduire un résultat, cliquez « Réutiliser cette graine ».") });
  seedInput.input.addEventListener("change", () => renderResult());
  const resultBox = el("div");

  function renderResult() {
    playBtn.disabled = !shown();
    redrawRoll();
    updateTime();
    if (!result) {
      clear(resultBox, el("div", { class: "seed-row" }, seedInput));
      return;
    }
    const s = result.stats;
    const fixed = seedInput.get() !== null;
    clear(resultBox,
      stats([
        [translate("Dynamique"), s.delta_velocite_moyen === undefined ? "—" : `±${fmt.num(s.delta_velocite_moyen, 1)}`, translate("vélocité")],
        [translate("Placement"), s.delta_temps_moyen_ms === undefined ? "—" : fmt.num(s.delta_temps_moyen_ms, 1), s.delta_temps_max_ms === undefined ? "ms" : translate`ms en moyenne · max ${fmt.num(s.delta_temps_max_ms, 1)}`],
        [translate("Notes modifiées"), `${fmt.num(s.notes_modifiees, 0)}/${fmt.num(s.notes_traitees, 0)}`, translate`${s.pistes_traitees} piste${s.pistes_traitees > 1 ? "s" : ""}`],
        [translate("Variante"), translate`n° ${result.graine}`],
      ]),
      el("div", { class: "seed-row" },
        seedInput,
        el("button", { class: "btn small", type: "button", onclick: () => { seedInput.set(result.graine); renderResult(); toast(translate`Graine ${result.graine} fixée : le prochain passage redonnera ce résultat.`); } }, translate("Réutiliser cette graine")),
        fixed ? el("button", { class: "btn small ghost", type: "button", onclick: () => { seedInput.set(null); renderResult(); toast(translate("Graine libérée : chaque passage donnera une nouvelle variante.")); } }, translate("Revenir à une graine aléatoire")) : null,
        el("button", { class: "btn small ghost", type: "button", onclick: otherVariant }, translate("Autre variante"))),
      el("div", { class: "row", style: { marginTop: "12px" } },
        result.writer === "surgical"
          ? el("span", { title: translate("Le fichier d'origine a été retouché : noms, canaux, méta-événements conservés.") }, badge(translate("Événements MIDI préservés"), "ok"))
          : el("span", { title: result.writer_detail || "" }, badge(translate("Réécriture complète"), "warn")),
        result.cc_nettoyes ? el("span", { class: "muted", style: { fontSize: "12px" } }, translate`${fmt.count(result.cc_nettoyes, "point")} de CC redondants allégés`) : null,
        dirty ? badge(translate("Réglages modifiés depuis ce résultat"), "accent") : null),
      result.writer !== "surgical" && result.writer_detail ? notice("warn", translate`Réécriture complète : ${result.writer_detail}`) : null,
      result.corrections?.length ? el("details", { class: "more", style: { marginTop: "10px" } }, el("summary", {}, translate`${fmt.count(result.corrections.length, translate("correction appliquée"), translate("corrections appliquées"))} aux réglages`),
        el("ul", { class: "field-help" }, result.corrections.map((c) => el("li", {}, c)))) : null);
  }

  const listenCard = card({ title: translate("Écouter et comparer"), step: 4, actions: [view],
    body: el("div", {}, rollCanvas,
      el("div", { class: "player" }, playBtn, timeLabel, el("span", { class: "sp" }), overlay),
      el("p", { class: "hint" }, translate("Pré-écoute par synthèse simple, pour juger timing et dynamique (pas le son final).")),
      el("div", { style: { marginTop: "14px" } }, resultBox)) });

  // =====================================================================
  // Humanisation et barre de sortie
  // =====================================================================
  const runBtn = el("button", { class: "btn primary", type: "button", disabled: true, title: translate("⌘/Ctrl + Entrée") }, translate("Humaniser"));
  const variantBtn = el("button", { class: "btn", type: "button", title: translate("Nouvelle graine aléatoire") }, translate("Autre variante"));
  variantBtn.addEventListener("click", otherVariant);
  const downloadBtn = el("button", { class: "btn", type: "button", onclick: () => result && downloadBlob(result.blob, result.nom_sortie) }, icon("i-down", "sm"), translate("Télécharger le MIDI"));
  const nextBtnOut = el("button", { class: "next", type: "button", onclick: () => ctx.go("calibration") }, translate("Puis dans Logic → Niveaux"));

  function otherVariant() {
    if (!fileInfo) return;
    seedInput.set(null);
    runBtn.click();
  }

  async function humanize() {
    if (!fileInfo) throw new Error(translate("Chargez d'abord un fichier MIDI."));
    const source = fileInfo, requested = revision;
    const body = { source_id: source.source_id, config: buildConfig(), seed: seedInput.get(), curve_data: curve.hasCurves() ? curve.value() : null };
    const r = await api("/api/humanizer/humanize", { json: body });
    const { midi_b64, ...meta } = r;
    const blob = b64ToBlob(midi_b64, "audio/midi");
    let parsed = null;
    try { parsed = parseMidi(await blob.arrayBuffer()); }
    catch { toast(translate("Aperçu du résultat indisponible. Le MIDI reste téléchargeable."), "warn"); }
    if (source !== fileInfo) return;
    dirty = requested !== revision;
    if (!dirty && r.generated_curves) { curve.set(r.generated_curves, r.curve_meta || []); renderCurveNav(); reportCurves(r.curve_meta || []); }
    result = { ...meta, blob, parsed };
    view.set("humanized");
    if (player.playing) { player.stop(true); startPlay(); }
    renderResult();
    listenCard.setStep(true);
    ctx.status(translate`Humanisé · variante n° ${r.graine}`);
  }
  runBtn.addEventListener("click", async () => {
    if (processing || uploading) return;
    processing = true;
    variantBtn.disabled = true;
    try { await busy(runBtn, humanize, translate("Humanisation…")); }
    finally { processing = false; variantBtn.disabled = false; renderOutput(); }
  });

  function renderOutput() {
    if (processing) return;
    runBtn.disabled = uploading || !fileInfo;
    if (uploading) { ctx.output({ title: translate("Lecture du MIDI…") }); return; }
    if (!fileInfo) {
      runBtn.textContent = translate("Humaniser");
      ctx.output(null);
      return;
    }
    if (!result) {
      runBtn.textContent = translate("Humaniser");
      runBtn.className = "btn primary";
      const n = tracks.filter((t) => trackConfig(t).enabled !== false && t.notes).length;
      ctx.output({ title: translate`${fileInfo.nom} · prêt`, sub: translate`${n} piste${n > 1 ? "s" : ""} à humaniser sur ${tracks.length} · ⌘/Ctrl + Entrée`, actions: [runBtn] });
      return;
    }
    runBtn.textContent = dirty ? translate("Humaniser à nouveau") : translate("Humaniser");
    runBtn.className = dirty ? "btn primary" : "btn";
    downloadBtn.className = dirty ? "btn" : "btn primary";
    ctx.output({
      title: translate`${fmt.count(result.stats.notes_traitees, translate("note traitée"), translate("notes traitées"))} sur ${fmt.num(fileInfo.global.nb_notes, 0)} · variante ${result.graine}`,
      sub: dirty ? translate("Relancez le traitement pour inclure les nouveaux réglages.") : result.nom_sortie,
      actions: dirty ? [variantBtn, runBtn, downloadBtn, nextBtnOut] : [variantBtn, downloadBtn, nextBtnOut],
    });
  }

  // =====================================================================
  // Réglages fins : onglets générés depuis /spec, assistant IA, export/import
  // =====================================================================
  const globalsBody = el("div", { style: { paddingTop: "16px" } });
  const groupTabs = el("div", { class: "tabs" });
  const fineNote = el("div");
  let activeGroup = null;
  const advSummaryText = el("span", {}, translate("Réglages fins"));

  function setFine(key, v) {
    if (key === "ensemble_coherence") { ui.ensemble = Math.round(v * 100); delete ui.fine[key]; return; }
    const ref = { ...composeChar() };
    if (!llmFeature("humanizer_curves")) ref.curve_generation_method = "heuristic";
    if (sameValue(ref[key], v)) delete ui.fine[key]; else ui.fine[key] = v;
  }

  function buildGlobals() {
    clear(groupTabs, spec.groups.map((g) => {
      const b = el("button", { type: "button" }, g.label);
      b.addEventListener("click", () => { activeGroup = g.id; renderGroup(); });
      b.dataset.g = g.id;
      return b;
    }));
    activeGroup = activeGroup || spec.groups[1]?.id || spec.groups[0].id;
  }

  function renderGroup() {
    if (!spec) return;
    [...groupTabs.children].forEach((b) => b.classList.toggle("on", b.dataset.g === activeGroup));
    const params = spec.params.filter((p) => p.group === activeGroup && !(p.key === "enabled" || p.key === "seed"));
    clear(globalsBody, el("div", { class: "fields" }, params.map((p) => {
      const c = paramControl(p, globals[p.key], (v) => {
        setFine(p.key, v);
        refresh({ keepGroup: true });
        updateVisibility();
        if (p.key === "ensemble_phrase_seconds") syncCurveCount();
        const lbl = c.querySelector(".field-label, label");
        lbl?.querySelector(".badge.mod")?.remove();
        if (p.key in ui.fine) lbl?.append(badge(translate("modifié"), "accent mod"));
      });
      c.dataset.key = p.key;
      const lbl = c.querySelector(".field-label, label");
      if (p.scope === "global") lbl?.append(" ", el("span", { class: "badge", title: translate("S'applique à tout le fichier : non surchargeable par piste") }, translate("fichier")));
      if (p.key in ui.fine) lbl?.append(badge(translate("modifié"), "accent mod"));
      globalControls[p.key] = c;
      return c;
    })));
    if (activeGroup === "general") {
      globalsBody.prepend(notice("info", translate("Les limites de hauteur s’appliquent à toutes les pistes. Pour protéger les touches de commande d’un seul instrument, utilisez ses réglages de piste.")));
    }
    updateVisibility();
  }
  function updateVisibility() {
    for (const [key, test] of Object.entries(VISIBLE_IF)) globalControls[key]?.classList.toggle("hidden", !test(globals));
  }
  function renderFineSummary() {
    if (!spec) return;
    const n = spec.params.filter((p) => p.key !== "enabled" && p.key !== "seed").length;
    const keys = Object.keys(ui.fine);
    advSummaryText.textContent = translate`Réglages fins (${n} paramètres)${keys.length ? translate` · ${keys.length} modifié${keys.length > 1 ? "s" : ""} à la main` : ""}`;
    clear(fineNote, keys.length ? notice("info", el("div", { class: "row" },
      el("span", {}, translate`Modifiés à la main (priment sur le caractère et l'intensité) : ${keys.map((k) => paramOf(k)?.label || k).join(", ")}.`),
      el("span", { class: "sp" }),
      el("button", { class: "btn small", type: "button", onclick: () => { ui.fine = {}; refresh(); syncCurveCount(); toast(translate("Réglages fins revenus aux valeurs du caractère.")); } }, translate("Revenir aux valeurs du caractère")))) : null);
  }

  // ---------- Assistant IA ----------
  const aiPrompt = textField({ label: translate("Direction artistique (facultatif)"), multiline: true, placeholder: translate("ex. ballade jazz intime, cuivres retenus, rythmique très en place"),
    help: translate("L’assistant reçoit votre consigne et le profil des pistes, dont leur densité, leur tessiture et leurs contrôleurs. Les appels OpenRouter peuvent être facturés.") });
  const aiBtn = el("button", { class: "btn", type: "button" }, icon("i-spark", "sm"), translate("Proposer des réglages"));
  const aiCancel = el("button", { class: "btn ghost hidden", type: "button" }, translate("Annuler"));
  const aiOut = el("div", { class: "stack" });
  const aiBox = el("div", { class: "stack" });
  aiCancel.addEventListener("click", () => aiAbort?.abort());
  aiBtn.addEventListener("click", () => busy(aiBtn, async () => {
    if (!fileInfo) throw new Error(translate("Chargez d'abord un fichier."));
    const source = fileInfo;
    aiAbort = new AbortController();
    aiCancel.classList.remove("hidden");
    clear(aiOut, notice("info", translate("Analyse en cours par le modèle IA : cela peut prendre une à plusieurs minutes.")));
    try {
      const r = await api("/api/humanizer/ai/profile", { json: { source_id: source.source_id, prompt: aiPrompt.get() }, signal: aiAbort.signal });
      if (source === fileInfo) renderSuggestions(r);
    } catch (e) {
      if (source !== fileInfo) return;
      if (e.name === "AbortError") { clear(aiOut, notice("info", translate("Demande annulée."))); return; }
      clear(aiOut, notice("err", e.message), e.payload?.analyse ? el("p", {}, e.payload.analyse) : null);
    } finally {
      aiCancel.classList.add("hidden");
    }
  }, translate("Analyse…")));

  function renderSuggestions(r) {
    clear(aiOut,
      el("p", {}, r.analyse),
      r.corrections?.length ? el("details", { class: "more" }, el("summary", {}, `${fmt.count(r.corrections.length, translate("ajustement technique"), translate("ajustements techniques"))}`),
        el("ul", { class: "field-help" }, r.corrections.map((c) => el("li", {}, c)))) : null,
      el("div", { class: "grid-3" }, r.suggestions.map((s) => {
        const n = Object.keys(s.parametres.default || {}).length + Object.keys(s.parametres.tracks || {}).length;
        const apply = el("button", { class: "btn small primary", type: "button" }, translate("Appliquer"));
        apply.addEventListener("click", () => applySuggestion(s, n));
        return el("div", { class: "card", style: { margin: 0 } }, el("div", { class: "card-body stack" },
          el("div", { class: "card-title" }, s.nom), el("div", { class: "field-help" }, s.description),
          el("div", { class: "row" }, el("span", { class: "muted", style: { fontSize: "12px" } }, translate`${Object.keys(s.parametres.tracks || {}).length} piste(s) ajustée(s)`), el("span", { class: "spacer" }), apply)));
      })));
  }
  /** Une suggestion REMPLACE l'état courant (pas de fusion avec les réglages précédents). */
  function applySuggestion(s, n) {
    ui.char = "custom";
    ui.custom = { label: translate`suggestion IA « ${s.nom} »`, values: { ...(s.parametres.default || {}) } };
    ui.intensity = 50;
    ui.fine = {};
    for (const f of FAMILIES) ui.fam[f.id] = { on: true, dyn: 100, pla: 100 };   // la suggestion décide piste par piste
    manual = {};
    for (const [i, block] of Object.entries(s.parametres.tracks || {})) if (/^\d+$/.test(i)) manual[i] = { ...block };
    famOv = {};
    ui.ensemble = Math.round(charEnsemble("custom") * 100);
    refresh();
    renderFile();
    renderTracks();
    syncCurveCount();
    toast(translate`« ${s.nom} » appliqué (${fmt.count(n, translate("réglage"))}). Familles remises à 100 %, toutes actives.`);
  }

  function renderAi() {
    if (llmFeature("humanizer_suggestions")) {
      clear(aiBox, el("div", { class: "card-title" }, icon("i-spark"), translate("Assistant IA")),
        el("p", { class: "field-help" }, translate("Facultatif · service IA choisi dans Réglages. Une suggestion appliquée remplace le caractère, les familles et les réglages par piste.")),
        aiPrompt, el("div", { class: "row" }, aiBtn, aiCancel), aiOut);
    } else {
      clear(aiBox, el("p", { class: "field-help" }, translate("Les suggestions de l’assistant sont désactivées. "),
        el("button", { class: "link", type: "button", onclick: () => ctx.go("settings?section=llm") }, translate("Ouvrir les réglages"))));
    }
  }

  // ---------- Export / import des réglages ----------
  const exportCfg = el("button", { class: "btn small ghost", type: "button" }, translate("Enregistrer les réglages"));
  const importCfg = el("button", { class: "btn small ghost", type: "button" }, translate("Charger des réglages"));
  const importInput = el("input", { type: "file", accept: ".json", hidden: true });
  exportCfg.addEventListener("click", () => {
    const data = { outil: "Orchestra Suite — Humanizer", version: 2, config: buildConfig(), seed: seedInput.get(), curve_data: curve.value(),
      pistes: tracks.map((t) => ({ indice: t.indice, nom: t.nom })),
      interface: { char: ui.char, custom: ui.custom, intensity: ui.intensity, ensemble: ui.ensemble, fine: ui.fine, fam: ui.fam, manual, ksOff, famOv } };
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    downloadBlob(blob, `${(fileInfo?.nom || "humanizer").replace(/\.midi?$/i, "")}_reglages.json`);
  });
  importCfg.addEventListener("click", () => importInput.click());
  importInput.addEventListener("change", async () => {
    const f = importInput.files[0];
    importInput.value = "";
    if (!f) return;
    try {
      const data = JSON.parse(await f.text());
      const cfg = data.config || data;
      const known = new Set(spec.params.map((p) => p.key));
      const pick = (o) => Object.fromEntries(Object.entries(o || {}).filter(([k]) => known.has(k)));
      // Réglages par piste : rattachés par NOM si le fichier d'origine est connu (les indices changent d'un fichier à l'autre)
      const savedNames = Object.fromEntries((data.pistes || []).map((t) => [String(t.indice), t.nom]));
      let missing = 0;
      const remap = (obj, fn) => {
        const out = {};
        for (const [i, v] of Object.entries(obj || {})) {
          const name = savedNames[i];
          const target = name ? tracks.find((t) => t.nom === name) : tracks.find((t) => String(t.indice) === i);
          if (!target) { missing += 1; continue; }
          out[target.indice] = fn(v);
        }
        return out;
      };
      const it = data.interface;
      if (it) {
        ui.char = CHARS.some((c) => c.id === it.char) || (it.char === "custom" && it.custom) ? it.char : "naturel";
        ui.custom = it.char === "custom" ? { label: it.custom.label || translate("réglages importés"), values: pick(it.custom.values) } : null;
        ui.intensity = Number.isFinite(it.intensity) ? Math.max(0, Math.min(100, it.intensity)) : 50;
        ui.ensemble = Number.isFinite(it.ensemble) ? it.ensemble : null;
        ui.fine = pick(it.fine);
        for (const fam of FAMILIES) if (it.fam?.[fam.id]) ui.fam[fam.id] = { ...ui.fam[fam.id], ...it.fam[fam.id] };
        manual = remap(it.manual, (b) => pick(b));
        ksOff = remap(it.ksOff, () => true);
        famOv = remap(it.famOv, (v) => (FAMILIES.some((x) => x.id === v) ? v : "autres"));
        if (ui.ensemble === null) ui.ensemble = Math.round(charEnsemble(ui.char) * 100);
      } else {
        // Ancien format : configuration brute → point de départ « réglages importés »
        const ignored = Object.keys(cfg.default || {}).filter((k) => !known.has(k));
        if (ignored.length) toast(translate`Paramètres inconnus ignorés : ${ignored.join(", ")}`);
        ui.char = "custom";
        ui.custom = { label: translate`réglages importés (${f.name})`, values: pick(cfg.default) };
        ui.intensity = 50;
        ui.fine = {};
        ui.ensemble = Math.round(charEnsemble("custom") * 100);
        for (const fam of FAMILIES) ui.fam[fam.id] = { on: true, dyn: 100, pla: 100 };
        manual = remap(cfg.tracks, (b) => pick(b));
        famOv = {};
      }
      if (missing) toast(translate`${fmt.count(missing, translate("réglage"))} de piste sans piste correspondante dans ce fichier.`);
      if (data.seed !== undefined) seedInput.set(data.seed);
      if (Array.isArray(data.curve_data)) { curve.set(data.curve_data); curveRef = null; }
      refresh();
      renderFile();
      renderTracks();
      syncCurveCount();
      renderResult();
      toast(translate("Réglages chargés"));
    } catch (e) { toast(translate`Fichier de réglages illisible : ${e.message}`, "err"); }
  });
  const resetBtn = el("button", { class: "btn small ghost", type: "button" }, translate("Tout réinitialiser"));
  resetBtn.addEventListener("click", () => {
    if (!confirm(translate("Revenir au caractère « Naturel » et aux valeurs par défaut ? Les réglages fins, les familles et les réglages propres aux pistes sont aussi effacés."))) return;
    ui.char = "naturel"; ui.custom = null; ui.intensity = 50; ui.fine = {};
    ui.ensemble = Math.round(charEnsemble("naturel") * 100);
    for (const f of FAMILIES) ui.fam[f.id] = { on: f.on, dyn: f.dyn, pla: f.pla };
    manual = {}; ksOff = {}; famOv = {};
    refresh(); renderFile(); renderTracks(); syncCurveCount();
  });

  const adv = advanced(translate("Réglages fins"), el("div", { class: "stack" },
    el("div", { class: "row" },
      el("span", { class: "field-help" }, translate("Valeurs globales issues du caractère ; une valeur modifiée ici prime sur le caractère et l'intensité.")),
      el("span", { class: "sp" }), importCfg, exportCfg, resetBtn, importInput,
      el("button", { class: "link", type: "button", onclick: () => ctx.go("settings?section=humanizer") }, translate("Tous les réglages"))),
    fineNote,
    el("div", {}, groupTabs, globalsBody),
    el("div", { style: { borderTop: "1px solid var(--line)", paddingTop: "16px" } }, aiBox)));
  adv.querySelector("summary").append(advSummaryText);
  [...adv.querySelector("summary").childNodes].forEach((n) => { if (n.nodeType === 3 && n.textContent === translate("Réglages fins")) n.remove(); });

  // ---------- Événements globaux ----------
  window.addEventListener("suite:route", (e) => { if (e.detail !== "humanizer" && player.playing) player.stop(); });
  document.addEventListener("keydown", (e) => {
    if (root.closest(".hidden") || root.classList.contains("hidden")) return;
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && fileInfo && !runBtn.disabled) { e.preventDefault(); runBtn.click(); }
  });
  ctx.onPrefs?.((section) => {
    if (!spec) return;
    if (section === "general") redrawRoll();
    if (section === "humanizer" || section === "llm") { refresh(); renderAi(); syncCurveCount(); }
  });

  // ---------- Mise en page ----------
  const [head, guide] = toolHeader({
    tool: "humanizer",
    kicker: "MIDI · Humanizer",
    title: translate("Nuances et placement rythmique"),
    lead: translate("Ajustez la vélocité, le décalage temporel et le phrasé. Comparez les deux versions avant d’exporter le MIDI."),
    input: [translate("Fichier MIDI"), "i-midi"],
    output: [translate("MIDI humanisé"), "i-midi"],
    guide: GUIDE,
  });

  clear(root, head, guide,
    fileCard,
    charCard,
    el("div", { class: "layout" }, famCard, curveAside),
    listenCard,
    adv);
  renderFile();
  renderFamilies();
  renderResult();
  renderCurveNav();
  renderOutput();

  return (async () => {
    try {
      spec = await api("/api/humanizer/spec");
      const saved = restore();
      if (saved?.ui) {
        const s = saved.ui;
        ui.char = s.char === "custom" ? (s.custom ? "custom" : "naturel") : CHARS.some((c) => c.id === s.char) ? s.char : "naturel";
        ui.custom = s.custom || null;
        if (Number.isFinite(s.intensity)) ui.intensity = s.intensity;
        ui.ensemble = Number.isFinite(s.ensemble) ? s.ensemble : null;
        const known = new Set(spec.params.map((p) => p.key));
        ui.fine = Object.fromEntries(Object.entries(s.fine || {}).filter(([k]) => known.has(k)));
        for (const f of FAMILIES) if (s.fam?.[f.id]) ui.fam[f.id] = { ...ui.fam[f.id], ...s.fam[f.id] };
      } else if (saved?.legacyGlobals) {
        // Ancienne page : seules les valeurs différentes des défauts deviennent des réglages fins
        for (const [k, v] of Object.entries(saved.legacyGlobals)) if (k in spec.defaults && !sameValue(spec.defaults[k], v)) ui.fine[k] = v;
        if ("ensemble_coherence" in ui.fine) { ui.ensemble = Math.round(ui.fine.ensemble_coherence * 100); delete ui.fine.ensemble_coherence; }
      }
      if (ui.ensemble === null) ui.ensemble = Math.round(charEnsemble(ui.char) * 100);
      buildGlobals();
      renderAi();
      refresh();
      syncCurveCount();
      const st = await api("/api/humanizer/state");
      if (st.charge) {
        const response = await api(`/api/humanizer/original?source_id=${encodeURIComponent(st.source_id)}`, { raw: true });
        if (fileInfo) return;
        try { original = parseMidi(await response.arrayBuffer()); }
        catch { original = null; }
        applyFile(st, saved?.file || null);
      }
    } catch (e) { toast(e.message, "err"); }
  })();
}
