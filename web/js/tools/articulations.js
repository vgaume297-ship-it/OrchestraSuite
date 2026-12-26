import { translate } from "../i18n.js";
// Articulations : fusion des pistes fragmentées, tri des notes par articulation
// (avec aperçu simulé avant application) ou vérification des noms de pistes.

import {
  advanced, api, badge, busy, card, checkField, checkItem, choiceGroup, clear, dropzone, el, fileLine, fmt,
  icon, notice, segmented, slider, stats, textField, toast, toolHeader, upload,
} from "../ui.js";
import { midiImportMessage } from "../imports.js";

const GUIDE = [
  el("h3", {}, translate("Regrouper les fragments")),
  el("p", {}, translate("Ouvrez le MIDI exporté par votre éditeur de partitions. Si plusieurs pistes portent le même nom, vérifiez qu’elles appartiennent au même pupitre avant de les fusionner. Gardez deux pistes distinctes pour deux parties indépendantes.")),
  el("h3", {}, translate("Trier ou vérifier")),
  el("p", {}, translate("Le tri s’appuie sur la durée des notes, leurs liaisons, leur vélocité et le contexte de la phrase. Contrôlez l’aperçu et les notes signalées, puis choisissez « Appliquer le tri ». Si vos pistes portent déjà le nom des articulations, choisissez la vérification des noms.")),
  el("h3", {}, translate("Utiliser votre banque de sons")),
  el("p", {}, translate("Importez une liste TXT, CSV, RTF ou JSON de noms comme « Violins Legato ». Le tri reprend l’orthographe de la banque. Pour chaque pupitre, vous pouvez fixer un rôle musical et restreindre les articulations admises.")),
  el("h3", {}, translate("Contrôler le résultat")),
  el("p", {}, translate("Les percussions restent sur leurs pistes. L’option de tri forcé concerne les pistes déjà articulées. Écoutez les passages en divisi et les attaques ambiguës. Les notes MIDI seules ne permettent pas d’identifier systématiquement le tenuto ou les harmoniques.")),
  el("h3", {}, translate("Poursuivre le travail")),
  el("p", {}, translate("Téléchargez le fichier trié ou ouvrez-le directement dans Humanizer. Le retour à l’original annule les fusions et le tri du MIDI en cours.")),
];

/** Ordre fixe des articulations : la couleur d'une articulation ne change jamais. */
const ART_ORDER = ["legato", "long", "staccato", "staccatissimo", "pizzicato", "spiccato", "tremolo", "marcato"];
const artColor = (a) => {
  const i = ART_ORDER.indexOf(a);
  return i < 0 ? "var(--line-2)" : `var(--c${i + 1})`;
};
const REVIEW = {
  confiance_sous_seuil: translate("classement peu sûr"), duree_incoherente_dans_accord: translate("durées très différentes dans l'accord"),
  polyphonie_anormale: translate("accord sur un instrument monodique"), note_trop_courte_conservee: translate("note < 5 ms conservée"),
};
const NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
/** Nom de note à la convention Logic (do central 60 = C3). */
const noteName = (p) => `${NOTE_NAMES[p % 12]}${Math.floor(p / 12) - 2}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export function mount(root, ctx) {
  if (!document.querySelector('link[href="/css/tools/articulations.css"]')) {
    document.head.append(el("link", { rel: "stylesheet", href: "/css/tools/articulations.css" }));
  }

  // ---------- État ----------
  let spec = null;
  let file = null;
  const midiPath = (path, revision = file?.revision) => {
    const url = new URL("/api/articulations/" + path, location.origin);
    if (revision) url.searchParams.set("revision", revision);
    return url.pathname + url.search;
  };
  let tracks = [];
  let roles = {};
  let rolesPayload = null;
  let detection = {};       // indice -> {role, source, repartition} : rôles que le tri utiliserait
  let detectionSeq = 0;
  let catalog = null;       // réponse de GET /articulations
  let iaConfig = null;      // config d'instruments issue d'une suggestion IA
  let mergeResult = null;   // dernière fusion (pour le diagnostic)
  let validation = null;    // résultat de /validate
  let validating = false;
  let preview = null;       // modèle d'aperçu (simulation ou tri appliqué)
  let applied = false;      // tri réellement appliqué au fichier de travail
  let previewTab = "inst";
  let uploading = false;
  const selected = new Set();

  // simulation automatique
  let simSeq = 0;
  let simJob = null;
  let simRunning = false;
  let simError = null;
  let simProgress = null;
  // tri réel
  let applyJob = null;
  let applying = false;
  let applyProgress = null;

  const roleLabel = (r) => spec?.roles.find((x) => x.role === r)?.label || r;
  const artName = (a) => (a === "duree_invalide" ? translate("Note trop courte") : a === "non_triee" ? translate("Laissée sur la piste d'origine") : spec?.articulations.find((x) => x.label === a)?.nom || a);
  const llmOn = () => ctx.prefs?.llm?.features?.articulations !== false;
  const trackByIndex = (i) => tracks.find((t) => t.indice === i);

  /** Remplace la liste des pistes : la sélection repart de « toutes » (les indices changent). */
  function setTracks(list) {
    tracks = list || [];
    detection = {};
    selected.clear();
    tracks.forEach((t) => selected.add(t.indice));
  }

  function recommendation() {
    const melodic = tracks.filter((t) => !t.batterie && t.notes > 0);
    const articulated = melodic.filter((t) => t.already_articulated).length;
    return { mode: melodic.length && articulated * 2 >= melodic.length ? "valider" : "dispatcher", articulated, melodic: melodic.length };
  }

  /** Pistes de même nom (fusion proposée). Pistes sans nom : même programme, batterie et canal. */
  function fragments() {
    const groups = new Map();
    for (const t of tracks) {
      const key = t.nom_brut ? `n:${t.nom_brut}` : `p:${t.programme}:${t.batterie}:${t.canal}`;
      if (!groups.has(key)) groups.set(key, { nom: t.nom, n: 0 });
      groups.get(key).n += 1;
    }
    return [...groups.values()].filter((g) => g.n > 1);
  }

  // ---------- En-tête ----------
  const [head, guide] = toolHeader({
    tool: "articulations", kicker: "MIDI · Articulations",
    title: translate("Trier les articulations"),
    lead: translate("Vérifiez les noms de pistes ou répartissez les notes par articulation. Contrôlez l’aperçu avant d’appliquer le tri."),
    input: [translate("MIDI de la partition"), "i-midi"], output: [translate("MIDI trié pour Logic"), "i-midi"], guide: GUIDE,
  });

  // ---------- Carte 1 : fichier + liste d'articulations ----------
  const midiDrop = dropzone({
    title: translate("Déposer le fichier MIDI de la partition"), sub: translate(".mid, .midi ou .smf · 50 Mio maximum"), accept: ".mid,.midi,.smf", multiple: false,
    onFiles: ([f]) => uploadMidi(f),
  });
  ctx.acceptFiles(midiDrop.acceptFiles);
  const importError = el("div", { class: "notice err", role: "alert", hidden: true });
  const midiInput = midiDrop.querySelector('input[type="file"]');
  const fileBox = el("div", { class: "stack" });
  const catDrop = dropzone({
    title: translate("Déposer votre liste d'articulations"), sub: translate("RTF, TXT, CSV ou JSON · facultatif"), accept: ".rtf,.txt,.csv,.json,.text",
    multiple: false, compact: true, onFiles: ([f]) => uploadCatalog(f),
  });
  const catInput = catDrop.querySelector('input[type="file"]');
  const catBox = el("div", { class: "stack" });
  const fileCard = card({ title: translate("Fichier"), step: 1,
    body: el("div", { class: "arti-file-grid" },
      el("div", {}, el("div", { class: "arti-label" }, translate("Fichier MIDI")), fileBox, importError),
      el("div", {}, el("div", { class: "arti-label" }, translate("Liste d'articulations")), catBox)) });

  async function uploadMidi(f) {
    if (uploading || applying) { toast(translate("Patientez jusqu’à la fin de l’opération ou annulez le tri."), "err"); return; }
    if (file?.modifie && !confirm(translate("Remplacer le MIDI en cours ? Les modifications non téléchargées seront perdues."))) return;
    const fd = new FormData();
    fd.append("file", f, f.name);
    uploading = true;
    importError.hidden = true;
    cancelSim();
    renderFileBox();
    renderOutput();
    midiDrop.setBusy(translate("Envoi…"), 0);
    let r;
    try {
      r = await upload("/api/articulations/upload", fd, (p) => midiDrop.setBusy(p < 1 ? translate`Envoi… ${Math.round(p * 100)} %` : translate("Analyse du fichier…"), p < 1 ? p : undefined));
    } catch (e) {
      importError.textContent = midiImportMessage(f.name, e.message, file);
      importError.hidden = false;
    } finally {
      uploading = false;
      midiDrop.setBusy(false);
    }
    if (!r) {
      renderFileBox();
      renderPreview();
      renderOutput();
      startForMode();
      return;
    }
    file = { revision: r.revision, nom: r.nom, global: r.global, modifie: false };
    setTracks(r.pistes);
    iaConfig = null; mergeResult = null; validation = null; preview = null; applied = false; simError = null;
    previewTab = "inst";
    clear(iaBadge); clear(iaOut);
    try { await loadRoles(); } catch (e) { toast(e.message, "err"); }
    choice.set(r.mode_recommande === "valider" ? "validate" : "dispatch");
    renderAll();
    refreshRoles();
    startForMode();
  }

  function renderFileBox() {
    if (!file || uploading) { clear(fileBox, midiDrop); return; }
    const g = file.global || {};
    const meta = [translate`${g.nb_pistes} piste${g.nb_pistes > 1 ? "s" : ""}`, `${g.nb_notes} notes`, fmt.dur(g.duree_s),
      g.tempo_bpm ? `${fmt.num(g.tempo_bpm, g.tempo_bpm % 1 ? 1 : 0)} bpm${g.changements_tempo > 1 ? translate` (${g.changements_tempo} changements)` : ""}` : null,
      g.mesure].filter(Boolean).join(" · ");
    const change = el("button", { class: "link", type: "button", title: translate("Charger un autre fichier MIDI") }, translate("Changer de fichier"));
    change.addEventListener("click", () => {
      if (uploading || applying) { toast(translate("Patientez jusqu’à la fin de l’opération ou annulez le tri."), "err"); return; }
      midiInput.click();
    });
    clear(fileBox,
      fileLine({ name: file.nom, meta, extra: [file.modifie ? badge(applied ? translate("trié") : translate("modifié"), "accent") : null, change] }),
      file.modifie ? el("div", { class: "row" },
        el("a", { class: "btn small", href: midiPath("download"), title: translate("Fichier de travail, après fusion et/ou tri") }, icon("i-down", "sm"), translate("Télécharger le fichier modifié")),
        el("a", { class: "btn small ghost", href: midiPath("download?original=true"), title: translate("Le fichier tel que déposé") }, "Original"),
        revertButton("small ghost")) : null);
  }

  async function uploadCatalog(f) {
    const fd = new FormData();
    fd.append("file", f, f.name);
    catDrop.setBusy(translate("Envoi…"), 0);
    try {
      const r = await upload("/api/articulations/upload-articulations", fd, (p) => catDrop.setBusy(p < 1 ? translate("Envoi…") : translate("Lecture de la liste…"), p < 1 ? p : undefined));
      toast(`${fmt.count(r.nb_noms, translate("nom"))}, ${fmt.count(r.nb_instruments, "instrument")}`);
    } catch (e) { toast(e.message, "err"); return; } finally { catDrop.setBusy(false); }
    await catalogChanged();
  }
  async function catalogChanged() {
    await refreshCatalog();
    await refreshTracks();
    if (!file) return;
    validation = null;
    refreshRoles();
    startForMode();
  }
  async function refreshCatalog() {
    try { catalog = await api("/api/articulations/articulations"); } catch (e) { toast(e.message, "err"); }
    renderCatalog();
    renderChecks();
  }
  function renderCatalog() {
    if (!catalog?.loaded) {
      clear(catBox, catDrop, el("div", { class: "field-help" }, translate("Par défaut, le tri utilise les huit articulations standard. La vérification s’appuie sur le catalogue de démonstration pour big band.")));
      return;
    }
    const remove = el("button", { class: "btn small ghost danger", type: "button" }, translate("Retirer"));
    remove.addEventListener("click", async () => {
      if (!confirm(translate("Retirer la liste d'articulations chargée ?"))) return;
      try { await api("/api/articulations/articulations", { method: "DELETE" }); } catch (e) { toast(e.message, "err"); }
      await catalogChanged();
    });
    const replace = el("button", { class: "link", type: "button" }, translate("Remplacer"));
    replace.addEventListener("click", () => catInput.click());
    clear(catBox,
      fileLine({ name: catalog.nom || translate("Liste chargée"), ic: "i-log",
        meta: `${fmt.count(catalog.noms.length, translate("nom"))} · ${fmt.count(Object.keys(catalog.instruments).length, "instrument")}`, extra: [replace, remove] }),
      el("details", { class: "more" }, el("summary", {}, translate("Voir la liste")),
        el("div", { class: "table-wrap", style: { maxHeight: "260px", marginTop: "8px" } }, el("table", { class: "table" },
          el("tbody", {}, Object.entries(catalog.instruments).map(([inst, arts]) => el("tr", {},
            el("td", { class: "name" }, inst), el("td", { class: "muted" }, arts.length ? arts.join(", ") : translate("aucune articulation")))))))));
  }

  async function refreshTracks() {
    if (!file) return;
    try {
      const r = await api(midiPath("pistes"));
      const keep = r.pistes.length === tracks.length ? new Set(selected) : null; // mêmes pistes : garder la sélection
      setTracks(r.pistes); file.global = r.global; file.revision = r.revision;
      if (keep) { selected.clear(); keep.forEach((i) => selected.add(i)); }
      renderAll();
    } catch (e) { /* aucun fichier chargé */ }
  }

  // ---------- Rôles ----------
  async function loadRoles() {
    rolesPayload = await api("/api/articulations/roles");
    roles = rolesPayload.assigned_roles || {};
    renderProfiles();
  }
  async function setRole(name, role) {
    const r = await api(midiPath("roles"), { json: { roles: { [name]: role } } });
    rolesPayload = r;
    roles = r.assigned_roles || {};
  }
  /** Interroge le serveur : rôles que le tri utiliserait (auto ou manuels), sans rien modifier. */
  async function refreshRoles() {
    if (!file) return;
    const seq = ++detectionSeq;
    try {
      const r = await api(midiPath("roles/detection?force=" + force.get()));
      if (seq !== detectionSeq) return; // une demande plus récente est en cours
      detection = r.pistes || {};
      renderPreview();
    } catch (e) { /* pas de fichier : rien à afficher */ }
  }
  function roleSummary(d) {
    if (!d) return null;
    if (d.source === "manuel") return { text: translate("choisi manuellement"), title: translate("Rôle fixé par vous : la détection automatique n'est pas utilisée pour cette piste.") };
    if (d.role === "auto") return { text: translate("indéterminé : toutes les articulations restent possibles"), title: translate("Aucun rôle net.") };
    const parts = Object.entries(d.repartition || {}).slice(0, 3).map(([r, pct]) => `${roleLabel(r)} ${pct} %`);
    const title = d.source === "ensemble"
      ? translate("Analyse d'ensemble : toutes les pistes sont comparées fenêtre par fenêtre (2 s) ; une seule mélodie et une seule basse à la fois. Pourcentages = part des fenêtres où la piste tient ce rôle. Choisissez un rôle dans la liste pour l'imposer.")
      : translate("Analyse de la piste seule (une autre piste a un rôle manuel, l'analyse d'ensemble n'est donc pas utilisée).");
    return { text: parts.length ? parts.join(" · ") : translate("détecté sur la piste seule"), title };
  }

  // ---------- Carte 2 : diagnostic ----------
  const checksBox = el("div", { class: "checks" });
  const checksCard = card({ title: translate("Diagnostic du MIDI"), step: 2, body: checksBox });

  async function merge() {
    if (!file) throw new Error(translate("Chargez d'abord un fichier MIDI."));
    if (applying || uploading) throw new Error(translate("Une opération est en cours."));
    cancelSim();
    const r = await api(midiPath("merge"), { method: "POST" });
    setTracks(r.pistes);
    file.global = r.global; file.revision = r.revision;
    if (r.fusions.length) file.modifie = true;
    mergeResult = r;
    validation = null;
    if (!applied) preview = null;
    toast(r.fusions.length ? translate`${r.pistes_avant} → ${r.pistes_apres} pistes` : translate("Aucune piste à fusionner : chaque nom est déjà unique."));
    renderAll();
    refreshRoles();
    startForMode();
  }
  const mergeButton = (cls = "btn small") => {
    const b = el("button", { class: cls, type: "button", title: translate("Regroupe les fragments qui portent exactement le même nom. Tempo, CC et noms conservés.") }, translate("Fusionner"));
    b.addEventListener("click", () => busy(b, merge, translate("Fusion…")));
    return b;
  };

  function renderChecks() {
    if (!file) { clear(checksBox, el("div", { class: "muted" }, translate("Après l’import, vérifiez les pistes en double et choisissez entre le tri des notes et la vérification des noms."))); return; }
    const items = [];
    const frag = fragments();
    if (frag.length) {
      const total = frag.reduce((s, g) => s + g.n, 0);
      items.push(checkItem("warn", translate`${total} pistes fragmentées (${frag.length} nom${frag.length > 1 ? "s" : ""} en double)`,
        [frag.slice(0, 6).map((g) => `« ${g.nom} » (${g.n})`).join(", "), frag.length > 6 ? "…" : "", ". ",
          translate("Les fusionner donne un aperçu et un tri par pupitre complet. "), mergeButton("link")], translate("à fusionner")));
    } else if (mergeResult && mergeResult.pistes_avant > mergeResult.pistes_apres) {
      items.push(checkItem("ok", translate("Pistes fragmentées fusionnées"),
        translate`${mergeResult.pistes_avant} → ${mergeResult.pistes_apres} pistes, ${mergeResult.notes_apres} notes conservées.${mergeResult.fusions?.length ? translate` Fusionnées : ${mergeResult.fusions.map((g) => `${g.nom} (${g.fragments})`).join(", ")}.` : ""}`, "fait"));
    } else {
      items.push(checkItem("ok", translate("Aucune piste fragmentée"), translate("Chaque piste porte un nom distinct."), translate("vérifié")));
    }
    const rec = recommendation();
    if (rec.melodic) {
      const names = [...new Set(tracks.filter((t) => !t.batterie && t.notes > 0 && !t.already_articulated).map((t) => t.nom))].slice(0, 3).map((n) => `« ${n} »`);
      if (!rec.articulated) {
        items.push(checkItem("info", translate("Aucune articulation dans les noms"),
          translate`Les ${rec.melodic} pistes mélodiques s'appellent simplement ${names.join(", ")}${rec.melodic > 3 ? "…" : ""} : les notes doivent être triées.`, translate("à trier")));
      } else if (rec.mode === "valider") {
        items.push(checkItem("info", translate`${rec.articulated}/${rec.melodic} pistes déjà nommées par articulation`,
          translate("Le travail semble déjà fait dans Logic : vérifier les noms est plus sûr que de retrier. Ces pistes sont conservées par le tri, sauf option « Forcer »."), translate("à vérifier")));
      } else {
        items.push(checkItem("info", translate`${rec.articulated}/${rec.melodic} pistes déjà nommées par articulation`,
          translate("Elles seront conservées telles quelles ; les autres pistes mélodiques seront triées."), translate("à trier")));
      }
    }
    const perc = tracks.filter((t) => t.batterie && t.notes > 0);
    if (perc.length) {
      items.push(checkItem("ok", translate`${perc.length} percussion${perc.length > 1 ? "s" : ""} conservée${perc.length > 1 ? "s" : ""}`,
        translate`${perc.slice(0, 6).map((t) => t.nom).join(", ")}${perc.length > 6 ? "…" : ""} : jamais triées.`, translate("conservées")));
    }
    const poly = tracks.filter((t) => !t.batterie && t.notes > 0 && !t.already_articulated && !t.dispatch_prevu);
    if (poly.length) {
      items.push(checkItem("ok", translate`${poly.length} autre${poly.length > 1 ? "s" : ""} piste${poly.length > 1 ? "s" : ""} conservée${poly.length > 1 ? "s" : ""}`,
        `${poly.slice(0, 5).map((t) => t.nom).join(", ")}${poly.length > 5 ? "…" : ""} — ${poly[0].raison_conservation || translate("conservée telle quelle")}`, translate("conservées")));
    }
    if (catalog?.loaded) {
      items.push(checkItem("ok", translate("Liste d'articulations chargée"),
        translate`${catalog.nom} : ${fmt.count(catalog.noms.length, translate("nom"))}. Les pistes créées reprennent son orthographe ; un instrument sans articulation détectable dans la liste est conservé.`, translate("chargée")));
    } else {
      const add = el("button", { class: "link", type: "button" }, translate("Ajouter ma liste (RTF, TXT, CSV, JSON)"));
      add.addEventListener("click", () => catInput.click());
      items.push(checkItem("warn", translate("Pas de liste d'articulations"),
        [translate("Sans votre liste, les 8 articulations standard sont créées. "), add], translate("facultatif")));
    }
    const enc = tracks.filter((t) => t.encodage_repare);
    if (enc.length) {
      items.push(checkItem("info", translate`${enc.length} nom${enc.length > 1 ? "s" : ""} à l'encodage réparé`,
        translate`${enc.slice(0, 4).map((t) => translate`${t.nom} (stocké « ${t.nom_brut} »)`).join(", ")}${enc.length > 4 ? "…" : ""}. Accents mal encodés à l'export : l'affichage est corrigé, le fichier garde ses octets d'origine.`, translate("réparé")));
    }
    clear(checksBox, items);
  }

  // ---------- Carte 3 : mode de traitement ----------
  const choiceOptions = () => {
    const rec = file ? recommendation() : null;
    return [
      { value: "dispatch", title: translate("Trier les notes par articulation"), recommended: rec?.mode === "dispatcher",
        text: translate("Répartit les notes sur des pistes distinctes selon leur durée et leurs liaisons. Vérifiez le résultat dans l’aperçu.") },
      { value: "validate", title: translate("Vérifier les noms seulement"), recommended: rec?.mode === "valider",
        text: translate("Compare les noms de pistes au catalogue sans modifier les notes.") },
    ];
  };
  const choice = choiceGroup(choiceOptions(), "dispatch", () => {
    renderChoice();
    renderPreview();
    startForMode();
    renderOutput();
  }, translate("Mode de traitement"));
  const mode = () => choice.get();
  const recLine = el("div", { class: "field-help" });
  const fragNotice = el("div");

  const force = checkField({ label: translate("Forcer les pistes déjà articulées"), help: translate("Retrie aussi les pistes dont le nom porte une articulation (sur leur nom de base). À éviter si vous avez nommé les pistes à la main.") });
  force.input.addEventListener("change", () => { renderOptions(); refreshRoles(); scheduleSim(); });
  const curves = checkField({ label: translate("Courbes de phrase (IA)"), help: translate("L’application du tri peut transmettre les descriptions de phrases au service IA choisi. Les appels OpenRouter peuvent être facturés. L’aperçu reste local et peut classer autrement les notes ambiguës.") });
  curves.input.addEventListener("change", () => renderOptions());
  const iaBadge = el("div");
  const trackTable = el("div");
  const optionsSummary = el("span");
  const optionsBody = el("div", { class: "stack", style: { marginTop: "12px" } });
  const options = el("details", { class: "more arti-options" }, el("summary", {}, optionsSummary), optionsBody);
  const choiceBody = el("div", { class: "stack" });
  const choiceCard = card({ title: translate("Mode de traitement"), step: 3, body: choiceBody });

  function renderChoice() {
    choice.setOptions(choiceOptions());
    if (!file) { clear(recLine); clear(fragNotice); clear(choiceBody, choice); return; }
    const rec = recommendation();
    clear(recLine, !rec.melodic ? null : rec.mode === "valider"
      ? translate`Articulations identifiées dans ${fmt.count(rec.articulated, translate("nom de piste"), translate("noms de pistes"))} sur ${rec.melodic}. Vérifiez les noms avant de trier.`
      : rec.articulated ? translate`Le tri conserve ${fmt.count(rec.articulated, translate("piste déjà nommée"), translate("pistes déjà nommées"))} sur ${rec.melodic} et classe les autres.`
        : translate("Aucune articulation dans les noms de pistes. Utilisez le tri par note."));
    const frag = fragments();
    clear(fragNotice, frag.length ? notice("warn", el("div", { class: "row" },
      el("span", { style: { flex: "1", minWidth: "200px" } }, translate`${fmt.count(frag.length, translate("nom"))} de piste en double : fusionnez d'abord, sinon chaque fragment est traité séparément.`),
      mergeButton("btn small primary"))) : null);
    const body = [fragNotice, choice, recLine];
    if (mode() === "dispatch") {
      renderOptions();
      body.push(iaBadge, options);
    }
    clear(choiceBody, body);
  }

  function renderOptions() {
    const n = tracks.length;
    optionsSummary.textContent = translate`Options du tri · ${fmt.count(selected.size, translate("piste incluse"), translate("pistes incluses"))} sur ${n}${force.get() ? translate(" · forcer") : ""}${llmOn() && curves.get() ? translate(" · courbes IA") : ""}`;
    renderTrackTable();
    clear(optionsBody,
      applied ? notice("info", translate("Le tri est appliqué : revenez à l'original pour le refaire avec d'autres options.")) : null,
      el("div", { class: "grid-2" }, force, llmOn() ? curves : null),
      trackTable);
    [force.input, curves.input].forEach((i) => { i.disabled = applied || applying; });
  }

  function renderTrackTable() {
    if (!tracks.length) { clear(trackTable); return; }
    const lock = applied || applying;
    const rows = tracks.map((t) => {
      const cb = el("input", { type: "checkbox", title: translate("Inclure cette piste dans le tri") });
      cb.checked = selected.has(t.indice);
      cb.disabled = lock;
      cb.setAttribute("aria-label", translate`Inclure ${t.nom}`);
      cb.addEventListener("change", () => {
        cb.checked ? selected.add(t.indice) : selected.delete(t.indice);
        optionsSummary.textContent = translate`Options du tri · ${fmt.count(selected.size, translate("piste incluse"), translate("pistes incluses"))} sur ${tracks.length}`;
        scheduleSim();
      });
      const plan = t.dispatch_prevu
        ? el("span", { title: (t.sorties_prevues || []).join(", ") }, badge(`→ ${fmt.count(t.sorties_prevues?.length || 0, translate("piste"))}`, "accent"))
        : el("span", { title: t.raison_conservation || "" }, badge(translate("conservée")));
      return el("tr", {},
        el("td", { class: "c" }, cb),
        el("td", { class: "num muted" }, t.indice),
        el("td", {}, el("span", { class: "name" }, t.nom),
          t.encodage_repare ? [" ", el("span", { title: translate`Nom stocké : ${t.nom_brut} (accents mal encodés à l'export ; le fichier garde ses octets d'origine)` }, badge(translate("encodage réparé"), "warn"))] : null,
          t.batterie ? [" ", badge("percussion")] : null),
        el("td", {}, t.articulation ? badge(t.articulation, "ok") : el("span", { class: "muted" }, "—")),
        el("td", { class: "r num" }, t.notes),
        el("td", { class: "r num" }, t.pitch_min === null ? "—" : `${t.pitch_min}–${t.pitch_max}`),
        el("td", {}, plan));
    });
    const all = el("button", { class: "btn ghost small", type: "button", disabled: lock }, "Incl.");
    all.addEventListener("click", () => {
      if (selected.size === tracks.length) selected.clear(); else tracks.forEach((x) => selected.add(x.indice));
      renderOptions();
      scheduleSim();
    });
    clear(trackTable, el("div", { class: "field-help" }, translate("Pistes envoyées au tri (toutes par défaut). Une piste décochée est conservée telle quelle. « Prévu » survolé : pistes créées ou raison de la conservation.")),
      el("div", { class: "table-wrap", style: { maxHeight: "360px", marginTop: "6px" } }, el("table", { class: "table" },
        el("thead", {}, el("tr", {},
          el("th", { class: "c", title: translate("Cliquer : tout cocher / tout décocher") }, all), el("th", {}, "#"), el("th", {}, translate("Piste")),
          el("th", { title: translate("Articulation lue dans le nom de piste") }, "Articulation"), el("th", { class: "r" }, "Notes"),
          el("th", { class: "r" }, translate("Hauteurs")), el("th", { title: translate("Ce que ferait le tri avec les options par défaut") }, translate("Prévu")))),
        el("tbody", {}, rows))));
  }

  // ---------- Simulation automatique et tri réel ----------
  function dispatchBody(dry) {
    const body = { dry_run: dry, force_articulated: force.get(), use_curves: !dry && llmOn() && curves.get() };
    if (selected.size < tracks.length) body.pistes = [...selected];
    if (iaConfig) body.config = { instruments: iaConfig };
    return body;
  }
  const canSim = () => !!(spec && file && mode() === "dispatch" && !applied && !applying && !uploading && selected.size);

  async function pollJob(id, onProgress, isStale, every = 600) {
    for (;;) {
      const s = await api(`/api/articulations/dispatch/status/${id}`);
      if (isStale?.()) return null;
      onProgress?.(s.progress || {}, s.status);
      if (["done", "cancelled", "error"].includes(s.status)) return s;
      await sleep(every);
    }
  }

  function cancelSim() {
    clearTimeout(simTimer);
    simSeq++;
    simRunning = false;
    simProgress = null;
    if (simJob) {
      const j = simJob;
      simJob = null;
      api(`/api/articulations/dispatch/cancel/${j}`, { method: "POST" }).catch(() => { /* déjà terminée */ });
    }
  }
  // Bloquer l’application dès le changement, y compris pendant le délai avant calcul.
  let simTimer;
  function scheduleSim() {
    if (!file || applied || applying) return;
    cancelSim();
    preview = null;
    simError = null;
    if (mode() !== "dispatch") return;
    renderPreview();
    renderOutput();
    if (canSim()) simTimer = setTimeout(runSim, 450);
  }

  const canApply = () => canSim() && !simRunning && !simError && !!preview?.dispatched;

  async function runSim() {
    if (!canSim()) return;
    cancelSim();
    const seq = simSeq;
    simRunning = true;
    simError = null;
    renderPreview(); renderOutput();
    try {
      const { job_id } = await api(midiPath("dispatch"), { json: dispatchBody(true) });
      if (seq !== simSeq) { api(`/api/articulations/dispatch/cancel/${job_id}`, { method: "POST" }).catch(() => {}); return; }
      simJob = job_id;
      const s = await pollJob(job_id, (p) => { simProgress = p; renderProgress(); }, () => seq !== simSeq, 350);
      if (!s || seq !== simSeq) return;
      simJob = null;
      if (s.status === "done") {
        const rap = await api(midiPath("rapport"));
        if (seq !== simSeq) return;
        preview = buildPreview(s.result, rap.details || []);
      } else if (s.status === "error") {
        simError = s.error || translate("Échec de la simulation.");
      }
    } catch (e) {
      if (seq === simSeq) simError = e.message;
    } finally {
      if (seq === simSeq) {
        simRunning = false;
        simProgress = null;
        renderPreview(); renderOutput();
      }
    }
  }

  function startForMode() {
    if (!file) return;
    if (mode() === "validate") { if (!validation) runValidate(); return; }
    if (!applied && !preview) scheduleSim();
  }

  async function apply() {
    if (!file) { toast(translate("Chargez d'abord un fichier MIDI."), "err"); return; }
    if (!canApply()) return;
    cancelSim();
    applying = true;
    applyProgress = null;
    renderAll();
    try {
      const { job_id } = await api(midiPath("dispatch"), { json: dispatchBody(false) });
      await followApply(job_id);
    } catch (e) {
      toast(e.message, "err");
      applying = false;
      applyJob = null;
      renderAll();
    }
  }

  /** Suit une tâche de tri réel (aussi après rechargement de la page). */
  async function followApply(jobId) {
    applying = true;
    applyJob = jobId;
    renderAll();
    let s = null;
    try {
      s = await pollJob(jobId, (p) => { applyProgress = p; renderProgress(); renderOutput(); });
    } catch (e) {
      toast(e.message, "err");
    }
    applying = false;
    applyJob = null;
    applyProgress = null;
    if (s?.status === "done") {
      const r = s.result;
      setTracks(r.pistes);
      file.global = r.global; file.revision = r.revision;
      file.modifie = true;
      applied = true;
      validation = null;
      let details = [];
      try { details = (await api(midiPath("rapport"))).details || []; } catch (e) { /* aperçu sans détail */ }
      preview = buildPreview(r, details);
      toast(translate`Tri appliqué : ${r.pistes_avant} → ${r.pistes_apres} pistes`);
      if (r.avertissement_courbes) {
        const counts = r.courbes;
        toast(counts?.phrases && counts.ia < counts.phrases
          ? translate`Courbes IA · ${counts.ia} sur ${counts.phrases}. Les autres phrases utilisent des courbes plates.`
          : translate(r.avertissement_courbes), "warn");
      } else if (r.courbes?.ia) toast(translate`Courbes IA · ${r.courbes.ia}`);
      refreshRoles();
    } else if (s?.status === "cancelled") {
      toast(translate("Tri annulé : fichier inchangé."));
    } else if (s?.status === "error") {
      toast(s.error || translate("Échec du tri."), "err");
    }
    renderAll();
    if (!applied) startForMode();
  }

  async function cancelApply(btn) {
    if (!applyJob) return;
    btn.disabled = true;
    btn.textContent = translate("Annulation…");
    try { await api(`/api/articulations/dispatch/cancel/${applyJob}`, { method: "POST" }); } catch (e) { toast(e.message, "err"); }
  }

  function revertButton(cls = "ghost") {
    const b = el("button", { class: `btn ${cls}`, type: "button", title: translate("Annule fusion et tri : le fichier redevient celui que vous avez déposé") }, translate("Revenir à l'original"));
    b.addEventListener("click", () => revert(b));
    return b;
  }
  async function revert(btn) {
    if (applying) { toast(translate("Un tri est en cours : annulez-le d'abord."), "err"); return; }
    if (!confirm(translate("Annuler fusion et tri et revenir au fichier déposé ?"))) return;
    await busy(btn, async () => {
      cancelSim();
      const r = await api(midiPath("revert"), { method: "POST" });
      setTracks(r.pistes); file.global = r.global; file.revision = r.revision; file.modifie = false;
      applied = false; preview = null; mergeResult = null; validation = null; previewTab = "inst";
      renderAll();
      refreshRoles();
      startForMode();
      toast(translate("Fichier d'origine rétabli."));
    }, translate("Retour…"));
  }

  /** Modèle d'aperçu : journal du tri + rapport note par note agrégé par instrument. */
  function buildPreview(result, details) {
    const byInst = new Map();
    for (const d of details) {
      let g = byInst.get(d.instrument);
      if (!g) byInst.set(d.instrument, g = { arts: {}, outs: {}, roles: {}, n: 0 });
      // articulation de la piste où la note a réellement été rangée (et non le label détecté :
      // avec une liste d'articulations incomplète, une note peut être rangée sur une piste voisine)
      const art = d.articulation_sortie || d.articulation;
      g.arts[art] = (g.arts[art] || 0) + 1;
      g.outs[d.output_track] = (g.outs[d.output_track] || 0) + 1;
      if (d.role) g.roles[d.role] = (g.roles[d.role] || 0) + 1;
      g.n += 1;
    }
    const review = details.filter((d) => d.needs_review);
    const base = {
      dry: !!result?.dry_run, avant: result?.pistes_avant, apres: result?.pistes_apres,
      notes: result?.global?.nb_notes, nbPistes: result?.global?.nb_pistes,
      dispatched: result?.instruments_dispatches, resume: result?.resume || {},
      review: result?.review_items || review.slice(0, 500), reviewTotal: result?.review_total ?? review.length,
    };
    if (result?.log) {
      const insts = [];
      const kept = [];
      result.log.forEach((l, k) => {
        if (l.action !== "dispatchee") { kept.push({ name: l.instrument, raison: l.raison, notes: l.notes }); return; }
        const g = byInst.get(l.instrument) || { arts: {}, outs: {} };
        insts.push({ name: l.instrument, indice: k, notes: l.notes, role: l.role, roleSource: l.role_source, repartition: l.role_repartition || {},
          arts: g.arts, outs: (l.pistes_sortie || []).map((n) => ({ name: n, count: g.outs[n] || 0 })),
          merged: l.fusion_avec_existante || [], short: l.notes_courtes_conservees || 0 });
      });
      return { ...base, insts, kept };
    }
    // reconstruit d'après le seul rapport (session restaurée après un tri appliqué)
    const outNames = new Set(details.map((d) => d.output_track));
    const insts = [...byInst.entries()].map(([name, g]) => ({
      name, indice: null, notes: g.n, role: Object.entries(g.roles).sort((a, b) => b[1] - a[1])[0]?.[0] || null, repartition: {},
      arts: g.arts, outs: Object.entries(g.outs).map(([n, c]) => ({ name: n, count: c })), merged: [], short: 0,
    }));
    const kept = tracks.filter((t) => !outNames.has(t.nom) && (t.notes > 0 || t.nb_cc > 0))
      .map((t) => ({ name: t.nom, raison: t.raison_conservation || translate("Conservée telle quelle."), notes: t.notes }));
    return { ...base, insts, kept, dispatched: insts.length };
  }

  // ---------- Carte 4 : aperçu / vérification ----------
  const previewSub = el("span");
  const tabHost = el("span");
  const previewBody = el("div", { class: "stack" });
  const previewFoot = el("div", { class: "arti-foot" });
  const progressNode = el("div", { class: "arti-progress" });
  const previewCard = card({ title: translate("Aperçu du résultat"), step: 4, sub: previewSub, actions: [tabHost], body: previewBody, foot: previewFoot });

  function renderProgress() {
    if (applying) {
      const p = applyProgress || {};
      clear(progressNode,
        el("div", { class: "row" }, el("span", {}, p.current ? translate`Tri en cours · ${p.current}` : translate("Préparation du tri…")), el("span", { class: "sp" }),
          el("span", { class: "muted num" }, `${p.done || 0}/${p.total || "?"}`)),
        el("div", { class: "progress" }, el("span", { style: { width: `${p.total ? Math.round((p.done / p.total) * 100) : 0}%` } })));
      progressNode.classList.remove("hidden");
    } else if (simRunning) {
      const p = simProgress || {};
      clear(progressNode, el("div", { class: "statusline idle", style: { margin: 0 } }, el("span", { class: "arti-spin" }),
        p.current ? translate`Calcul de l'aperçu · ${p.current} (${p.done || 0}/${p.total || "?"})` : translate("Calcul de l'aperçu…")));
      progressNode.classList.remove("hidden");
    } else {
      progressNode.classList.add("hidden");
    }
  }

  function roleControl(inst) {
    // après un tri appliqué, les indices du journal désignent les pistes d'avant le tri
    const t = applied || inst.indice === null ? null : trackByIndex(inst.indice);
    const det = t ? detection[String(inst.indice)] : null;
    const lock = applied || applying || !t;
    const roleOpts = (spec?.roles || []).map((r) => [r.role, r.label]);
    const detRole = det && det.source !== "manuel" && det.role !== "auto" ? det.role
      : inst.roleSource !== "manuel" && inst.role && inst.role !== "auto" ? inst.role : null;
    const autoLabel = detRole ? `Auto → ${roleLabel(detRole)}` : translate("Auto (analyse)");
    const sel = el("select", { class: "input small", disabled: lock, title: applied ? translate("Revenez à l'original pour changer les rôles.") : translate("Rôle musical : restreint les articulations possibles (Auto = détecté)") },
      roleOpts.map(([v, l]) => el("option", { value: v }, v === "auto" ? autoLabel : l)));
    sel.value = t ? roles[t.base] || roles[t.nom] || "auto" : (inst.role && roleOpts.some(([v]) => v === inst.role) ? inst.role : "auto");
    sel.setAttribute("aria-label", translate`Rôle de ${inst.name}`);
    sel.addEventListener("change", async () => {
      sel.disabled = true;
      try {
        await setRole(t.base || t.nom, sel.value);
        await refreshRoles();
        scheduleSim();
      } catch (e) { toast(e.message, "err"); renderPreview(); }
    });
    const summary = roleSummary(det) || (Object.keys(inst.repartition || {}).length
      ? { text: Object.entries(inst.repartition).slice(0, 3).map(([r, p]) => `${roleLabel(r)} ${p} %`).join(" · "), title: translate("Répartition des rôles au dernier calcul") }
      : applied && inst.role ? { text: translate`rôle dominant : ${roleLabel(inst.role)}`, title: translate("Rôle le plus fréquent des notes de ce pupitre au tri.") } : null);
    return el("div", { class: "role" }, sel, summary ? el("div", { class: "field-help", title: summary.title }, summary.text) : null);
  }

  function instRow(inst) {
    const total = Object.values(inst.arts).reduce((s, n) => s + n, 0);
    const arts = Object.entries(inst.arts).sort((a, b) => {
      const ia = ART_ORDER.indexOf(a[0]); const ib = ART_ORDER.indexOf(b[0]);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    });
    const bar = el("div", { class: "stackbar", role: "img", "aria-label": arts.map(([a, n]) => `${artName(a)} ${n}`).join(", ") },
      arts.map(([a, n]) => el("span", { style: { width: `${(n / (total || 1)) * 100}%`, background: artColor(a) },
        title: translate`${artName(a)} : ${n} note${n > 1 ? "s" : ""} (${Math.round((n / (total || 1)) * 100)} %)` })));
    const extra = [];
    if (inst.merged?.length) extra.push(translate`fusionnée avec ${inst.merged.join(", ")}`);
    if (inst.short) extra.push(translate`${fmt.count(inst.short, 'note', 'notes')} de moins de 5 ms sur la piste d’origine`);
    return el("div", { class: "inst" },
      el("div", {}, el("div", { class: "nm" }, inst.name), el("div", { class: "arti-small muted" }, `${inst.notes} notes`)),
      roleControl(inst),
      total ? bar : el("div", { class: "muted arti-small" }, translate("détail indisponible")),
      el("div", { class: "num muted" }, translate`${inst.outs.length} piste${inst.outs.length > 1 ? "s" : ""}`),
      el("div", { class: "outs" }, inst.outs.map((o) => `${o.name}${o.count ? ` (${o.count})` : ""}`).join(" · "), extra.length ? ` — ${extra.join(" ; ")}` : ""));
  }

  function keptRows(kept) {
    const rows = kept.map((k) => el("div", { class: "inst kept" },
      el("div", {}, el("div", { class: "nm" }, k.name), el("div", { class: "arti-small muted" }, `${k.notes} notes`)),
      el("div", { class: "why" }, k.raison || translate("Conservée telle quelle."))));
    if (kept.length <= 6) return rows;
    return el("details", { class: "more arti-kept" }, el("summary", {}, translate`${kept.length} pistes conservées telles quelles`), el("div", {}, rows));
  }

  function reviewTable() {
    const items = preview?.review || [];
    if (!items.length) return notice("ok", translate("Aucune note à vérifier : chaque note a été classée avec assez de confiance."));
    return el("div", { class: "stack" },
      preview.reviewTotal > items.length ? el("div", { class: "field-help" }, translate`${items.length} premières notes affichées sur ${preview.reviewTotal}.`) : null,
      el("div", { class: "field-help" }, translate("Ces indicateurs n'ont pas modifié le tri : chaque note est rangée sur une piste. Vérifiez-les à l'écoute dans Logic.")),
      el("div", { class: "table-wrap", style: { maxHeight: "420px" } }, el("table", { class: "table" },
        el("thead", {}, el("tr", {}, el("th", {}, "Instrument"), el("th", { class: "r" }, translate("Temps")),
          el("th", { class: "r", title: translate("Numéro MIDI et nom de note (convention Logic : 60 = C3)") }, translate("Hauteur")),
          el("th", {}, "Articulation"), el("th", {}, translate("Piste")), el("th", { class: "r" }, translate("Confiance")), el("th", {}, translate("Motif")))),
        el("tbody", {}, items.slice(0, 500).map((n) => el("tr", {},
          el("td", {}, n.instrument), el("td", { class: "r num" }, `${fmt.num(n.start_s, 2)} s`),
          el("td", { class: "r num" }, `${n.pitch} (${noteName(n.pitch)})`),
          el("td", {}, el("span", { class: "arti-sw", style: { background: artColor(n.articulation) } }), artName(n.articulation)),
          el("td", { class: "muted" }, n.output_track || "—"),
          el("td", { class: "r num" }, fmt.num(n.confidence, 2)),
          el("td", { class: "muted" }, REVIEW[n.review_reason] || n.review_reason || "—")))))));
  }

  function renderValidation() {
    clear(tabHost);
    previewCard.querySelector(".card-title").lastChild.textContent = translate("Vérification des noms");
    if (validating && !validation) { clear(previewSub, translate("comparaison en cours…")); clear(previewBody, el("div", { class: "statusline idle" }, el("span", { class: "arti-spin" }), translate("Comparaison des noms avec la liste…"))); clear(previewFoot); return; }
    const vb = el("button", { class: "btn", type: "button" }, translate("Vérifier à nouveau"));
    vb.addEventListener("click", () => runValidate(vb));
    clear(previewFoot, el("span", { class: "field-help", style: { flex: "1" } }, translate("Le fichier n'est pas modifié. Corrigez les noms dans Logic, puis réexportez.")), vb);
    if (!validation) { clear(previewSub); clear(previewBody, el("div", { class: "muted" }, translate("Lancez la vérification pour comparer chaque nom de piste à votre liste."))); return; }
    const r = validation;
    const label = { exact: [translate("conforme"), "ok"], proche: [translate("à corriger"), "warn"], inconnu: [translate("absent de la liste"), "err"] };
    const issues = r.pistes.filter((p) => p.statut !== "exact");
    clear(previewSub, translate`${r.nb_exact}/${r.nb_pistes} noms conformes`);
    clear(previewBody,
      stats([[translate("Pistes"), r.nb_pistes], [translate("Conformes"), r.nb_exact], [translate("Proches"), r.nb_proche], [translate("Inconnues"), r.nb_inconnu],
        [translate("Liste utilisée"), r.source_catalogue === "fichier" ? translate("votre fichier") : r.source_catalogue === "exemple" ? translate("exemple") : translate("fournie")]]),
      r.source_catalogue === "exemple" ? notice("info", translate("La vérification utilise le catalogue de démonstration pour big band. Importez la liste de vos instruments pour contrôler ce projet.")) : null,
      issues.length ? el("div", { class: "table-wrap" }, el("table", { class: "table" },
        el("thead", {}, el("tr", {}, el("th", {}, "#"), el("th", {}, translate("Piste")), el("th", {}, translate("Statut")), el("th", {}, translate("Suggestion / motif")))),
        el("tbody", {}, issues.map((p) => el("tr", {},
          el("td", { class: "num muted" }, p.indice),
          el("td", {}, el("span", { class: "name" }, p.nom), p.encodage_repare ? [" ", el("span", { title: translate`Nom stocké : ${p.nom_brut}` }, badge(translate("encodage réparé"), "warn"))] : null),
          el("td", {}, badge(...(label[p.statut] || [p.statut, ""]))),
          el("td", {}, p.suggestion ? el("span", {}, "→ ", el("strong", {}, p.suggestion)) : el("span", { class: "muted" }, p.motif || "—")))))))
        : notice("ok", translate("Tous les noms de pistes correspondent exactement à la liste.")));
  }

  async function runValidate(btn) {
    if (!file) return;
    const go = async () => {
      const source = file;
      const revision = source.revision;
      validating = true;
      if (mode() === "validate") renderPreview();
      try {
        const report = await api(midiPath("validate"), { json: {} });
        if (file === source && file.revision === revision) validation = report;
      } finally {
        validating = false;
        renderPreview(); renderOutput();
      }
    };
    if (btn) await busy(btn, go, translate("Vérification…"));
    else { try { await go(); } catch (e) { toast(e.message, "err"); } }
  }

  function renderPreview() {
    renderProgress();
    previewCard.setStep(applied || (mode() === "validate" && validation) ? true : 4);
    if (!file) {
      clear(tabHost); clear(previewSub); clear(previewFoot);
      previewCard.querySelector(".card-title").lastChild.textContent = translate("Aperçu du résultat");
      clear(previewBody, el("div", { class: "muted" }, translate("Chargez un fichier MIDI : l'aperçu du tri s'affiche ici avant toute modification.")));
      return;
    }
    if (mode() === "validate") { renderValidation(); return; }
    previewCard.querySelector(".card-title").lastChild.textContent = translate("Aperçu du résultat");
    const p = preview;
    clear(previewSub, p ? translate`${p.avant} pistes → ${p.apres} pistes · ${p.notes} notes conservées${p.dry ? "" : translate(" · appliqué")}` : "");
    clear(tabHost, p ? segmented([["inst", translate("Par instrument")], ["review", translate`Notes à vérifier (${p.reviewTotal})`]], previewTab, (v) => { previewTab = v; renderPreview(); }) : null);

    const status = applied
      ? el("div", { class: "statusline ok", style: { margin: 0 } }, icon("i-check", "sm"), translate`Tri appliqué au fichier : ${p ? translate`${p.avant} → ${p.apres} pistes` : translate("fichier modifié")}. Téléchargez-le dans la barre du bas.`)
      : p && !simRunning ? el("div", { class: "statusline idle", style: { margin: 0 } }, icon("i-info", "sm"),
        translate("L’aperçu se met à jour à chaque modification. Appliquez le tri pour créer le fichier de sortie.")) : null;
    const body = [progressNode, status];
    if (simError && !simRunning) {
      const retry = el("button", { class: "btn small", type: "button" }, translate("Réessayer"));
      retry.addEventListener("click", () => runSim());
      body.push(notice("err", el("div", { class: "row" }, el("span", { style: { flex: "1" } }, translate`Aperçu impossible : ${simError}`), retry)));
    }
    if (!selected.size && !applied) body.push(notice("warn", translate("Aucune piste incluse : cochez au moins une piste dans « Options du tri ».")));
    if (p) {
      if (previewTab === "review") {
        body.push(reviewTable());
      } else {
        if (!p.insts.length) {
          body.push(notice("info", p.dry
            ? translate("Aucune piste à trier avec ces options : toutes sont conservées (raisons ci-dessous). Pour des pistes déjà nommées par articulation, choisissez plutôt « Vérifier les noms seulement », ou cochez « Forcer » dans les options.")
            : translate("Aucun détail de tri disponible pour ce fichier.")));
        }
        const used = new Set();
        p.insts.forEach((i) => Object.keys(i.arts).forEach((a) => used.add(a)));
        body.push(el("div", { class: "arti-insts" }, p.insts.map(instRow)));
        if (used.size) {
          body.push(el("div", { class: "legend" }, [...used].sort((a, b) => {
            const ia = ART_ORDER.indexOf(a); const ib = ART_ORDER.indexOf(b);
            return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
          }).map((a) => el("span", {}, el("i", { style: { background: artColor(a) } }), `${artName(a)} (${p.resume?.articulations_sortie?.[a] ?? p.insts.reduce((s, i) => s + (i.arts[a] || 0), 0)})`))));
        }
        if (p.kept.length) body.push(el("div", { class: "arti-insts" }, keptRows(p.kept)));
      }
    } else if (!simRunning && !simError && selected.size) {
      body.push(el("div", { class: "muted" }, translate("L'aperçu va être calculé…")));
    }
    clear(previewBody, body);

    // pied : appliquer / annuler / revenir
    if (applying) {
      const cancel = el("button", { class: "btn ghost", type: "button" }, translate("Annuler le tri"));
      cancel.addEventListener("click", () => cancelApply(cancel));
      clear(previewFoot, el("span", { class: "field-help", style: { flex: "1" } }, translate("Tri en cours : le fichier n'est modifié qu'à la fin.")), cancel);
    } else if (applied) {
      clear(previewFoot, el("span", { class: "field-help", style: { flex: "1" } }, translate("Pour changer un rôle ou une option, revenez à l'original puis appliquez à nouveau.")),
        revertButton(), el("a", { class: "btn primary", href: midiPath("download") }, icon("i-down", "sm"), translate("Télécharger le MIDI trié")));
    } else {
      const go = el("button", { class: "btn primary", type: "button", disabled: !canApply(),
        title: translate("Exécute le tri (avec les courbes IA si cochées) et modifie le fichier de travail ; l'original reste disponible.") }, translate("Appliquer le tri"));
      go.addEventListener("click", () => apply());
      clear(previewFoot, el("span", { class: "field-help", style: { flex: "1" } }, p?.dispatched
        ? translate`${fmt.count(p.dispatched, "instrument")} à trier · ${fmt.count(p.apres, translate("piste"))} au total` : translate("Vérifiez l’aperçu avant d’appliquer le tri.")),
      file.modifie ? revertButton() : null, go);
    }
  }

  // ---------- Barre de sortie ----------
  function renderOutput() {
    if (!file) { ctx.output(null); ctx.status(""); return; }
    if (uploading) { ctx.output({ title: translate("Lecture du nouveau MIDI…") }); return; }
    const next = el("button", { class: "next", type: "button" }, translate("Ouvrir dans Humanizer →"));
    next.addEventListener("click", () => busy(next, async () => {
      const current = file;
      const response = await api(midiPath("download"), { raw: true });
      const midi = await response.blob();
      if (file !== current) throw new Error(translate("Le fichier a changé. Relancez le transfert."));
      const name = applied ? `${stem}_articulations.mid` : current.nom;
      ctx.openFiles("humanizer", [new File([midi], name, { type: "audio/midi" })]);
    }, translate("Transfert…")));
    const dlModified = (label) => el("a", { class: "btn", href: midiPath("download") }, icon("i-down", "sm"), label);
    const stem = (file.nom || "fichier.mid").replace(/\.[^.]+$/, "").replace(/_articulations$/i, "");
    if (applying) {
      const p = applyProgress || {};
      ctx.output({ title: translate("Tri en cours…"), sub: p.current ? `${p.current} · ${p.done || 0}/${p.total || "?"}` : translate("Préparation"), actions: [] });
      ctx.status(translate("Tri en cours"));
      return;
    }
    if (applied) {
      const g = file.global || {};
      ctx.output({ title: translate`Prêt : ${g.nb_pistes} pistes, ${g.nb_notes} notes conservées`, sub: `${stem}_articulations.mid`,
        actions: [el("a", { class: "btn primary", href: midiPath("download") }, icon("i-down", "sm"), translate("Télécharger le MIDI trié")), next] });
      ctx.status(fmt.count(g.nb_pistes, translate("piste prête"), translate("pistes prêtes")));
      return;
    }
    if (mode() === "validate") {
      const v = validation;
      const actions = [file.modifie ? dlModified(translate("Télécharger le MIDI fusionné")) : null, next];
      if (!v) { ctx.output({ title: file.nom, sub: validating ? translate("Vérification des noms…") : translate("Vérification des noms"), actions }); ctx.status(translate("Fichier chargé")); return; }
      ctx.output({ title: v.nb_issues ? translate`${fmt.count(v.nb_issues, translate("nom"))} à corriger sur ${v.nb_pistes}` : translate`Les ${v.nb_pistes} noms sont conformes`,
        sub: translate`Comparés à ${v.source_catalogue === "fichier" ? translate("votre liste") : v.source_catalogue === "exemple" ? translate("la liste d'exemple") : translate("la liste fournie")} · fichier non modifié`, actions });
      ctx.status(v.nb_issues ? translate`${fmt.count(v.nb_issues, translate("nom"))} à corriger` : translate("Noms conformes"));
      return;
    }
    const p = preview;
    const go = el("button", { class: "btn primary", type: "button", disabled: !canApply() }, translate("Appliquer le tri"));
    go.addEventListener("click", () => apply());
    ctx.output({
      title: simRunning ? translate("Calcul de l'aperçu…") : p ? translate`Aperçu : ${p.avant} → ${p.apres} pistes` : file.nom,
      sub: file.modifie ? translate("Pistes fusionnées. Appliquez le tri pour créer le MIDI.") : translate("Appliquez le tri pour créer une copie du MIDI."),
      actions: [file.modifie ? dlModified(translate("Télécharger le MIDI fusionné")) : null, go],
    });
    ctx.status(file.modifie ? translate("Fichier fusionné") : translate`Fichier chargé : ${file.global?.nb_pistes ?? tracks.length} pistes`);
  }

  // ---------- Aside : explication + assistant IA ----------
  const definitions = el("div");
  const asideBox = el("aside", { class: "arti-aside" });
  const intention = textField({ label: translate("Intention (facultatif)"), multiline: true, placeholder: translate("ex. quatuor classique, jeu détaché et léger"),
    help: translate("L’assistant reçoit votre intention et le profil des pistes pour proposer des rôles et des seuils. Les appels OpenRouter peuvent être facturés.") });
  const iaBtn = el("button", { class: "btn", type: "button" }, icon("i-spark", "sm"), translate("Proposer des réglages"));
  const iaOut = el("div", { class: "stack" });
  iaBtn.addEventListener("click", () => busy(iaBtn, async () => {
    if (!file) throw new Error(translate("Chargez d'abord un fichier MIDI."));
    clear(iaOut, notice("info", translate("Analyse des profils de pistes en cours…")));
    let r;
    const revision = file?.revision;
    try {
      r = await api(midiPath("ia/profil"), { json: { intention: intention.get() } });
    } catch (e) { clear(iaOut, notice("err", e.message)); return; }
    if (file?.revision !== revision) return;
    clear(iaOut,
      el("div", { class: "row" }, badge(r.source === "ia" ? translate`IA · ${r.modele}` : translate("Heuristique"), r.source === "ia" ? "accent" : "")),
      r.avertissement ? notice("warn", r.avertissement) : null,
      r.corrections?.length ? notice("info", [translate("Valeurs bornées : "), r.corrections.join(" ; ")]) : null,
      el("p", { class: "arti-small" }, r.analyse),
      (r.suggestions || []).map((s) => {
        const applyS = el("button", { class: "btn small primary", type: "button" }, translate("Appliquer"));
        applyS.addEventListener("click", () => busy(applyS, async () => {
          if (file?.revision !== revision) throw new Error(translate("Le document a changé. Relancez l’analyse."));
          if (applied) throw new Error(translate("Revenez au MIDI d’origine pour appliquer une autre suggestion."));
          if (s.roles && Object.keys(s.roles).length) await api(midiPath("roles"), { json: { roles: s.roles } });
          iaConfig = s.instruments || null;
          await loadRoles();
          clear(iaBadge, notice("info", el("div", { class: "row" },
            el("span", { style: { flex: "1" } }, translate`Suggestion « ${s.nom} » utilisée par l'aperçu et le tri.`),
            el("button", { class: "btn small ghost", type: "button", onclick: () => { iaConfig = null; clear(iaBadge); scheduleSim(); } }, translate("Retirer")))));
          toast(translate("Suggestion appliquée"));
          renderChoice();
          await refreshRoles();
          scheduleSim();
        }, "…"));
        return el("div", { class: "arti-sugg" },
          el("div", { class: "row" }, el("b", {}, s.nom), el("span", { class: "sp" }), applyS),
          el("div", { class: "field-help" }, s.description));
      }));
  }, translate("Analyse…")));

  function renderAside() {
    const how = card({ title: translate("Critères de classement"), icon: "i-sliders",
      body: el("div", { class: "arti-how" },
        el("p", {}, el("b", {}, translate("Rôle du pupitre. ")), translate("Le rôle détecté oriente le classement des notes. Vous pouvez le modifier dans l’aperçu.")),
        el("p", {}, el("b", {}, translate("Durée et contexte. ")), translate("Les liaisons favorisent le legato, les notes courtes le staccato et les répétitions rapides le trémolo. Ajustez les seuils dans les réglages fins.")),
        el("p", {}, el("b", {}, translate("Cas ambigus. ")), translate("Consultez « Notes à vérifier ». Le tri affecte chaque note à une seule piste.")),
        el("p", {}, el("b", {}, translate("Pistes préservées. ")), translate("Par défaut, le tri conserve les pistes déjà nommées par articulation ainsi que la batterie, les percussions, le piano, la guitare, la harpe et l’orgue.")),
        el("p", { class: "muted" }, translate("Les données MIDI seules ne permettent pas d’identifier de façon fiable les harmoniques ou le tenuto.")),
        el("details", { class: "more" }, el("summary", {}, translate("Définition des articulations")), definitions)) });
    const ia = llmOn() ? el("details", { class: "card arti-ia" },
      el("summary", { class: "card-head" }, el("div", { class: "card-title" }, icon("i-spark"), translate("Assistant IA")), el("span", { class: "card-sub" }, translate("facultatif · rôles et seuils d'après une intention"))),
      el("div", { class: "card-body stack" }, intention, el("div", {}, iaBtn), iaOut)) : null;
    clear(asideBox, how, ia);
  }

  // ---------- Réglages fins ----------
  const reglagesBox = el("div", { class: "fields" });
  const profilesBox = el("div");
  async function loadReglages() {
    const r = await api("/api/articulations/reglages");
    const prov = { ...r.provenance };
    clear(reglagesBox, spec.reglages.map((p) => {
      const isInt = Number.isInteger(p.step);
      let node;
      node = slider({ label: p.label, help: p.description, min: p.min, max: p.max, step: p.step, value: r.valeurs[p.key], editable: true,
        format: (v) => (isInt ? String(v) : fmt.num(v, 2)) + (prov[p.key] === "reglages" ? " ●" : ""),
        onChange: async (v) => {
          try {
            const res = await api("/api/articulations/reglages", { json: { [p.key]: v } });
            Object.assign(prov, res.provenance || { [p.key]: "reglages" });
            node.set(res.valeurs?.[p.key] ?? v);
            refreshRoles();
            scheduleSim();
          } catch (e) { toast(e.message, "err"); }
        } });
      return node;
    }));
  }
  const resetReglages = el("button", { class: "btn small ghost", type: "button" }, translate("Valeurs par défaut"));
  resetReglages.addEventListener("click", () => busy(resetReglages, async () => {
    await api("/api/articulations/reglages", { method: "DELETE" });
    await loadReglages();
    refreshRoles();
    scheduleSim();
  }));

  function renderProfiles() {
    if (!spec || !rolesPayload) return;
    const r = rolesPayload;
    const labels = spec.articulations.map((a) => a.label);
    const roleList = spec.roles.filter((x) => x.role !== "auto");
    clear(profilesBox, el("div", { class: "table-wrap" }, el("table", { class: "table" },
      el("thead", {}, el("tr", {}, el("th", {}, translate("Rôle")), labels.map((l) => el("th", { class: "c" }, spec.articulations.find((a) => a.label === l).nom)))),
      el("tbody", {}, roleList.map((ro) => el("tr", {},
        el("td", { title: ro.description }, el("span", { class: "name" }, ro.label)),
        labels.map((l) => {
          const cb = el("input", { type: "checkbox" });
          cb.checked = (r.role_profiles?.[ro.role] || []).includes(l);
          cb.setAttribute("aria-label", `${ro.label} : ${l}`);
          cb.addEventListener("change", async () => {
            const cur = new Set(r.role_profiles[ro.role] || []);
            cb.checked ? cur.add(l) : cur.delete(l);
            try {
              const res = await api(midiPath("roles"), { json: { role_profiles: { [ro.role]: [...cur] } } });
              r.role_profiles = res.role_profiles;
              scheduleSim();
            } catch (e) { toast(e.message, "err"); cb.checked = !cb.checked; }
          });
          return el("td", { class: "c" }, cb);
        })))))));
  }

  const adv = advanced(translate("Réglages fins du classement"), el("div", { class: "stack" },
    el("div", { class: "row" }, el("span", { class: "field-help", style: { flex: "1" } }, translate("Seuils de détection, valables pour tous les fichiers. ● = valeur modifiée. L'aperçu se recalcule à chaque changement.")),
      resetReglages, el("button", { class: "btn small ghost", type: "button", onclick: () => ctx.go("settings?section=articulations") }, icon("i-gear", "sm"), translate("Tous les réglages"))),
    reglagesBox,
    el("div", { class: "field-label" }, translate("Articulations autorisées par rôle")),
    el("div", { class: "field-help" }, translate("Quelles articulations une mélodie, un accompagnement, une basse… peuvent recevoir. Survolez un rôle pour sa description.")),
    profilesBox));

  // ---------- Mise en page ----------
  function renderAll() {
    choiceCard.hidden = previewCard.hidden = !file;
    fileCard.setStep(file ? true : 1);
    checksCard.setStep(file ? true : 2);
    renderFileBox();
    renderCatalog();
    renderChecks();
    renderChoice();
    renderPreview();
    renderOutput();
  }

  clear(root, head, guide,
    el("div", { class: "layout" },
      el("div", {}, fileCard, checksCard, choiceCard, previewCard, adv),
      asideBox));
  renderAside();
  renderAll();

  ctx.onPrefs?.(async (section) => {
    if (section === "llm") { renderAside(); renderChoice(); renderOutput(); }
    if (section === "articulations" && spec) {
      try { await Promise.all([loadReglages(), loadRoles()]); } catch (e) { /* hors ligne */ }
      refreshRoles();
      scheduleSim();
    }
  });

  return (async () => {
    try {
      spec = await api("/api/articulations/spec");
      clear(definitions, el("dl", { class: "kv", style: { marginTop: "8px" } }, spec.articulations.map((a) => [el("dt", {}, a.nom), el("dd", {}, a.definition)])));
      await Promise.all([refreshCatalog(), loadReglages(), loadRoles()]);
      const st = await api("/api/articulations/etat");
      if (st.fichier_charge) {
        const p = await api(midiPath("pistes", st.revision));
        file = { revision: p.revision, nom: p.nom, global: p.global, modifie: st.modifie };
        setTracks(p.pistes);
        // état d'après l'historique : tri appliqué, fusion faite (depuis le dernier retour à l'original)
        for (const h of st.historique || []) {
          if (h.operation === "dispatch") applied = true;
          if (h.operation === "retour_original") { applied = false; mergeResult = null; }
          if (h.operation === "fusion" && h.pistes_avant > h.pistes_apres) {
            mergeResult = { pistes_avant: h.pistes_avant, pistes_apres: h.pistes_apres, notes_apres: p.global.nb_notes, fusions: [] };
          }
        }
        applied = applied && st.modifie;
        choice.set(applied ? "dispatch" : p.mode_recommande === "valider" ? "validate" : "dispatch");
        if (applied) {
          const last = [...(st.historique || [])].reverse().find((h) => h.operation === "dispatch") || {};
          try {
            const rap = await api(midiPath("rapport"));
            preview = buildPreview(null, rap.details || []);
            Object.assign(preview, { avant: last.pistes_avant, apres: last.pistes_apres, notes: p.global.nb_notes, nbPistes: p.global.nb_pistes });
          } catch (e) { /* aperçu indisponible */ }
        }
        renderAll();
        refreshRoles();
        // tâches en cours (page rechargée pendant un tri) : reprendre le suivi d'un tri réel
        let resumed = false;
        for (const id of st.jobs_en_cours || []) {
          try {
            const s = await api(`/api/articulations/dispatch/status/${id}`);
            if (!s.dry_run && !resumed) { resumed = true; followApply(id); } else if (s.dry_run) api(`/api/articulations/dispatch/cancel/${id}`, { method: "POST" }).catch(() => {});
          } catch (e) { /* tâche purgée */ }
        }
        if (!resumed) startForMode();
      } else {
        renderAll();
      }
    } catch (e) { toast(e.message, "err"); }
  })();
}
