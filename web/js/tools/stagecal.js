import { language, localizeLayout, translate } from "../i18n.js";
// Placement stéréo. Les modifications restent locales à Orchestra Suite.

import {
  advanced, api, badge, card, checkItem, clear, downloadBlob, sheetLabel, el, fmt, icon, notice, numberField, selectField,
  toast, toolHeader,
} from "../ui.js";
import { readStageFile, stageRequest } from "../stage-project.js";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const html = (markup, tag = "span") => el(tag, { html: markup });
const frNum = (v, d = 1) => fmt.num(Number(v) || 0, d);

// ====================================================================== état partagé

const S = {
  projet: { nom: null, pistes: [] },   // version de travail locale
  layouts: { types: [] },
  layout: null,                        // disposition chargée {type, variante, instruments:[…], …}
  rapport: null,                       // dernier rapport complet
  tolerance: 10,                       // pans
  pans: null,                          // instantané des pans avant la dernière modification d'effectif
  proposition: null,                   // redistribution à valider {lignes, conflits, notes, parId}
  secteur: null,                       // instrument sélectionné (carte ↔ tableau)
  zoom: false,
  modeEtq: null,                       // étiquettes de la carte : "noms", "num" ou null (auto selon la densité)
  ouverts: new Set(),                  // instruments dont l'éditeur de pan est ouvert (étape 2)
  ready: null,
};
/** Points d'accroche des pages (renseignés au montage de chacune). */
const ui = {};
const say = (text, kind = "info") => ui.say?.(text, kind);

const FAMILIES_LABEL = {
  strings: translate("Cordes"), woodwinds: translate("Bois"), brass: translate("Cuivres"), percussion: translate("Percussions"),
  percussion_haute: translate("Percussions hautes"), saxophones: "Saxophones", rhythm: translate("Rythmique"),
  keyboards: translate("Claviers"), choir: translate("Chœur"), trumpets: translate("Trompettes"), trombones: "Trombones", horns: translate("Soufflants"),
};
const ORDRE_FAMILIES = ["strings", "woodwinds", "brass", "saxophones", "trumpets", "trombones", "horns",
  "keyboards", "choir", "percussion", "percussion_haute", "rhythm"];
const COULEURS_SECTION = {
  strings: "#3b82f6", woodwinds: "#22c55e", brass: "#f59e0b", percussion: "#ef4444",
  saxophones: "#a855f7", trombones: "#06b6d4", trumpets: "#ec4899", rhythm: "#84cc16",
  percussion_haute: "#ef4444", keyboards: "#14b8a6", choir: "#8b5cf6", horns: "#f97316",
};
const PALETTE = ["#3b82f6", "#22c55e", "#f59e0b", "#ef4444", "#a855f7", "#06b6d4", "#ec4899", "#84cc16"];

function couleurSection(section) {
  const cle = String(section || "").trim().toLowerCase().replace(/\s+/g, "_");
  if (COULEURS_SECTION[cle]) return COULEURS_SECTION[cle];
  let somme = 0;
  for (const ch of cle) somme = (somme * 31 + ch.charCodeAt(0)) >>> 0;
  return PALETTE[somme % PALETTE.length];
}

const MOTS_VERDICT = {
  OK: translate("dans la tolérance"), PROFIL_OK: translate("disposition valide"),
  ECART_PROFIL: translate("écart à la disposition"), ERREUR_DONNEES: translate("erreur de données"),
  NON_VERIFIABLE: translate("non vérifiable"), HORS_PROFIL: translate("hors disposition"),
  PROFIL_INCOMPLET: translate("disposition partielle"), ERREUR_PROFIL: translate("disposition en erreur"),
  INCOHERENCE_GROUPE: translate("incohérence de groupe"),
};
const KIND_VERDICT = {
  OK: "ok", ECART_PROFIL: "warn", INCOHERENCE_GROUPE: "warn", PROFIL_INCOMPLET: "warn",
  ERREUR_DONNEES: "err", ERREUR_PROFIL: "err", NON_VERIFIABLE: "", HORS_PROFIL: "",
};

function fmtPan(x) {
  if (x === null || x === undefined || x === "") return "—";
  const n = Number(x);
  if (Number.isNaN(n)) return String(x);
  if (n === 0) return "C";
  return `${n > 0 ? "R" : "L"}${fmt.num(Math.abs(n), 1)}`;
}
function panAffiche(pan) {
  if (pan === null || pan === undefined || pan === "") return "";
  const n = Number(pan);
  if (Number.isNaN(n)) return pan;
  if (n === 0) return "C";
  return `${n < 0 ? "L" : "R"}${String(Math.abs(n)).replace(".", ",")}`;
}
const aDeclare = (t) => (t.pan !== null && t.pan !== undefined && t.pan !== "") ||
  (t.largeur !== null && t.largeur !== undefined && t.largeur !== "") || t.verrou === true;

// ====================================================================== initialisation

// Une simple consultation du projet ne doit pas réécrire les données.
function init() {
  S.ready ??= (async () => {
    try {
      const [catalogue, saved] = await Promise.all([api("/api/stagecal/layouts"), api("/api/stagecal/projet")]);
      S.layouts = catalogue;
      if (saved.projet) S.projet = saved.projet;
      S.tolerance = saved.disposition?.tolerance ?? 10;
      ui.tolerance?.set(S.tolerance);
      ui.fillTypes();
      if (!S.layouts.types.length) return;
      const ancien = saved.disposition;
      const type = S.layouts.types.find(t => t.id === ancien?.type);
      if (type) ui.typeSel.set(type.id);
      if (ancien && !type) say(translate("La disposition enregistrée est absente. Les pistes sont conservées."), "warn");
      await remplirVariantes(type && ancien.variante, true);
    } catch (err) {
      say(err.message, "err");
    }
  })();
  return S.ready;
}

const typeCourant = () => S.layouts.types.find((t) => t.id === ui.typeSel?.get());
const optionsVariantes = (type) =>
  (type?.variants ?? []).map((v) => [v.id, (v.label || v.id).split(" (")[0]]);

function remplirVariantes(preferred, initial = false) {
  const type = typeCourant();
  if (!type) { ui.varSel?.setOptions([], false); return; }
  ui.varSel.setOptions(optionsVariantes(type), false);
  const candidate = type.variants.some(v => v.id === preferred) ? preferred : type.default_variant;
  ui.varSel.set(type.variants.some(v => v.id === candidate) ? candidate : (type.variants[0]?.id ?? ""));
  return chargerDisposition(initial);
}

/** Le vocabulaire suit la disposition : les pistes dont l'instrument n'en fait pas partie sont
    retirées de l'effectif. Une confirmation protège seulement les valeurs déjà déclarées.
    Renvoie le nombre de pistes retirées, ou false si le changement est refusé. */
function alignerEffectif(disposition) {
  const ids = new Set((disposition.instruments ?? []).map((i) => i.id));
  const hors = S.projet.pistes.filter((t) => !ids.has(t.instrument));
  if (!hors.length) return 0;
  const declarees = hors.filter(aDeclare);
  if (declarees.length) {
    const exemples = declarees.slice(0, 4).map((t) => t.nom || t.id);
    const plus = declarees.length > 4 ? translate` … et ${fmt.count(declarees.length - 4, translate("autre"))}` : "";
    if (!confirm(translate`La disposition « ${disposition.type_label} · ${disposition.variante_label} » ne comporte pas ` +
        translate`${fmt.count(hors.length, translate("piste"))} en cours. Elles seront retirées de l'effectif, avec les valeurs ` +
        translate`déjà déclarées (${exemples.join(", ")}${plus}) : pans, largeur, verrou.\n\nContinuer ?`)) {
      return false;
    }
  }
  majPansPrecedents();   // les retraits restent connus du serveur (note « suppression »)
  S.projet.pistes = S.projet.pistes.filter((t) => ids.has(t.instrument));
  return hors.length;
}

/** Un changement refusé : les sélecteurs reviennent sur la disposition en cours. */
function restaurerDisposition() {
  if (!S.layout) return;
  ui.typeSel.set(S.layout.type);
  ui.varSel.setOptions(optionsVariantes(S.layouts.types.find((t) => t.id === S.layout.type)), false);
  ui.varSel.set(S.layout.variante);
}

let layoutRequest = 0;
async function chargerDisposition(initial = false) {
  const request = ++layoutRequest;
  const type = ui.typeSel?.get();
  const variante = ui.varSel?.get();
  if (!type || !variante) return;
  try {
    const disposition = await api(`/api/stagecal/layouts/${encodeURIComponent(type)}?variante=${encodeURIComponent(variante)}`);
    if (request !== layoutRequest) return;
    localizeLayout(disposition, typeCourant());
    const retirees = initial ? 0 : alignerEffectif(disposition);
    if (retirees === false) { restaurerDisposition(); return; }
    S.layout = disposition;
    ui.renderDescription?.();
    ui.renderSelection?.();
    await lancerAnalyse(initial);
    if (retirees) say(`${fmt.count(retirees, translate("piste retirée"), translate("pistes retirées"))} · ${S.layout.type_label}`, "ok");
  } catch (err) {
    say(translate`Disposition « ${type} » : ${err.message}`, "err");
  }
}

const instrumentParId = (id) => S.layout?.instruments.find((i) => i.id === id) || null;
const libelleInstrument = (id) => (id ? instrumentParId(id)?.label ?? id : "");

// ====================================================================== effectif

/** Id de piste libre : l'id d'instrument de la disposition, sinon p1, p2… */
function idLibre(preferred) {
  const pris = new Set(S.projet.pistes.map((t) => t.id));
  if (preferred && !pris.has(preferred)) return preferred;
  let n = S.projet.pistes.length + 1;
  while (pris.has(`p${n}`)) n += 1;
  return `p${n}`;
}

const pisteDe = (instrumentId) => S.projet.pistes.find((t) => t.instrument === instrumentId);

/** Ajoute une piste par instrument absent de l'effectif (une seule mise à jour). */
function ajouter(instruments) {
  const manquants = instruments.filter((i) => !pisteDe(i.id));
  if (!manquants.length) return 0;
  majPansPrecedents();
  for (const ins of manquants) {
    S.projet.pistes.push({ id: idLibre(ins.id), nom: ins.label, instrument: ins.id, famille: ins.section, pan: null, largeur: null });
  }
  effectifModifie();
  return manquants.length;
}

/** Retire les pistes de ces instruments ; confirme seulement si des valeurs déclarées disparaissent. */
function retirer(ids) {
  const pistes = S.projet.pistes.filter((t) => ids.includes(t.instrument));
  if (!pistes.length) return 0;
  const declarees = pistes.filter(aDeclare);
  if (declarees.length > 0 && !confirm(translate`Retirer ${fmt.count(pistes.length, translate("piste"))}, dont ${declarees.length} avec des valeurs déjà déclarées (pan, largeur, verrou) ?`)) {
    ui.renderSelection?.();
    return 0;
  }
  majPansPrecedents();   // fusion : les pistes retirées restent marquées comme « anciennes »
  S.projet.pistes = S.projet.pistes.filter((t) => !ids.includes(t.instrument));
  for (const id of ids) S.ouverts.delete(id);
  effectifModifie();
  return pistes.length;
}

function toutCocher() {
  if (!S.layout?.instruments?.length) return say(translate("Choisissez d'abord une disposition."), "warn");
  const n = ajouter(S.layout.instruments);
  say(n ? translate`${n} piste${n > 1 ? translate("s ajoutées") : translate(" ajoutée")}` : translate("L'effectif est déjà complet"), n ? "ok" : "info");
}
function toutDecocher() {
  const n = retirer(S.projet.pistes.map((t) => t.instrument));
  if (n) say(translate("Toutes les pistes ont été retirées."), "ok");
}

/** Une modification de l'effectif ou des valeurs déclarées : on recalcule (regroupé). */
let minuteur = null;
function effectifModifie() {
  ui.renderSelection?.();
  planifier();
}
function planifier() {
  clearTimeout(minuteur);
  sequence++;
  minuteur = setTimeout(() => lancerAnalyse(), 120);
}

// ====================================================================== analyse continue

let sequence = 0;

let saves = Promise.resolve();
function lancerAnalyse(apercu = false) {
  clearTimeout(minuteur);
  const mine = ++sequence;
  saves = saves.then(() => mine === sequence && analyser(mine, apercu));
  return saves;
}

async function analyser(mine, apercu) {
  if (!S.layout) return;
  // on attend que chaque piste ait un nom (sinon 422 à chaque frappe)
  if (S.projet.pistes.some((t) => !t.nom)) return;
  try {
    const rapport = await api("/api/stagecal/analyse", { json: { ...currentPlan(), apercu } });
    localizeLayout(rapport.disposition, typeCourant());
    if (mine !== sequence) return;
    const proposition = apercu ? null : await proposer();
    if (mine !== sequence) return;   // un calcul plus récent est parti entre-temps
    // rien à valider : l'état courant devient la référence des prochaines modifications d'effectif
    // (sinon les pans déclarés après un ajout ne seraient jamais connus du serveur)
    if (!proposition || (!proposition.lignes.length && !proposition.conflits.length)) majPansPrecedents(S.projet.pistes, true);
    S.rapport = rapport;
    S.proposition = proposition;
    ui.renderRapport?.();
    ui.refreshOut?.();
  } catch (err) {
    if (mine === sequence) say(err.message, "err");
  }
}

// ====================================================================== redistribution

function snapshotPans(pistes) {
  const m = {};
  for (const t of pistes) m[t.id] = { pan: t.pan ?? null, instrument: t.instrument ?? null, nom: t.nom ?? null };
  return m;
}

/** L'instantané du projet avant la dernière modification d'effectif : la redistribution en
    déduit ajouts (absents) et suppressions (trop). `reset` repart de zéro (redistribution
    traitée). En fusion, les pistes ajoutées n'entrent PAS dans l'instantané (elles restent des
    ajouts pour le serveur) et les ids retirés sont conservés (suppressions). */
function majPansPrecedents(pistes = S.projet.pistes, reset = false) {
  const snap = snapshotPans(pistes);
  if (reset || !S.pans) { S.pans = snap; return; }
  const fusion = {};
  for (const [pid, avant] of Object.entries(S.pans)) fusion[pid] = snap[pid] ?? avant;
  S.pans = fusion;
}

/** Demande au serveur la répartition des sections touchées depuis l'instantané. Ne modifie rien :
    renvoie la proposition (seuls les pans DÉJÀ déclarés peuvent être déplacés) ou null. */
async function proposer() {
  if (!S.layout || !S.pans) return null;
  let r;
  try {
    r = await api("/api/stagecal/redistribuer", { method: "POST", json: {
      disposition: { type: S.layout.type, variante: S.layout.variante },
      pans_avant: S.pans,
    } });
  } catch (err) {
    say(translate`Répartition automatique : ${err.message}`, "err");
    return null;
  }
  const lignes = r.propositions.filter((p) => p.avant !== null && p.apres !== null && p.avant !== p.apres);
  if (!lignes.length && !r.conflits.length && !r.notes.length) return null;
  return { lignes, conflits: r.conflits, notes: r.notes };
}

function appliquerProposition() {
  const prop = S.proposition;
  if (!prop) return;
  const parId = new Map(prop.lignes.map((p) => [String(p.piste_id), p]));
  for (const t of S.projet.pistes) {
    const p = parId.get(String(t.id));
    if (p) t.pan = Math.round(p.apres * 10) / 10;   // pan déjà déclaré, déplacé après accord
  }
  majPansPrecedents(S.projet.pistes, true);
  S.proposition = null;
  ui.renderSelection?.();
  toast(translate`${fmt.count(prop.lignes.length, translate("pan déplacé"), translate("pans déplacés"))} d'après la disposition`);
  planifier();
}

function ignorerProposition() {
  majPansPrecedents(S.projet.pistes, true);   // l'état courant devient la référence
  S.proposition = null;
  ui.renderRapport?.();
  ui.refreshOut?.();
  planifier();
}

function currentPlan() {
  return stageRequest(S.projet, S.layout, S.tolerance);
}

// ---------- Disposition et effectif ----------

/** Colonne de gauche : disposition et instruments (cocher suffit). */
function mountEffectif(root, ctx) {
  // ---------- 1. Disposition ----------
  ui.typeSel = selectField({ label: "Ensemble", options: [["", "—"]], onChange: () => remplirVariantes() });
  ui.varSel = selectField({ label: translate("Variante"), options: [], onChange: () => chargerDisposition() });
  const description = el("div", { class: "dispo-desc muted" });
  const exportProject = el("button", { class: "btn small", type: "button" }, icon("i-down", "sm"), translate("Exporter en JSON"));
  exportProject.addEventListener("click", async () => {
    if (!S.layout) return say(translate("Choisissez une disposition."), "warn");
    try {
      const body = currentPlan();
      const json = JSON.stringify(body, null, 2);
      await api("/api/stagecal/analyse", { json: { ...body, apercu: true } });
      downloadBlob(new Blob([json], { type: "application/json" }), "placement.json");
    } catch (e) { say(e.message, "err"); }
  });
  const input = el("input", { type: "file", accept: ".json", hidden: true });
  const importProject = el("button", { class: "btn small", type: "button", onclick: () => input.click() }, translate("Importer un projet"));
  const demo = el("button", { class: "link", type: "button" }, translate("Ouvrir l’exemple"));
  async function loadProject(file) {
    if (root.inert) return;
    root.inert = true;
    try {
      const data = file ? await readStageFile(file) : await api("/api/stagecal/exemples/projet");
      const body = stageRequest(data, S.layout, S.tolerance);
      await api("/api/stagecal/analyse", { json: { ...body, apercu: true } });
      if (S.projet.pistes.length && !confirm(translate("Remplacer le plan actuel par ce projet ? Exportez le plan actuel en JSON pour en garder une copie."))) return;
      clearTimeout(minuteur);
      sequence++;
      layoutRequest++;
      await saves;
      await api("/api/stagecal/analyse", { json: body });
      S.ready = null;
      S.pans = null;
      S.proposition = null;
      S.layout = null;
      S.ouverts.clear();
      await init();
    } catch (e) { say(e.message, "err"); }
    finally { root.inert = false; }
  }
  demo.addEventListener("click", () => loadProject());
  ctx.acceptFiles(files => loadProject(files[0]));
  input.addEventListener("change", () => {
    const file = input.files[0];
    input.value = "";
    if (file) loadProject(file);
  });
  const dispoCard = card({
    actions: [input, importProject, exportProject],
    step: 1, title: translate("Disposition de référence"), icon: "i-effectif",
    body: el("div", {}, el("div", { class: "dispo-fields" }, ui.typeSel, ui.varSel), description),
  });

  // ---------- 2. Instruments ----------
  const selection = el("div", {});
  const countInfo = el("span", { class: "card-sub" });
  const allBtn = el("button", { class: "btn small", type: "button" }, translate("Tout cocher"));
  const noneBtn = el("button", { class: "btn small ghost", type: "button" }, translate("Tout décocher"));
  allBtn.addEventListener("click", toutCocher);
  noneBtn.addEventListener("click", toutDecocher);
  const msg = el("span", { class: "msg" });
  const selCard = card({
    step: 2, title: "Instruments", icon: "i-effectif",
    sub: translate("Utilisez le crayon pour saisir un panoramique existant."),
    actions: [countInfo, allBtn, noneBtn],
    body: selection,
    foot: [msg],
  });
  root.append(dispoCard, selCard);

  // ---------- Messages ----------
  let msgTimer;
  ui.say = (text, kind = "info") => {
    msg.className = `msg ${kind}`;
    msg.textContent = text;
    clearTimeout(msgTimer);
    if (kind !== "err") msgTimer = setTimeout(() => { msg.textContent = ""; }, 6000);
    if (kind === "err") toast(text, "err");
  };

  // ---------- Listes ----------
  ui.fillTypes = () => {
    const types = S.layouts.types;
    if (!types.length) { ui.typeSel.setOptions([["", translate("aucun type d'ensemble")]], false); return; }
    ui.typeSel.setOptions(types.map((t) => [t.id, `${t.label}${t.source === "utilisateur" ? translate(" · personnel") : ""}`]), false);
    ui.typeSel.set(S.layout?.type && types.some((t) => t.id === S.layout.type) ? S.layout.type : types[0].id);
  };

  ui.renderDescription = () => {
    if (!S.layout) { clear(description); return; }
    const type = S.layouts.types.find((t) => t.id === S.layout.type);
    const joueurs = S.layout.instruments.reduce((s, i) => s + (Number(i.players) || 0), 0);
    const count = `${fmt.count(S.layout.instruments.length, "instrument")}, ${fmt.count(joueurs, translate("musicien"))}`;
    const detail = S.layout.variante_label?.match(/\((.+)\)$/)?.[1];
    clear(description, el("span", {}, count), demo, detail || type?.description
      ? el("div", { class: "dispo-note" }, detail ? detail[0].toLocaleUpperCase("fr") + detail.slice(1) + "." : type.description)
      : null);
  };

  // ---------- Sélection par famille ----------
  const etatGroupes = new Map();   // section → ouvert/fermé choisi à la main

  function familles(instruments) {
    const map = new Map();
    for (const ins of instruments) {
      if (!map.has(ins.section)) map.set(ins.section, []);
      map.get(ins.section).push(ins);
    }
    return [...map.keys()].sort((a, b) => {
      const ia = ORDRE_FAMILIES.indexOf(a), ib = ORDRE_FAMILIES.indexOf(b);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib) || a.localeCompare(b);
    }).map((s) => ({ section: s, label: FAMILIES_LABEL[s] || s, instruments: map.get(s) }));
  }

  /** id d'instrument de la disposition → sa piste (doublons et pistes hors disposition ignorés). */
  function gerees() {
    const ids = new Set((S.layout?.instruments ?? []).map((i) => i.id));
    const m = new Map();
    for (const t of S.projet.pistes) {
      if (t.instrument && ids.has(t.instrument)) m.set(t.instrument, m.has(t.instrument) ? null : t);
    }
    return m;
  }

  /** Éditeur d'une piste : pan, largeur, verrou. Recalcul quand une valeur est validée. */
  function editeur(t) {
    const pan = el("input", { class: "input small", type: "text", placeholder: translate("ex. L28,4"), value: panAffiche(t.pan), "aria-label": translate`Pan déclaré de ${t.nom}` });
    pan.addEventListener("input", () => { const v = pan.value.trim(); t.pan = v === "" ? null : v; });
    pan.addEventListener("change", planifier);
    const larg = el("input", { class: "input small", type: "text", placeholder: translate("ex. 30"), value: t.largeur ?? "", "aria-label": translate`Largeur de ${t.nom}` });
    larg.addEventListener("input", () => { const v = larg.value.trim(); t.largeur = v === "" ? null : v; });
    larg.addEventListener("change", planifier);
    const lock = el("input", { type: "checkbox" });
    lock.checked = t.verrou === true;
    lock.addEventListener("change", () => { t.verrou = lock.checked; planifier(); ui.renderSelection(); });
    return el("div", { class: "fam-edit" },
      el("label", { class: "f" }, translate("Pan déjà réglé (L/C/R)"), pan),
      el("label", { class: "f" }, translate("Largeur réglée (%)"), larg),
      el("label", { class: "lock", title: translate("Conserver cette position lors d’une redistribution") }, lock, icon("i-lock"), translate("Verrouiller")));
  }

  const resumeDeclare = (t) => [t.pan !== null && t.pan !== undefined && t.pan !== "" ? panAffiche(t.pan) : null,
    t.largeur !== null && t.largeur !== undefined && t.largeur !== "" ? `${t.largeur} %` : null].filter(Boolean).join(" · ");

  ui.renderSelection = () => {
    clear(selection);
    refreshOut();
    if (!S.layout?.instruments?.length) {
      countInfo.textContent = "";
      selection.append(el("div", { class: "empty" }, translate("Choisissez une disposition pour voir ses instruments.")));
      return;
    }
    const g = gerees();
    countInfo.textContent = `${g.size} / ${S.layout.instruments.length}`;
    allBtn.disabled = g.size === S.layout.instruments.length;
    noneBtn.disabled = g.size === 0;
    for (const fam of familles(S.layout.instruments)) {
      const sel = fam.instruments.filter((i) => g.get(i.id)).length;
      const musiciens = fam.instruments.reduce((s, i) => s + (Number(i.players) || 0), 0);
      const group = el("details", { class: "fam-group" });
      group.open = etatGroupes.has(fam.section) ? etatGroupes.get(fam.section) : true;
      group.addEventListener("toggle", () => etatGroupes.set(fam.section, group.open));
      const all = el("input", { type: "checkbox", "aria-label": translate`Tout le pupitre : ${fam.label}`, title: translate("Cocher / décocher toute la famille") });
      all.checked = sel === fam.instruments.length;
      all.indeterminate = sel > 0 && sel < fam.instruments.length;
      all.addEventListener("change", () => (all.checked ? ajouter(fam.instruments) : retirer(fam.instruments.map((i) => i.id))));
      group.append(el("summary", {}, all,
        el("span", { class: "fam-dot", style: { background: couleurSection(fam.section) } }), fam.label,
        el("span", { class: "fam-count" }, translate`${sel}/${fam.instruments.length} · ${musiciens} musicien${musiciens > 1 ? "s" : ""}`)));
      const body = el("div", { class: "fam-body" });
      for (const ins of fam.instruments) {
        const t = g.get(ins.id);
        const box = el("input", { type: "checkbox", id: `sel-${ins.id}` });
        box.checked = !!t;
        box.addEventListener("change", () => (box.checked ? ajouter([ins]) : retirer([ins.id])));
        const more = el("div", { class: "fam-more hidden" }, html(
          translate`id <code>${esc(ins.id)}</code> · x ${frNum(ins.x)} m · y ${frNum(ins.y)} m · z ${frNum(ins.z)} m · largeur ${frNum(ins.spread_m)} m · ${fmt.count(Number(ins.players), translate("musicien"))}`));
        const info = el("button", { class: "fam-btn", type: "button", title: translate`Coordonnées de « ${ins.label} »`, "aria-label": translate`Coordonnées de ${ins.label}` }, icon("i-info"));
        info.addEventListener("click", () => more.classList.toggle("hidden"));
        const open = t && S.ouverts.has(ins.id);
        const edit = t ? el("button", { class: `fam-btn${open ? " on" : ""}`, type: "button", title: translate("Déclarer un pan déjà réglé dans Logic"), "aria-label": translate`Déclarer le pan de ${ins.label}`, "aria-expanded": String(!!open) }, icon("i-edit")) : null;
        edit?.addEventListener("click", () => { S.ouverts.has(ins.id) ? S.ouverts.delete(ins.id) : S.ouverts.add(ins.id); ui.renderSelection(); });
        const declared = t && aDeclare(t) ? badge(resumeDeclare(t) || translate("verrouillé"), "accent") : null;
        body.append(...[
          el("div", { class: `fam-line${t ? " on" : ""}` }, box, el("label", { for: box.id }, ins.label),
            el("span", { class: "fam-players" }, declared || translate`${ins.players} musicien${ins.players > 1 ? "s" : ""}`),
            t?.verrou ? icon("i-lock", "sm") : null, edit, info),
          open ? editeur(t) : null, more].filter(Boolean));
      }
      group.append(body);
      selection.append(group);
    }
  };

  // ---------- État affiché à l'accueil ----------
  function refreshOut() {
    const n = gerees().size;
    ctx.status(n && S.layout ? `${n} instrument${n > 1 ? "s" : ""} · ${S.layout.variante_label}` : "");
  }
  ui.refreshOut = refreshOut;

  ui.renderSelection();
}

// ====================================================================== PANORAMIQUES

/** Demi-largeur proposée d'un instrument en pans (null si non applicable). */
function demiLargeurPans(ins) {
  const dispo = S.rapport?.disposition?.instruments ?? [];
  const demi = Math.max(0, ...dispo.map((i) => Math.abs(Number(i.x) || 0)));
  const spread = Number(ins?.spread_m) || 0;
  if (!ins || demi <= 0 || spread <= 0) return null;
  return 64 * spread / demi / 2;
}
const largeurPct = (ins) => { const h = demiLargeurPans(ins); return h === null ? null : h / 64 * 100; };

function texteLargeur(ins, declaree) {
  const h = demiLargeurPans(ins);
  const prop = h !== null ? translate`largeur proposée ≈${frNum(h / 64 * 100)} % (±${frNum(h)} pans)` : translate("largeur proposée : non applicable (0 m)");
  const decl = (declaree === null || declaree === undefined)
    ? translate("largeur déclarée —")
    : translate`largeur déclarée ${frNum(declaree)} % (±${frNum(declaree / 100 * 64)} pans)`;
  return `${prop} · ${decl}`;
}

/** Fiche d'un instrument : position 3D, pans, pistes concernées. */
function ficheInstrument(ins) {
  const x = Number(ins.x) || 0;
  const cote = x < 0 ? translate("gauche") : x > 0 ? translate("droite") : translate("centre");
  const pistes = (S.rapport?.resultats ?? []).filter((e) => e.instrument === ins.id);
  const lignes = pistes.map((e) =>
    translate`<li><strong>${esc(e.nom || "—")}</strong> : pan proposé ${esc(fmtPan(e.pan_propose))}` +
    translate` · pan déclaré ${esc(e.pan === null ? "—" : fmtPan(e.pan))} · ${esc(MOTS_VERDICT[e.verdict] ?? e.verdict)}` +
    `<br><small class="muted">${esc(texteLargeur(ins, e.largeur))}</small></li>`).join("");
  return `<strong>${esc(ins.label)}</strong> — ${esc(FAMILIES_LABEL[ins.section] || ins.section)}` +
    translate`<br>x ${esc(ins.x)} m (${cote}) · fond ${esc(ins.y)} m · praticable ${esc(ins.z)} m` +
    translate` · emprise ${esc(ins.spread_m)} m · ${fmt.count(Number(ins.players), translate("musicien"))}` +
    (lignes ? `<ul>${lignes}</ul>` : translate`<br><em>Aucune piste sélectionnée pour cet instrument.</em>`);
}

/** Secteur annulaire SVG (radians, 0 = face au chef, positif = droite). */
function secteur(cx, cy, th1, th2, r1, r2) {
  const P = (th, r) => `${(cx + r * Math.sin(th)).toFixed(1)} ${(cy - r * Math.cos(th)).toFixed(1)}`;
  const r1c = Math.max(r1, 1.5);
  const grand = th2 - th1 > Math.PI ? 1 : 0;
  return `M ${P(th1, r2)} A ${r2.toFixed(1)} ${r2.toFixed(1)} 0 ${grand} 1 ${P(th2, r2)}` +
         ` L ${P(th2, r1c)} A ${r1c.toFixed(1)} ${r1c.toFixed(1)} 0 ${grand} 0 ${P(th1, r1c)}` +
         ` L ${P(th1, r2)} Z`;
}

/** Colonne de droite et bandes pleine largeur : proposition, tableau, carte, détails. */
function mountPanning({ propo, main, tail }, ctx) {
  // Réglage fin : la tolérance du contrôle (dans le corps recréé à chaque rendu → construit une fois ici)
  const tolerance = numberField({ label: translate("Tolérance du panoramique"), min: 0, max: 128, step: 0.5, value: S.tolerance,
    help: translate("Écart maximal accepté entre la position saisie et la cible. Choisissez 0 pour signaler toute différence."),
    onChange: (v) => { S.tolerance = v !== null && v >= 0 ? Math.min(v, 128) : 10; planifier(); } });
  ui.tolerance = tolerance;
  const reglages = advanced(translate("Réglages fins"), tolerance);

  /** Carte de la disposition : secteurs placés par x (angle) et y (anneau). */
  function carteScene(onPick) {
    const dispos = S.rapport?.disposition?.instruments;
    if (!dispos?.length) return null;
    const usages = new Map();
    for (const e of S.rapport.resultats) {
      if (e.instrument === null) continue;
      const u = usages.get(e.instrument) || { nb: 0, pan: null, declare: null, largeur: null };
      u.nb += 1;
      if (u.largeur === null && e.largeur !== null && e.largeur !== undefined) u.largeur = e.largeur;
      if (u.pan === null && e.pan_propose !== null) u.pan = e.pan_propose;
      if (u.declare === null && e.pan !== null) u.declare = e.pan;
      usages.set(e.instrument, u);
    }

    const yMax = Math.max(...dispos.map((i) => Number(i.y) || 0), 3) + 1.6;
    const echelle = 330 / yMax;                 // px par mètre
    const xMax = Math.max(...dispos.map((i) => Math.abs(Number(i.x)) || 0), 1);
    const CX = 370, CY = 402;
    const thMax = 1.15;                          // ±66° : cadre de la projection

    let svg = translate`<svg class="scene" viewBox="0 0 740 ${CY + 30}" role="img" aria-label="Carte de la scène">`;
    svg += `<line class="sc-axis" x1="${CX - 340}" y1="${CY}" x2="${CX + 340}" y2="${CY}"/>`;
    svg += `<line class="sc-axis-v" x1="${CX}" y1="${CY}" x2="${CX}" y2="${CY - 340}"/>`;
    for (let m = 2; m <= yMax - 1.6; m += 2) {
      const r = echelle * m;
      svg += `<path class="sc-ring" d="M ${CX - r * Math.sin(thMax)} ${CY - r * Math.cos(thMax)} A ${r} ${r} 0 0 1 ${CX + r * Math.sin(thMax)} ${CY - r * Math.cos(thMax)}"/>`;
      svg += `<text x="${CX + 4}" y="${CY - r + 12}" class="etq-echelle">${m} m</text>`;
    }
    for (let m = 1; m < yMax - 1.6; m += 1) {
      const py = CY - echelle * m;
      const maj = m % 2 === 0;
      svg += `<line class="sc-tick${maj ? " maj" : ""}" x1="${CX - (maj ? 8 : 5)}" y1="${py}" x2="${CX - 3}" y2="${py}"/>`;
    }
    const xCad = Math.min(Math.max(Math.ceil(xMax), 2) + 1, Math.floor(348 / echelle));
    for (let m = -xCad; m <= xCad; m += 1) {
      const px = CX + echelle * m;
      const maj = m % 2 === 0;
      svg += `<line class="sc-tick${maj ? " maj" : ""}" x1="${px}" y1="${CY + (maj ? 6 : 3)}" x2="${px}" y2="${CY + (maj ? 12 : 8)}"/>`;
      if (maj) svg += `<text x="${px}" y="${CY + 26}" class="etq-echelle" text-anchor="middle">${m === 0 ? "0" : `${m > 0 ? "+" : "−"}${Math.abs(m)}`} m</text>`;
    }
    svg += `<text x="${CX + echelle * xCad + 6}" y="${CY + 26}" class="etq-echelle">R</text>`;
    svg += `<text x="${CX - echelle * xCad - 22}" y="${CY + 26}" class="etq-echelle">L</text>`;
    svg += translate`<circle class="sc-chef" cx="${CX}" cy="${CY}" r="5"/><text x="${CX + 10}" y="${CY + 4}" class="etq-echelle">chef</text>`;

    // seuls les instruments présents dans l'effectif ; effectif vide → toute la disposition en pâle
    const presentes = dispos.filter((ins) => usages.has(ins.id));
    const montres = presentes.length ? presentes : dispos;
    const trie = [...montres].sort((a, b) => (b.y - a.y) || (a.x - b.x));
    const fiches = new Map();

    // ---- 1. géométrie brute de chaque secteur (angle = pan réellement calculé, anneau = éloignement)
    const G = trie.map((ins) => {
      const y = Math.max(Number(ins.y) || 0, 0.6);
      const x = Number(ins.x) || 0;
      const spread = Math.max(Number(ins.spread_m) || 0.4, 0.4);
      const u = usages.get(ins.id) || { nb: 0, pan: null, declare: null, largeur: null };
      const panAng = u.declare !== null ? u.declare : (u.pan !== null ? u.pan : null);
      const xAng = panAng !== null ? panAng / 64 * xMax : x;
      const phi0 = Math.min(Math.atan(spread / 2 / y), 0.6);
      return { ins, u, y, th: Math.atan2(xAng, y), phi0, phi: phi0, yIn: y - 0.3, yOut: y + 0.3 };
    });

    // ---- 2. anti-chevauchement des secteurs : on resserre d'abord la largeur angulaire
    // (les secteurs voisins d'un même anneau), puis, si deux secteurs restent superposés
    // (pans quasi identiques), on partage l'épaisseur de l'anneau entre eux.
    const MARGE = 0.014, PHI_MIN = 0.03;
    const radial = (g, h) => g.yIn < h.yOut - 0.01 && h.yIn < g.yOut - 0.01;
    const angulaire = (g, h) => Math.abs(g.th - h.th) < g.phi + h.phi + MARGE;
    for (let tour = 0; tour < 4; tour++) {
      for (let i = 0; i < G.length; i++) for (let j = i + 1; j < G.length; j++) {
        const g = G[i], h = G[j];
        if (!radial(g, h) || !angulaire(g, h)) continue;
        const k = (Math.abs(g.th - h.th) - MARGE) / (g.phi + h.phi);
        const f = Math.max(k, 0.35);
        g.phi = Math.max(g.phi * f, PHI_MIN); h.phi = Math.max(h.phi * f, PHI_MIN);
      }
    }
    for (let tour = 0; tour < 3; tour++) {
      for (let i = 0; i < G.length; i++) for (let j = i + 1; j < G.length; j++) {
        let g = G[i], h = G[j];
        if (!radial(g, h) || !angulaire(g, h)) continue;
        if (g.y > h.y) [g, h] = [h, g];          // g = le plus proche du chef
        const mid = g.y === h.y ? g.y : (g.y + h.y) / 2;
        const ecart = g.y === h.y ? 0.02 : 0;
        g.yOut = Math.min(g.yOut, mid - ecart);
        h.yIn = Math.max(h.yIn, mid + ecart);
      }
    }

    // ---- 3. étiquettes : positions candidates autour du secteur, première sans collision
    // mode d'étiquetage : noms sur la carte, ou pastilles numérotées + légende (auto si > 16 instruments)
    const mode = S.modeEtq || (G.length > 16 ? "num" : "noms");
    const ordFam = (sec) => { const i = ORDRE_FAMILIES.indexOf(sec); return i === -1 ? 99 : i; };
    const ordre = [...G].sort((a, b) => (ordFam(a.ins.section) - ordFam(b.ins.section)) || (dispos.indexOf(a.ins) - dispos.indexOf(b.ins)));
    const numero = new Map(ordre.map((g, i) => [g.ins.id, i + 1]));
    const dense = mode === "noms" && G.length > 18;                     // beaucoup d'étiquettes : police réduite
    if (dense) svg = svg.replace('class="scene"', 'class="scene dense"');
    const LH = mode === "num" ? 20 : (dense ? 13 : 14), TXT = dense ? 5.8 : 6.4;                       // hauteur et largeur moyenne d'un caractère (px)
    const polar = (th, r) => [CX + r * Math.sin(th), CY - r * Math.cos(th)];
    const pointsDe = (g) => {                        // échantillon des points du secteur
      const pts = [];
      for (const th of [g.th - g.phi, g.th, g.th + g.phi])
        for (const r of [echelle * g.yIn, echelle * (g.yIn + g.yOut) / 2, echelle * g.yOut]) pts.push(polar(th, Math.max(r, 6)));
      return pts;
    };
    const pointsSecteurs = G.map(pointsDe);
    const rects = [];                                // étiquettes déjà posées
    const heurte = (r, soi) => {
      let n = 0;
      if (r.x0 < 6 || r.x1 > 734 || r.y0 < 4 || r.y1 > CY - 2) n += 3;
      for (const o of rects) if (r.x0 < o.x1 + 2 && o.x0 < r.x1 + 2 && r.y0 < o.y1 + 1 && o.y0 < r.y1 + 1) n += 2;
      pointsSecteurs.forEach((pts, k) => {
        if (k === soi) return;
        for (const [px, py] of pts) if (px > r.x0 - 3 && px < r.x1 + 3 && py > r.y0 - 3 && py < r.y1 + 3) { n += 1; break; }
      });
      return n;
    };
    let etiquettes = "";
    G.forEach((g, idx) => {
      const { ins, u } = g;
      const couleur = couleurSection(ins.section);
      const rOut = echelle * g.yOut, rIn = Math.max(echelle * g.yIn, 6);
      const tip = `${ins.label} — ${u.pan !== null ? translate`pan proposé ${fmtPan(u.pan)}` : translate("pas de piste")}` +
        (u.declare !== null ? translate`, pan déclaré ${fmtPan(u.declare)}` : "") + `, ${texteLargeur(ins, u.largeur)}`;
      fiches.set(ins.id, ficheInstrument(ins));
      svg += `<path class="secteur${u.nb ? " utilise" : " vide"}" data-id="${esc(ins.id)}" tabindex="0" role="button"` +
        translate` aria-label="${esc(ins.label)} : détails" d="${secteur(CX, CY, g.th - g.phi, g.th + g.phi, rIn, rOut)}"` +
        ` fill="${couleur}" fill-opacity="${u.nb ? 0.5 : 0.22}" ${u.nb ? `stroke="${couleur}"` : ""} stroke-width="${u.nb ? 1.6 : 1}">` +
        `<title>${esc(tip)}</title></path>`;

      const nomComplet = libelleInstrument(ins.id);
      const nom = mode === "num" ? String(numero.get(ins.id)) : nomComplet;
      const w = mode === "num" ? 20 : nom.length * TXT;
      const cands = [];
      for (const off of [13, 27, 41, 55, 69, 83]) for (const dx of [0, -0.5, 0.5, -1, 1, -1.5, 1.5, -2.2, 2.2, -3, 3]) cands.push({ off, dx });
      for (const off of [13, 27]) for (const dx of [0, -0.6, 0.6]) if (rIn - off > 24) cands.push({ off: -off, dx });   // à l'intérieur
      // le plus proche d'abord : un cran de plus vers l'extérieur coûte moins qu'un grand décalage latéral
      const cout = (c) => (Math.abs(c.off) - 13) / 14 + Math.abs(c.dx) * 1.7 + (c.off < 0 ? 0.4 : 0);
      cands.sort((a, b) => cout(a) - cout(b));
      let meilleur = null;
      for (const c of cands) {
        const r = c.off >= 0 ? rOut + c.off : rIn + c.off;
        const th2 = g.th + (c.dx * w) / Math.max(r, 30);       // décalage le long de l'arc
        const [lx, ly] = polar(th2, r);
        const rect = { x0: lx - w / 2, x1: lx + w / 2, y0: ly - LH + 3, y1: ly + 3, lx, ly };
        const n = heurte(rect, idx) + (Math.abs(c.off) > 13 ? 0.01 : 0) + Math.abs(c.dx) * 0.001 + (c.off < 0 ? 0.005 : 0);
        if (!meilleur || n < meilleur.n) meilleur = { n, rect, c };
        if (n < 0.1) break;
      }
      const { rect, c } = meilleur;
      rects.push(rect);
      if (Math.abs(c.off) > 13 || c.dx !== 0) {                // trait de rappel vers le secteur
        const [sx, sy] = polar(g.th, c.off >= 0 ? rOut : rIn);
        etiquettes += `<line class="sc-leader" x1="${sx.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${rect.lx.toFixed(1)}" y2="${(rect.ly - 4 + (rect.ly < sy ? 6 : -6)).toFixed(1)}"/>`;
      }
      if (mode === "num") {
        const cy = rect.ly - LH / 2 + 3;
        etiquettes += `<circle class="pastille" cx="${rect.lx.toFixed(1)}" cy="${cy.toFixed(1)}" r="9.5" style="stroke:${couleur}"/>` +
          `<text x="${rect.lx.toFixed(1)}" y="${(cy + 4).toFixed(1)}" class="pastille-n" text-anchor="middle">${esc(nom)}</text>`;
      } else {
        etiquettes += `<text x="${rect.lx.toFixed(1)}" y="${rect.ly.toFixed(1)}" class="etq" text-anchor="middle">${esc(nom)}</text>`;
      }
    });
    svg += etiquettes;
    svg += "</svg>";

    const wrap = el("div", { class: "scene-wrap", html: svg });
    const zoom = el("button", { class: "btn small scene-zoom", type: "button" });
    function updateZoom() {
      wrap.classList.toggle("enlarged", S.zoom);
      zoom.textContent = S.zoom ? translate("Vue entière") : translate("Agrandir");
      zoom.setAttribute("aria-label", S.zoom ? translate("Afficher toute la scène") : translate("Agrandir la carte"));
      if (S.zoom) {
        wrap.tabIndex = 0;
        requestAnimationFrame(() => { wrap.scrollLeft = (wrap.scrollWidth - wrap.clientWidth) / 2; });
      } else {
        wrap.removeAttribute("tabindex");
      }
    }
    zoom.addEventListener("click", () => { S.zoom = !S.zoom; updateZoom(); });
    updateZoom();
    const detail = el("div", { class: "scene-detail notice info hidden" });
    const paths = [...wrap.querySelectorAll(".secteur")];
    const fermer = () => { S.secteur = null; detail.classList.add("hidden"); paths.forEach((p) => p.classList.remove("choisi")); onPick?.(null); };
    const montrer = (id) => {
      if (!fiches.has(id)) return;
      S.secteur = id;
      const close = el("button", { class: "btn small ghost", type: "button" }, translate("Fermer"));
      close.addEventListener("click", fermer);
      clear(detail, html(fiches.get(id), "div"), close);
      detail.classList.remove("hidden");
      paths.forEach((p) => p.classList.toggle("choisi", p.dataset.id === id));
      onPick?.(id);
    };
    for (const p of paths) {
      p.addEventListener("click", () => montrer(p.dataset.id));
      p.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); montrer(p.dataset.id); } });
    }

    const sections = [...new Set(montres.map((i) => i.section))];
    const legend = el("div", { class: "scene-legend" }, sections.map((s) => {
      const puce = el("span", {}, el("i", { style: { background: couleurSection(s) } }), FAMILIES_LABEL[s] || s);
      puce.addEventListener("mouseenter", () => paths.forEach((p) => { p.style.fillOpacity = p.getAttribute("fill") === couleurSection(s) ? 0.75 : 0.08; }));
      puce.addEventListener("mouseleave", () => paths.forEach((p) => { p.style.fillOpacity = p.classList.contains("utilise") ? 0.5 : 0.22; }));
      return puce;
    }));
    // légende numérotée (mode pastilles) : un clic ouvre la fiche, le survol met le secteur en évidence
    const cle = mode !== "num" ? null : el("div", { class: "scene-key" }, ordre.map((g) => {
      const b = el("button", { class: "key-item", type: "button" },
        el("span", { class: "key-n", style: { borderColor: couleurSection(g.ins.section) } }, String(numero.get(g.ins.id))),
        libelleInstrument(g.ins.id));
      const chemin = () => paths.find((q) => q.dataset.id === g.ins.id);
      b.addEventListener("click", () => montrer(g.ins.id));
      b.addEventListener("mouseenter", () => { const q = chemin(); if (q) q.style.fillOpacity = 0.85; });
      b.addEventListener("mouseleave", () => { const q = chemin(); if (q) q.style.fillOpacity = q.classList.contains("utilise") ? 0.5 : 0.22; });
      return b;
    }));
    const seg = (valeur, texte) => {
      const b = el("button", { class: `btn small${mode === valeur ? " primary" : ""}`, type: "button", "aria-pressed": String(mode === valeur) }, texte);
      b.addEventListener("click", () => { S.modeEtq = valeur; ui.renderRapport?.(); });
      return b;
    };
    const barre = el("div", { class: "scene-bar" }, zoom,
      el("span", { class: "muted" }, translate("Étiquettes")), seg("noms", translate("Noms")), seg("num", translate("Numéros")));
    const node = el("div", {}, barre, wrap, legend, ...(cle ? [cle] : []), detail);
    node.montrer = montrer;
    node.has = (id) => fiches.has(id);
    return node;
  }

  /** Tableau principal : ce qu'il faut régler dans Logic (cliquable → fiche sur la carte). */
  function tableLogic(rapport, selectionner) {
    const parId = {};
    for (const i of rapport.disposition?.instruments ?? []) parId[i.id] = i;
    const rows = rapport.resultats.map((e) => {
      const ins = parId[e.instrument];
      const pct = largeurPct(ins);
      let controle = el("span", { class: "muted" }, "—");
      if (e.pan !== null && e.pan !== undefined) {
        controle = el("div", {}, badge(MOTS_VERDICT[e.verdict] ?? e.verdict, KIND_VERDICT[e.verdict] ?? ""),
          el("span", { class: "sub" }, translate`déclaré ${fmtPan(e.pan)}${e.ecart !== null ? translate` · écart ${e.ecart > 0 ? "+" : ""}${String(e.ecart).replace(".", ",")}` : ""}`));
      }
      const tr = el("tr", { class: e.instrument ? "pick" : "", "data-ins": e.instrument || "", tabindex: e.instrument ? "0" : null },
        el("td", {}, el("span", { class: "name" }, e.nom || "—"),
          e.instrument && libelleInstrument(e.instrument) !== e.nom ? el("span", { class: "sub" }, libelleInstrument(e.instrument)) : null),
        el("td", { class: "r" }, el("span", { class: "big" }, fmtPan(e.pan_propose)), e.source_cible === "defaut" ? el("span", { class: "sub" }, translate("(défaut)")) : null),
        el("td", { class: "r" }, pct === null ? el("span", { class: "muted" }, "—") : el("span", { class: "big" }, `${frNum(pct)} %`)),
        el("td", {}, controle));
      if (e.instrument) {
        tr.addEventListener("click", () => selectionner(e.instrument));
        tr.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); selectionner(e.instrument); } });
      }
      return tr;
    });
    const thead = el("tr", {},
      el("th", {}, translate("Piste")),
      el("th", { class: "r", title: translate("Dérivé du placement 3D de la disposition") }, "Pan"),
      el("th", { class: "r", title: translate("Réglage largeur Logic (stéréo), d'après l'emprise de l'instrument") }, translate("Largeur")),
      el("th", { title: translate("Comparaison avec le panoramique saisi à l’étape 2") }, translate("Contrôle")));
    return el("div", { class: "table-wrap" }, el("table", { class: "table logic-pan" }, el("thead", {}, thead), el("tbody", {}, rows)));
  }

  function panMessages(entry) {
    if (language === "fr") return entry.messages;
    const target = fmtPan(entry.pan_propose) + (entry.source_cible === "defaut" ? " (default)" : "");
    return entry.messages.map(message => {
      if (message.startsWith("Position proposée ")) return `Suggested pan ${target}. Enter the current pan to compare.`;
      if (message.startsWith("La position respecte ")) return `Within ${entry.tolerance} pan units of ${target}.`;
      if (message.startsWith("Un écart de ")) {
        const direction = entry.ecart > 0 ? "right" : "left";
        return `${Math.abs(entry.ecart)} units to the ${direction}, beyond the tolerance of ${entry.tolerance}. Compare with ${target} by ear.`;
      }
      return translate(message);
    });
  }

  /** Tableau détaillé (écarts de pan et de largeur, explications du contrôle). */
  function tableDetail(rapport) {
    const parId = {};
    let demi = 0;
    for (const i of rapport.disposition?.instruments ?? []) parId[i.id] = i;
    if (rapport.disposition?.instruments?.length) demi = Math.max(...rapport.disposition.instruments.map((i) => Math.abs(Number(i.x) || 0)));
    const panStr = (v) => String(v).replace(".", ",");
    const rows = rapport.resultats.map((e) => {
      const ins = parId[e.instrument];
      const larg = ins && demi > 0 ? 64.0 * (Number(ins.spread_m) || 0) / demi : null;   // largeur totale en pans
      const largDecl = (e.largeur === null || e.largeur === undefined) ? null : (e.largeur / 100) * 64;
      const half = larg !== null ? larg / 2 : null;
      const ecartLarg = (largDecl !== null && half !== null && half > 0) ? largDecl - half : null;
      const pct = (half !== null && half > 0) ? (half / 64) * 100 : null;
      let explLarg = "";
      if (half !== null && half > 0) {
        explLarg = largDecl === null
          ? translate`Largeur proposée de ${frNum(pct)} %.`
          : translate`Comparez la largeur saisie avec le réglage proposé de ${frNum(pct)} %.`;
      } else if (larg === 0 && largDecl !== null) {
        explLarg = translate("La disposition ne précise aucune largeur pour cet instrument.");
      }
      const expl = [...panMessages(e), explLarg].filter(Boolean);
      return el("tr", {},
        el("td", {}, el("span", { class: "name" }, e.nom || "—")),
        el("td", { class: "r" }, fmtPan(e.pan_propose)),
        el("td", { class: "r" }, e.pan === null ? "—" : fmtPan(e.pan)),
        el("td", { class: "r" }, e.ecart === null ? "—" : `${e.ecart > 0 ? "+" : ""}${panStr(e.ecart)} (tol ${panStr(e.tolerance)})`),
        el("td", { class: "r" }, largDecl === null ? "—" : `${frNum(e.largeur)} %`),
        el("td", { class: "r" }, ecartLarg === null ? "—" : translate`${ecartLarg > 0 ? "+" : ""}${frNum(ecartLarg)} pans`),
        el("td", { class: "expl" }, expl.map((t) => el("div", {}, t))));
    });
    const head = el("tr", {}, [translate("Piste"), translate("Pan proposé"), translate("Pan déclaré"), translate("Écart pan"), translate("Largeur déclarée"), translate("Écart largeur"), translate("Explications")]
      .map((t, i) => el("th", { class: i > 0 && i < 6 ? "r" : "" }, t)));
    return el("div", { class: "table-wrap" }, el("table", { class: "table" }, el("thead", {}, head), el("tbody", {}, rows)));
  }

  /** Redistribution proposée : à accepter ou ignorer (rien n'est écrit sans accord). */
  function carteProposition(prop) {
    const lignes = prop.lignes;
    const acts = lignes.length ? [
      (() => { const b = el("button", { class: "btn small", type: "button" }, translate("Ignorer")); b.addEventListener("click", ignorerProposition); return b; })(),
      (() => { const b = el("button", { class: "btn small primary", type: "button" }, translate`Appliquer (${lignes.length})`); b.addEventListener("click", appliquerProposition); return b; })(),
    ] : [(() => { const b = el("button", { class: "btn small", type: "button" }, "Ok"); b.addEventListener("click", ignorerProposition); return b; })()];
    return card({
      title: lignes.length ? translate("Redistribution proposée") : translate("Répartition de l'effectif"), icon: "i-effectif",
      sub: lignes.length
        ? translate("Des instruments ont été ajoutés ou retirés : voici les pans déjà déclarés que la disposition déplacerait.")
        : translate("La répartition suit la disposition choisie."),
      actions: acts,
      body: el("div", { class: "stack" },
        lignes.length ? el("ul", { class: "limits" }, lignes.slice(0, 12).map((p) =>
          el("li", {}, el("strong", {}, p.nom), ` : ${fmtPan(p.avant)} → ${fmtPan(p.apres)}`))) : null,
        lignes.length > 12 ? el("div", { class: "muted" }, translate`… et ${fmt.count(lignes.length - 12, translate("autre"))}`) : null,
        ...prop.conflits.map((c) => notice("warn", `⚠ ${c.message}`)),
        ...prop.notes.map((n) => el("div", { class: "muted" }, n))),
    });
  }

  function tsv(rapport) {
    const parId = {};
    for (const i of rapport.disposition?.instruments ?? []) parId[i.id] = i;
    const lignes = [[translate("Piste"), "Pan", translate("Largeur %")]];
    for (const e of rapport.resultats) {
      const pct = largeurPct(parId[e.instrument]);
      lignes.push([sheetLabel(e.nom), fmtPan(e.pan_propose), pct === null ? "" : frNum(pct)]);
    }
    return lignes.map((l) => l.join("\t")).join("\n");
  }

  function render() {
    const rapport = S.rapport;
    clear(propo); clear(main); clear(tail);
    if (!rapport) {
      main.append(card({
        title: translate("À reporter dans Logic"), icon: "i-logic",
        body: el("div", { class: "empty" }, translate("Choisissez une disposition pour afficher les panoramiques proposés.")),
      }));
      ctx.output(null);
      ctx.status("");
      return;
    }
    const dispos = rapport.disposition;
    const titre = dispos ? `${dispos.type_label || dispos.type} · ${dispos.variante_label || dispos.variante}` : "";
    const nb = rapport.resultats.length;

    if (S.proposition) propo.append(carteProposition(S.proposition));

    // --- tableau à reporter + carte, côte à côte
    let rows = [];
    const carte = carteScene((id) => {
      for (const tr of rows) tr.classList.toggle("sel", id !== null && tr.dataset.ins === id);
    });
    const selectionner = (id) => { if (carte?.has(id)) carte.montrer(id); };
    const table = nb ? tableLogic(rapport, selectionner) : el("div", { class: "empty" }, translate("Sélectionnez les instruments de votre ensemble à l’étape 2 ou ouvrez l’exemple."));
    rows = [...table.querySelectorAll("tbody tr")];

    const copy = el("button", { class: "btn small", type: "button", disabled: !nb }, icon("i-copy", "sm"), translate("Copier"));
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(tsv(rapport)); toast(translate("Panoramiques et largeurs copiés")); }
      catch (e) { toast(translate("Copie impossible : sélectionnez le tableau à la main."), "err"); }
    });
    const badges = Object.entries(rapport.resume).filter(([k, n]) => n > 0 && k !== "NON_VERIFIABLE")
      .map(([k, n]) => {
        const label = k === "ECART_PROFIL" ? fmt.count(n, translate("écart"))
          : k === "ERREUR_DONNEES" ? fmt.count(n, translate("erreur de données"), translate("erreurs de données"))
          : `${n} ${MOTS_VERDICT[k] ?? k}`;
        return badge(label, KIND_VERDICT[k] ?? "");
      });
    const logicCard = card({
      step: 3, title: translate("À reporter dans Logic"), icon: "i-logic", flush: true,
      sub: translate`${nb} piste${nb > 1 ? "s" : ""} · ${dispos?.type_label || dispos?.type || ""}`,
      actions: [...badges, copy],
      body: table,
    });
    const carteCard = card({
      step: 4, title: translate("Carte de la scène"), icon: "i-effectif",
      sub: translate("Le chef est en bas, au centre. Sélectionnez un secteur pour consulter sa fiche."),
      body: carte || el("div", { class: "empty" }, translate("Pas de disposition.")),
    });
    main.append(logicCard, carteCard);

    // --- contrôle des pans déclarés (ouvert seulement s'il y en a)
    const declares = rapport.resultats.filter((e) => e.pan !== null && e.pan !== undefined).length;
    const profil = rapport.profil;
    const kind = { OK: "ok", PROFIL_OK: "ok", PROFIL_INCOMPLET: "warn", ERREUR_PROFIL: "err" }[profil.verdict] || "info";
    const couv = profil.couverture;
    tail.append(advanced(
      declares ? translate`Comparaison des panoramiques saisis (${declares})` : translate("Détail par piste (écarts, largeur, explications)"),
      el("div", { class: "stack" },
        el("div", { class: "checks" },
          checkItem(kind, MOTS_VERDICT[profil.verdict] ?? profil.verdict,
            translate`${fmt.count(profil.nb_cibles, translate("instrument ciblé"), translate("instruments ciblés"))}, tolérance ${profil.tolerance_defaut ?? "—"} pans · ` +
            translate`${fmt.count(couv.pans_proposes, translate("panoramique proposé"), translate("panoramiques proposés"))}, ${fmt.count(couv.hors_profil, translate("piste"))} sans cible, ${fmt.count(couv.sans_pan, translate("panoramique non déclaré"), translate("panoramiques non déclarés"))} (sur ${couv.pistes})`),
          ...profil.messages.map((m) => checkItem("info", m))),
        tableDetail(rapport)),
      declares > 0));
    tail.append(reglages);
    tail.append(advanced(translate("Limites de cet outil"), el("ul", { class: "limits" }, rapport.limites.map((m) => el("li", {}, translate(m))))));

    if (S.secteur && carte?.has(S.secteur)) carte.montrer(S.secteur);   // la sélection survit aux recalculs

    // --- barre du bas
    const dl = (label, format) => {
      const b = el("button", { class: "btn", type: "button" }, icon("i-down", "sm"), label);
      b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          const result = await api(`/api/stagecal/analyse?fmt=${format}`,
            { json: { ...currentPlan(), apercu: true }, raw: true });
          downloadBlob(await result.blob(), `rapport-stage.${format}`);
        } catch (e) { say(e.message, "err"); }
        finally { b.disabled = false; }
      });
      return b;
    };
    const copyOut = el("button", { class: "btn primary", type: "button", disabled: !nb }, icon("i-copy", "sm"), translate("Copier le tableau"));
    copyOut.addEventListener("click", () => copy.click());
    if (!nb) { ctx.output(null); ctx.status(""); return; }
    ctx.output({
      title: translate`Panoramiques · ${fmt.count(nb, translate("piste"))}`,
      sub: titre + (S.proposition?.lignes.length ? translate(" · redistribution à valider") : ""),
      actions: [dl(translate("Texte"), "txt"), dl("CSV", "csv"), dl("JSON", "json"), copyOut],
    });
  }

  ui.renderRapport = render;
  render();
}

// ====================================================================== ÉCRAN DE PLACEMENT

const GUIDE = [
  el("h3", {}, translate("Composer l’effectif")),
  el("p", {}, translate("Choisissez une disposition et sélectionnez les instruments présents. Le plan représente la scène vue du chef. Une section incomplète se resserre autour de son centre.")),
  el("h3", {}, translate("Lire les positions")),
  el("p", {}, translate("La coordonnée horizontale détermine le panoramique proposé. Le centre est noté C, les extrémités L64 et R64. Sélectionnez un instrument sur la carte ou dans le tableau pour voir sa position et sa largeur.")),
  el("h3", {}, translate("Comparer avec votre mix")),
  el("p", {}, translate("Indiquez le panoramique et la largeur déjà utilisés sur la piste. La tolérance permet de repérer les écarts à écouter. Tenez compte de l’image stéréo enregistrée dans votre banque de sons.")),
  el("h3", {}, translate("Modifier la disposition")),
  el("p", {}, translate("Verrouillez les positions à conserver. Après un changement d’effectif, examinez les déplacements proposés avant de les accepter. Vous pouvez aussi les ignorer.")),
  el("h3", {}, translate("Retrouver une scène")),
  el("p", {}, translate("L’application conserve le dernier projet localement. Exportez le projet en JSON pour garder une autre version. Les rapports texte et CSV servent à reporter les valeurs dans votre logiciel de mixage.")),
];

/** Une seule page : effectif à gauche, résultat (tableau + carte) à droite. */
export function mount(root, ctx) {
  const [head, guide] = toolHeader({
    tool: "effectif",
    kicker: translate("Mixage · Stage Calibrator"),
    title: translate("Placement stéréo"),
    lead: translate("Sélectionnez les instruments présents sur scène, puis reportez leurs panoramiques et leurs largeurs dans Logic Pro."),
    input: [translate("Disposition et effectif"), "i-effectif"],
    output: [translate("Panoramique et largeur"), "i-logic"],
    guide: GUIDE,
  });
  const propo = el("div", {}), left = el("div", {}), main = el("div", {}), tail = el("div", {});
  root.append(head, guide, propo, el("div", { class: "onepage" }, left, main), tail);
  mountEffectif(left, ctx);
  mountPanning({ propo, main, tail }, ctx);
  return init();
}
