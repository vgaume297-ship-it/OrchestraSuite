import { translate } from "../i18n.js";
// Réverbération (SendCal) : envoi conseillé vers le bus Aurora pour chaque instrument,
// afin que tout l'orchestre ait le même rapport réverbération/signal (« la même salle »).

import {
  advanced, api, badge, card, checkItem, clear, dropzone, el, filesForm, fmt, focusSection, icon, notice, segmented,
  sheetLabel, switchCtl, toast, toolHeader, upload,
} from "../ui.js";
import { audioImportMessage } from "../imports.js";

const GUIDE = [
  el("h3", {}, translate("Préparer deux exports par piste")),
  el("p", {}, translate("Conservez le même point de départ, la même durée et les mêmes traitements. Désactivez la normalisation et laissez la réverbération décroître jusqu’au silence. Le bus de retour doit fournir uniquement l’effet.")),
  el("h3", {}, translate("Nommer les fichiers")),
  el("p", {}, translate("Exportez « Violons Wet.wav » avec un envoi à 0 dB et « Violons −15 dB.wav » avec l’envoi à −15 dB. Vous pouvez ajuster cette seconde valeur dans le tableau. Un troisième export à un niveau différent permet de vérifier la linéarité de la chaîne.")),
  el("h3", {}, translate("Établir la cible")),
  el("p", {}, translate("Marquez d’une étoile les instruments dont la réverbération vous convient. La cible prend la médiane de leurs rapports de réverbération. Vous pouvez aussi fixer cette valeur en dB. La bande colorée indique l’incertitude estimée.")),
  el("h3", {}, translate("Interpréter les écarts")),
  el("p", {}, translate("Le rapport r correspond à l’envoi à 0 dB. Le rapport ρ inclut l’envoi actuel. Le niveau conseillé est la différence entre la cible et r. Un écart négatif invite à réduire l’envoi. Les valeurs applicables sont limitées à la plage de −30 à 0 dB.")),
  el("h3", {}, translate("Contrôler à l’oreille")),
  el("p", {}, translate("Vérifiez les avertissements de synchronisation, de crête et de fin de piste avant d’appliquer les valeurs dans votre logiciel de mixage. Un compresseur sur le bus ou une modulation aléatoire peut fausser la mesure.")),
];

/** Avertissements des exports → regroupés par nature (carte « À vérifier »). */
const WARN_KINDS = [
  [/^décalage de contrôle/, translate("Les deux exports ne semblent pas démarrer exactement au même point. Réexporter pour confirmer (mesure peu fiable sur les sons graves tenus : guitare, orgue).")],
  [/^pic de/, translate("Crête proche de 0 dBFS : écrêtage possible. Baisser le niveau de la piste avant l'export.")],
  [/^fin de W0/, translate("Queue de réverbération possiblement coupée : exporter avec plus de silence en fin de piste.")],
  [/compressé \(m4a\)/, translate("Fichier m4a : bruit de codage possible. Préférer un export AIFF/WAV 24 bits ou flottant 32 bits.")],
  [/^r .* hors de/, translate("Rapport réverbération/signal inhabituel : vérifier que les deux exports ne diffèrent que par l'envoi.")],
  [/^linéarité/, translate("Le 3ᵉ export ne concorde pas avec les deux autres : vérifier les réglages de la chaîne.")],
  [/^\|s1\|/, translate("Envoi de l'export « − n dB » trop proche de 0 dB : calcul peu précis. Reprendre l'export avec un envoi plus bas (ex. −15 dB).")],
  [/^3ᵉ export ignoré/, translate("3ᵉ export ignoré (durée, format ou envoi incompatible) : le calcul repose sur les deux autres.")],
  [/^appariement approché/, translate("Fichiers associés malgré des noms différents : vérifier que la paire est la bonne.")],
  [/^Export .* ignoré/, translate("Export supplémentaire écarté. Le contrôle utilise un seul niveau d’envoi distinct de la paire.")],
];

let cssLoaded = false;


export function mount(root, ctx) {
  if (!cssLoaded) {
    document.head.append(el("link", { rel: "stylesheet", href: "/css/tools/sendcal.css" }));
    cssLoaded = true;
  }
  let state = null;
  let seq = 0; // ignore les réponses /state arrivées dans le désordre
  const open = new Set();

  // ---------- Réglages : fusion des modifications envoyées coup sur coup ----------
  let cfgTimer;
  let pendingCfg = {};
  let writes = Promise.resolve();
  function saveConfig(patch, delay = 0) {
    Object.assign(pendingCfg, patch); // réglages modifiés coup sur coup : tous envoyés
    clearTimeout(cfgTimer);
    cfgTimer = setTimeout(() => {
      const body = pendingCfg;
      pendingCfg = {};
      writes = writes.then(async () => {
        try { await api("/api/sendcal/config", { json: body }); } catch (e) { toast(e.message, "err"); }
      });
      const current = writes;
      current.then(() => {
        if (current === writes && !Object.keys(pendingCfg).length) safeRefresh();
      });
    }, delay);
  }
  async function safeRefresh() {
    try { await refresh(); } catch (e) { toast(e.message, "err"); }
  }
  const parseDb = (raw) => Number(String(raw).trim().replace(/[−–]/g, "-").replace(",", "."));

  // ---------- En-tête ----------
  const [head, guide] = toolHeader({
    tool: "sendcal",
    kicker: translate("Mixage · Réverbération"),
    title: translate("Régler les envois"),
    lead: translate("Comparez deux exports par piste. Choisissez des instruments de référence pour calculer les niveaux d’envoi vers le bus de réverbération."),
    input: [translate("2 exports par instrument"), "i-wave"],
    output: [translate("Envoi conseillé"), "i-logic"],
    guide: GUIDE,
  });

  // ---------- 1. Exports ----------
  const drop = dropzone({
    title: translate("Déposer les exports"),
    sub: translate("Exemple pour −15 dB · « Flute Wet.wav » et « Flute -15 dB.wav » · AIFF, WAV, FLAC ou M4A"),
    accept: ".aif,.aiff,.wav,.flac,.m4a",
    onFiles: (files) => sendFiles(files),
  });
  ctx.acceptFiles(drop.acceptFiles);
  const notices = el("div", { class: "stack" });
  const filesInfo = el("span", { class: "card-sub" });
  const clearBtn = el("button", { class: "btn small ghost danger", type: "button" }, translate("Retirer les exports"));
  clearBtn.addEventListener("click", async () => {
    if (!confirm(translate("Retirer tous les exports déposés ? La cible, les ancres et les réglages sont conservés."))) return;
    try { await api("/api/sendcal/clear", { method: "POST" }); } catch (e) { toast(e.message, "err"); }
    open.clear();
    safeRefresh();
  });
  const exportsCard = card({
    step: 1, title: "Exports", icon: "i-wave",
    sub: translate("Préparez deux fichiers par instrument, l’un à 0 dB et l’autre au niveau d’envoi actuel."),
    actions: [filesInfo, clearBtn],
    body: el("div", { class: "stack" }, drop, notices),
  });

  async function sendFiles(files, replace = false) {
    if (!replace) {
      const known = new Set((state?.filenames || []).map((name) => name.normalize().toLowerCase()));
      const matching = files.filter((f) => known.has(f.name.normalize().toLowerCase()));
      if (matching.length) {
        if (!confirm(translate("Remplacer les exports déjà présents ?\n") + matching.map((f) => f.name).join("\n"))) return;
        replace = true;
      }
    }
    const MEASURE = translate("Analyse des paires d'exports…");
    drop.setBusy(translate("Envoi…"), 0);
    try {
      const r = await upload("/api/sendcal/upload?replace=" + replace, filesForm(files), (f, sent, total) =>
        drop.setBusy(f < 1 ? translate`Envoi : ${fmt.bytes(sent || 0)} / ${fmt.bytes(total || 0)}` : MEASURE, f < 1 ? f : undefined));
      if (r.rejected?.length) toast(translate`Refusés : ${r.rejected.join(", ")}`, "err");
      drop.setBusy(MEASURE);
      await refresh();
    } catch (e) {
      if (e.status === 409 && !replace) {
        if (confirm(e.message + translate("\nRemplacer ces fichiers ?"))) await sendFiles(files, true);
      } else toast(e.message, "err");
    } finally { drop.setBusy(false); }
  }

  // ---------- 2. La salle ----------
  const room = el("div", { class: "room", role: "img", "aria-label": translate("Réverbération actuelle de chaque instrument par rapport à la cible") });
  const roomHint = el("div", { class: "room-hint" });
  const roomCard = card({
    step: 2, title: translate("Réverbération par instrument"), icon: "i-sendcal",
    sub: translate("Chaque point représente le niveau de réverbération mesuré par rapport au signal direct."),
    body: [room, el("div", { class: "room-legend" },
      el("span", {}, el("i", { class: "anchor" }), translate("instrument de référence (★)")),
      el("span", {}, el("i", { class: "alert" }), translate("envoi à corriger")),
      el("span", {}, el("i"), translate("dans la tolérance")),
      el("span", {}, el("i", { class: "band" }), translate("cible et marge d'incertitude"))), roomHint],
  });

  // ---------- 3. Envois à régler ----------
  const sendList = el("div", { class: "sendlist" });
  const sendsSub = el("span");
  const sendsCard = card({ step: 3, title: translate("Envois à régler"), sub: sendsSub, body: sendList });

  // ---------- Aside : cible ----------
  const followSw = switchCtl(false, (on) => {
    if (on) {
      if (state?.target?.median == null) { followSw.set(false); toast(translate("Aucun instrument de référence (★) : rien à suivre."), "err"); return; }
      saveConfig({ target: null });
    } else if (state?.target?.value != null) {
      saveConfig({ target: state.target.value });
    }
  }, translate("Suivre mes instruments de référence"));
  const followText = el("p");
  const targetSlider = el("input", { type: "range", min: -45, max: 0, step: 0.1, value: -20, disabled: true, "aria-label": translate("Cible ρ (dB)") });
  const targetInput = el("input", { class: "input small num-input", type: "text", placeholder: translate("aucune"), "aria-label": translate("Cible ρ saisie (dB)") });
  const targetValue = el("span", { class: "field-value" }, "—");
  const clearTarget = el("button", { class: "link", type: "button" }, translate("Effacer la cible manuelle"));
  const targetSum = el("div", { class: "target-sum" });

  targetSlider.addEventListener("input", () => {
    const v = Number(targetSlider.value);
    targetValue.textContent = `${fmt.num(v, 1, true)} dB`;
    targetInput.value = fmt.num(v, 1);
    followSw.set(false);
    saveConfig({ target: v }, 120);
  });
  const applyTyped = () => {
    const raw = targetInput.value.trim();
    if (!raw) { if (state?.target_manual != null) saveConfig({ target: null }); return; }
    const v = parseDb(raw);
    if (!Number.isFinite(v)) { toast(translate("Cible invalide (exemple : -20,2)"), "err"); safeRefresh(); return; }
    followSw.set(false);
    saveConfig({ target: v });
  };
  targetInput.addEventListener("keydown", (e) => { if (e.key === "Enter") targetInput.blur(); });
  targetInput.addEventListener("change", applyTyped);
  clearTarget.addEventListener("click", () => saveConfig({ target: null }));

  const threshold = el("input", { class: "input small num-input", type: "text", inputmode: "decimal", style: { width: "80px" }, "aria-label": translate("Seuil d'alerte (dB)") });
  threshold.addEventListener("keydown", (e) => { if (e.key === "Enter") threshold.blur(); });
  threshold.addEventListener("change", () => {
    const v = parseDb(threshold.value);
    if (!Number.isFinite(v) || v < 0) { toast(translate("Seuil invalide (nombre positif, exemple : 3)"), "err"); threshold.value = fmt.num(state?.alert_threshold ?? 3, 1); return; }
    saveConfig({ alert_threshold: v });
  });
  const base = segmented([["energy", translate("Énergie brute")], ["k", translate("Pondérée K")]], "energy", (v) => saveConfig({ base: v }));

  const targetCard = card({
    title: translate("Cible"), icon: "i-star",
    body: el("div", { class: "stack" },
      el("div", { class: "target-follow" }, followSw, el("div", {}, el("b", {}, translate("Suivre mes instruments de référence")), followText)),
      el("div", { class: "field" },
        el("div", { class: "field-top" }, el("span", { class: "field-label" }, translate("Cible ρ (réverbération/signal)")), targetValue),
        el("div", { class: "target-row" }, targetSlider, targetInput, el("span", { class: "muted" }, "dB")),
        el("div", { class: "field-help" }, translate("Déplacer la cible change tous les envois du même nombre de dB. Saisir une valeur fige la cible ; vider la case revient à la médiane des instruments de référence.")),
        clearTarget),
      targetSum,
      advanced(translate("Réglages fins"), el("div", { class: "stack" },
        el("div", { class: "field" },
          el("span", { class: "field-label" }, translate("Seuil d'alerte")),
          el("div", { class: "row" }, threshold, el("span", { class: "muted" }, "dB")),
          el("div", { class: "field-help" }, translate("Au-delà de cet écart entre envoi conseillé et envoi actuel, l'instrument est signalé « à corriger » (par défaut 3 dB)."))),
        el("div", { class: "field" },
          el("span", { class: "field-label" }, translate("Base de calcul de r")),
          base,
          el("div", { class: "field-help" }, translate("Énergie brute (défaut) ou pondération K (BS.1770, proche de la perception). Les deux r restent affichés dans le détail ; seul celui-ci pilote la recommandation."))),
        el("button", { class: "link", type: "button", onclick: () => ctx.go("settings?section=sendcal") }, translate("Tous les réglages →"))))),
  });

  // ---------- Aside : à vérifier ----------
  const checksBox = el("div", { class: "checks" });
  const checksCard = card({ title: translate("À vérifier"), icon: "i-alert", body: checksBox });

  // ---------- Rendu ----------
  async function refresh() {
    const my = ++seq;
    const s = await api("/api/sendcal/state");
    if (my !== seq) return; // une réponse plus récente arrive
    state = s;
    roomCard.hidden = sendsCard.hidden = !pairsOf().length;
    renderExports();
    renderRoom();
    renderSends();
    renderTarget();
    renderChecks();
    renderOutput();
  }

  const pairsOf = () => state?.pairs || [];
  const hasTarget = () => state?.target?.value != null;

  function renderExports() {
    const pairs = pairsOf();
    const nErr = (state.errors || []).length;
    filesInfo.textContent = state.n_files ? `${fmt.count(state.n_files, translate("fichier"))} · ${fmt.count(pairs.length, "instrument")}${nErr ? translate` · ${nErr} en erreur` : ""}` : "";
    clearBtn.classList.toggle("hidden", !state.n_files);
    drop.classList.toggle("compact", !!state.n_files);
    exportsCard.setStep(pairs.length ? true : 1);

    const items = [];
    if (state.unpaired?.length) {
      items.push(notice("warn", [el("strong", {}, translate("Fichiers non appariés. ")),
        translate("Il faut, pour un même instrument, un export « Wet » (envoi 0 dB) et un export « − n dB » : "),
        state.unpaired.join(" · ")]));
    }
    for (const e of state.errors || []) {
      items.push(notice("err", el("div", { class: "row" }, el("span", {}, el("strong", {}, `${e.instrument} — `), audioImportMessage(e.error)),
        el("span", { class: "spacer" }),
        e.s1 !== undefined ? el("span", { class: "row", style: { gap: "6px" } }, el("span", { class: "field-help" }, translate("Envoi de l'export « − n dB » :")),
          s1Input({ name: e.instrument, s1: e.s1, s1_source: e.s1_source }), el("span", { class: "muted" }, "dB")) : null)));
    }
    if (state.anchors_absent?.length) {
      const forget = el("button", { class: "btn small ghost", type: "button" }, translate("Oublier"));
      forget.addEventListener("click", async () => {
        forget.disabled = true;
        for (const a of state.anchors_absent) {
          try { await api("/api/sendcal/anchor", { json: { instrument: a, on: false } }); } catch (e) { toast(e.message, "err"); }
        }
        safeRefresh();
      });
      items.push(notice("info", el("div", { class: "row" },
        el("span", {}, translate`Instruments de référence mémorisés d'une session précédente, absents ici : ${state.anchors_absent.join(", ")}.`),
        el("span", { class: "spacer" }), forget)));
    }
    clear(notices, items);
  }

  /** Échelle verticale de la salle, calculée d'après les données. */
  function roomScale(pairs) {
    const t = state.target || {};
    const rhos = pairs.map((p) => p.rho_used).filter(Number.isFinite);
    const sorted = [...rhos].sort((a, b) => a - b);
    const center = hasTarget() ? t.value : sorted.length ? sorted[Math.floor(sorted.length / 2)] : 0;
    const unc = hasTarget() ? (t.uncertainty || 1) : 0;
    let half = Math.max(6, unc * 2, ...rhos.map((r) => Math.abs(r - center)));
    half = Math.ceil(half * 1.15);
    return { center, unc, half, y: (v) => 50 - ((v - center) / half) * 40 }; // ±40 % autour du centre
  }

  function renderRoom() {
    const pairs = pairsOf().filter((p) => Number.isFinite(p.rho_used));
    roomCard.setStep(hasTarget() ? true : 2);
    const nodes = [el("span", { class: "yax", style: { top: "6px" } }, translate("↑ plus de réverbération")), el("span", { class: "yax", style: { bottom: "6px" } }, translate("↓ plus sec"))];
    if (!pairs.length) {
      nodes.push(el("div", { class: "room-empty" }, pairsOf().length ? translate("Mesures indisponibles.") : translate("Déposez les exports : chaque instrument apparaîtra ici selon sa réverbération actuelle.")));
      clear(room, nodes);
      clear(roomHint);
      return;
    }
    const sc = roomScale(pairs);
    // graduations
    const stepDb = sc.half >= 16 ? 10 : sc.half >= 6 ? 5 : 2;
    for (let v = Math.ceil((sc.center - sc.half) / stepDb) * stepDb; v <= sc.center + sc.half; v += stepDb) {
      const y = sc.y(v);
      if (y < 4 || y > 96) continue;
      nodes.push(el("div", { class: "tick", style: { top: `${y}%` } }, el("span", {}, fmt.num(v, 0, true))));
    }
    if (hasTarget()) {
      const top = sc.y(sc.center + sc.unc), bottom = sc.y(sc.center - sc.unc);
      nodes.push(el("div", { class: "band", style: { top: `${top}%`, height: `${bottom - top}%` } }),
        el("div", { class: "tline", style: { top: `calc(${sc.y(sc.center)}% - 1px)` } }),
        el("div", { class: "tlabel", style: { top: `calc(${sc.y(sc.center)}% - 20px)` } }, translate`cible ${fmt.db(sc.center, 1)} ± ${fmt.num(sc.unc, 1)}`));
    }
    const anchors = new Set(state.anchors || []);
    const n = pairs.length;
    pairs.forEach((p, i) => {
      const x = n === 1 ? 50 : 9 + (i * 76) / (n - 1);
      const isAnchor = anchors.has(p.name);
      const cls = `pt${isAnchor ? " anchor" : p.alerte ? " alert" : ""}${n > 6 && i % 2 ? " up" : ""}`;
      const tip = `${p.name} : ρ ${fmt.db(p.rho_used, 1)}${p.ecart != null ? translate` · écart ${fmt.db(p.ecart)}` : ""}${isAnchor ? translate(" · référence") : ""}`;
      const b = el("button", { type: "button", class: cls, style: { left: `${x}%`, top: `${sc.y(p.rho_used)}%` }, title: tip, "aria-label": tip },
        el("i"), el("span", {}, p.name));
      b.addEventListener("click", () => {
        open.add(p.name);
        renderSends();
        sendList.querySelector(`[data-name="${CSS.escape(p.name)}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
      nodes.push(b);
    });
    clear(room, nodes);
    clear(roomHint, hasTarget()
      ? translate`Bande verte : marge d'incertitude (± ${fmt.num(sc.unc, 1)} dB). ★ = instruments que vous avez validés à l'oreille ; ${state.target.source === "manuel" ? translate("la cible est ici fixée à la main") : translate("la cible est leur médiane")}. Cliquez un point pour voir ses mesures.`
      : translate("Aucune cible pour l'instant : écoutez le mix, repérez les instruments dont la réverbération vous convient et marquez-les d'une étoile (★) dans « Envois à régler ». Leur médiane devient la cible. Vous pouvez aussi saisir une cible dans la colonne de droite."));
  }

  function s1Input(p) {
    const input = el("input", { class: `input small num-input s1-input${p.s1_source === "manuel" ? " manual" : ""}`, type: "text", inputmode: "decimal",
      value: fmt.num(p.s1, 1, true), "aria-label": translate`Envoi actuel de ${p.name} (dB)`,
      title: p.s1_source === "manuel" ? translate("Corrigé à la main (vider pour revenir à la valeur du nom de fichier)") : translate("Lu dans le nom du fichier « − n dB » ; modifiable") });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") input.blur(); });
    input.addEventListener("change", async () => {
      const raw = input.value.trim();
      if (raw !== "" && !Number.isFinite(parseDb(raw))) { toast(translate("Envoi invalide (exemple : -15)"), "err"); input.value = fmt.num(p.s1, 1, true); return; }
      try {
        await api("/api/sendcal/s1", { json: { instrument: p.name, s1: raw === "" ? null : raw } });
        await refresh();
      } catch (e) { toast(e.message, "err"); safeRefresh(); }
    });
    return input;
  }

  function starBtn(p) {
    const on = (state.anchors || []).includes(p.name);
    const b = el("button", { type: "button", class: `star${on ? " on" : ""}`, "aria-pressed": String(on),
      title: on ? translate("Instrument de référence (réverbération validée à l'oreille) — cliquer pour retirer") : translate("Marquer comme instrument de référence : sa réverbération actuelle vous convient"),
      "aria-label": translate`Instrument de référence : ${p.name}` }, icon("i-star"));
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { await api("/api/sendcal/anchor", { json: { instrument: p.name, on: !on } }); } catch (e) { toast(e.message, "err"); }
      safeRefresh();
    });
    return b;
  }

  /** Différence entre la valeur réellement réglable et l'envoi actuel. */
  const moveOf = (p) => {
    const goal = p.send_applicable ?? p.send_reco;
    return goal == null || p.s1 == null ? null : goal - p.s1;
  };

  function actionBadge(p) {
    if (p.send_reco == null) {
      return el("span", { class: "muted", title: p.message || "" },
        hasTarget() ? translate("non calculable") : translate("cible à définir"));
    }
    const d = moveOf(p);
    if (!p.alerte) return badge(translate("dans la tolérance"), "ok");
    if (d == null || Math.abs(d) < 0.05) {
      return badge(p.applicabilite === "PLAFONNÉ" ? translate("au maximum (0 dB)") : translate("au minimum (−30 dB)"), "warn");
    }
    return badge(translate`${d < 0 ? translate("baisser") : translate("monter")} de ${fmt.num(Math.abs(d), 1)} dB`, "warn");
  }

  function recoCell(p) {
    if (p.send_reco == null) return el("span", { class: "big muted" }, "—");
    const out = p.send_applicable != null && Math.abs(p.send_applicable - p.send_reco) > 1e-9;
    if (!out) {
      return el("span", { class: "big reco" }, fmt.db(p.send_reco, 1),
        el("small", {}, `± ${fmt.num(p.uncertainty, 1)} dB`));
    }
    return el("span", { class: "big reco", title: p.message || "" }, fmt.db(p.send_applicable, 1),
      el("small", {}, el("s", {}, fmt.num(p.send_reco, 1, true)), ` ± ${fmt.num(p.uncertainty, 1)} · ${p.applicabilite === "PLAFONNÉ" ? translate("plafonné") : translate("négligeable")}`));
  }

  function renderSends() {
    const pairs = pairsOf();
    const nAlert = pairs.filter((p) => p.alerte).length;
    {
      sendsSub.textContent = !pairs.length ? translate("Les instruments apparaîtront ici.")
        : !hasTarget() ? translate("Marquez d'une étoile (★) les instruments dont la réverbération vous convient.")
          : nAlert ? translate`${fmt.count(nAlert, "instrument")} à corriger sur ${pairs.length}` : translate`Aucun écart au-delà du seuil`;
    }
    sendsCard.setStep(pairs.length && hasTarget() && !nAlert ? true : 3);
    if (!pairs.length) {
      clear(sendList, el("div", { class: "empty" }, translate("Aucune paire d'exports. Déposez les fichiers « Wet » et « − n dB » de chaque instrument.")));
      return;
    }
    const rows = [el("div", { class: "sendhead" }, el("span", {}, "★ Instrument"), el("span", {}, translate("Envoi actuel")), el("span"), el("span", {}, translate("Envoi conseillé")), el("span", {}, "Action"), el("span"))];
    for (const p of pairs) {
      const isOpen = open.has(p.name);
      const toggle = el("button", { class: "btn ghost small", type: "button", "aria-expanded": String(isOpen) }, isOpen ? translate("Masquer") : translate("Détail"));
      toggle.addEventListener("click", () => { isOpen ? open.delete(p.name) : open.add(p.name); renderSends(); });
      rows.push(el("div", { class: `sendrow${p.alerte ? " alert" : ""}`, "data-name": p.name },
        el("div", { class: "nm" }, starBtn(p), el("span", { title: p.name }, p.name)),
        el("div", { class: "cur" }, s1Input(p), el("span", { class: "muted" }, "dB")),
        el("span", { class: "arrow", "aria-hidden": "true" }, "→"),
        recoCell(p),
        el("div", {}, actionBadge(p)),
        toggle));
      if (isOpen) rows.push(el("div", { class: "senddetail" }, details(p)));
    }
    clear(sendList, rows);
  }

  function details(p) {
    const ctrl = [...(p.warnings || [])];
    if (p.linearity) {
      ctrl.push(translate`Linéarité : r(W0/W1) = ${fmt.num(p.r_k, 2, true)} dB, r(W0/W2 à ${fmt.num(p.linearity.s2, 0, true)} dB) = ${fmt.num(p.linearity.r2_k, 2, true)} dB, Δ = ${fmt.num(p.linearity.delta_k, 2, true)} dB ${p.linearity.ok ? translate("(cohérent)") : translate("(incohérent)")}`);
    }
    for (const n of p.notes || []) ctrl.push(n);
    const reco = p.send_reco == null ? (p.message || translate("Cible non définie : pas de recommandation."))
      : translate`${p.applicabilite} : envoi conseillé ${fmt.db(p.send_reco)} ± ${fmt.num(p.uncertainty, 1)} dB`
        + (p.message ? ` — ${p.message}` : "")
        + (p.alerte ? `. ${p.alert_message}` : p.ecart != null ? translate`. Écart ${fmt.db(p.ecart)} dans le seuil : réglage actuel cohérent.` : "");

    return el("div", { class: "grid-2" },
      el("div", { class: "stack" },
        el("dl", { class: "kv" },
          el("dt", {}, translate("r pondéré K")), el("dd", { class: "num" }, fmt.db(p.r_k, 2)),
          el("dt", {}, translate("r brut")), el("dd", { class: "num" }, fmt.db(p.r_energy, 2)),
          el("dt", {}, translate`r utilisé (${p.base_r === "k" ? "K" : translate("brut")})`), el("dd", { class: "num" }, fmt.db(p.r_used, 2)),
          el("dt", {}, translate("ρ actuel")), el("dd", { class: "num" }, fmt.db(p.rho_used, 1)),
          el("dt", {}, translate("Écart")), el("dd", { class: "num" }, p.ecart == null ? "—" : fmt.db(p.ecart)),
          el("dt", {}, translate("W0 (envoi 0 dB)")), el("dd", { class: "mono" }, p.w0),
          el("dt", {}, translate`W1 (envoi ${fmt.num(p.s1, 1, true)} dB)`), el("dd", { class: "mono" }, p.w1),
          p.w2 ? [el("dt", {}, translate`W2 (envoi ${fmt.num(p.s2, 1, true)} dB)`), el("dd", { class: "mono" }, p.w2)] : null,
          el("dt", {}, "Format"), el("dd", {}, `${p.sr} Hz · ${fmt.num(p.duration, 2)} s`),
          el("dt", {}, translate("Crêtes")), el("dd", { class: "num" }, `W0 ${fmt.num(p.peak_w0_db, 1)} dBFS · W1 ${fmt.num(p.peak_w1_db, 1)} dBFS`)),
        notice(p.alerte ? "warn" : "info", reco),
        ctrl.length ? notice("warn", el("ul", {}, ctrl.map((c) => el("li", {}, c)))) : notice("ok", translate("Aucun avertissement sur les exports."))),
      el("div", { class: "stack" },
        el("div", { class: "field-label" }, translate("r par bande d'octave (indicatif, n'entre pas dans le calcul)")),
        octaveChart(p.octaves || []),
        el("div", { class: "field-label" }, translate("Décroissance du retour de réverbération (fenêtres de 0,5 s)")),
        tailChart(p.tail || [])));
  }

  function renderTarget() {
    const t = state.target || {};
    const auto = state.target_manual == null && t.value != null;
    const pairs = pairsOf();
    targetSlider.disabled = t.value == null && state.target_manual == null && !pairs.length;
    if (t.value != null) {
      // élargit le curseur si la cible sort de la plage par défaut
      targetSlider.min = Math.min(-45, Math.floor(t.value));
      targetSlider.max = Math.max(0, Math.ceil(t.value));
      if (document.activeElement !== targetSlider) targetSlider.value = t.value;
      targetValue.textContent = `${fmt.num(t.value, 1, true)} dB`;
    } else targetValue.textContent = "—";
    if (document.activeElement !== targetInput) targetInput.value = t.value != null ? fmt.num(t.value, 2) : "";
    targetInput.style.color = auto ? "var(--accent)" : "";
    followSw.set(auto);
    followSw.disabled = t.median == null && !auto;
    clearTarget.classList.toggle("hidden", state.target_manual == null);
    const anchors = state.anchors || [];
    followText.textContent = anchors.length ? `${anchors.join(", ")} (★).`
      : translate("Aucun instrument de référence : marquez-en d'une étoile dans « Envois à régler ».");
    if (document.activeElement !== threshold) threshold.value = fmt.num(state.alert_threshold, 1);
    base.set(state.base);
    clear(targetSum, !t.n
      ? (t.value != null ? translate("Cible manuelle, sans instrument de référence : incertitude par défaut de ± 1 dB.")
        : translate("Aucune cible : marquez d'une étoile les instruments dont l'envoi a été validé à l'oreille, ou saisissez une cible."))
      : [translate`${t.source === "manuel" ? translate("Cible manuelle") : translate("Médiane des instruments de référence")} · ${fmt.count(t.n, translate("référence"))} · σ = ${fmt.num(t.std, 2)} dB · incertitude `,
        el("strong", {}, `± ${fmt.num(t.uncertainty, 1)} dB`),
        t.source === "manuel" && t.median != null ? translate` · médiane des références : ${fmt.db(t.median, 1)}` : null]);
  }

  function renderChecks() {
    const groups = new Map(); // message → instruments
    const add = (msg, name) => { if (!groups.has(msg)) groups.set(msg, new Set()); groups.get(msg).add(name); };
    for (const p of pairsOf()) {
      for (const w of [...(p.warnings || []), ...(p.notes || [])]) {
        const kind = WARN_KINDS.find(([re]) => re.test(w));
        add(kind ? kind[1] : w, p.name);
      }
    }
    const items = [...groups].map(([msg, names]) => checkItem("warn", [...names].join(", "), msg));
    const nErr = (state.errors || []).length;
    if (nErr) items.unshift(checkItem("err", `${fmt.count(nErr, translate("instrument sans mesure"), translate("instruments sans mesure"))}`, translate("Voir les messages dans la carte « Exports » : corriger l'envoi ou réexporter."), null));
    if (state.unpaired?.length) items.unshift(checkItem("warn", translate`${fmt.count(state.unpaired.length, translate("fichier"))} sans partenaire`, translate("Chaque instrument a besoin d'un export « Wet » et d'un export « − n dB »."), null));
    if (state.base === "k") items.push(checkItem("info", translate("Base pondérée K"), translate("La recommandation suit le r pondéré K (BS.1770) au lieu de l'énergie brute."), null));
    if (!items.length) {
      items.push(pairsOf().length ? checkItem("ok", translate("Rien à signaler"), translate("Les exports passent tous les contrôles de qualité."))
        : checkItem("info", translate("En attente des exports"), translate("Les contrôles de qualité (crêtes, alignement, queue de réverbération) s'afficheront ici.")));
    }
    clear(checksBox, items);
  }

  function copyText() {
    return pairsOf().filter((p) => p.send_reco != null).map((p) => {
      const goal = p.send_applicable ?? p.send_reco;
      const extra = p.send_applicable != null && Math.abs(p.send_applicable - p.send_reco) > 1e-9 ? translate` (conseil ${fmt.db(p.send_reco)}, ${p.applicabilite.toLowerCase()})` : "";
      return `${sheetLabel(p.name)}\t${fmt.db(goal)}${extra}`;
    }).join("\n");
  }

  function renderOutput() {
    const pairs = pairsOf();
    if (!pairs.length) {
      ctx.output(null);
      ctx.status(state.n_files ? translate("Exports à compléter") : "");
      return;
    }
    const csv = el("a", { class: "btn", href: "/api/sendcal/export.csv", download: "" }, icon("i-down"), translate("Exporter CSV"));
    const json = el("a", { class: "btn", href: "/api/sendcal/export.json", download: "" }, "JSON");
    if (!hasTarget()) {
      const choose = el("button", { class: "btn primary", type: "button", onclick: () => focusSection(sendsCard) },
        icon("i-star", "sm"), translate("Choisir les références"));
      ctx.output({ title: fmt.count(pairs.length, translate("instrument mesuré"), translate("instruments mesurés")),
        sub: translate("Marquez d’une étoile les instruments dont l’envoi vous convient."), actions: [csv, json, choose] });
      ctx.status(translate`${fmt.count(pairs.length, translate("instrument mesuré"), translate("instruments mesurés"))}, cible à choisir`);
      return;
    }
    const alerts = pairs.filter((p) => p.alerte);
    const phrase = (p) => {
      const d = moveOf(p);
      if (d == null || Math.abs(d) < 0.05) return `${p.name} : ${p.applicabilite === "PLAFONNÉ" ? translate("envoi au maximum") : translate("envoi au minimum")}`;
      return translate`${p.name} : ${d < 0 ? translate("baisser") : translate("monter")} ${alerts.length === 1 ? translate("l'envoi ") : ""}de ${fmt.num(Math.abs(d), 1)} dB`;
    };
    const shown = alerts.slice(0, 3).map(phrase).join(" · ");
    const title = alerts.length ? shown + (alerts.length > 3 ? ` · +${fmt.count(alerts.length - 3, translate("autre"))}` : "") : translate("Tous les envois respectent le seuil");
    const others = pairs.length - alerts.length;
    const sub = alerts.length
      ? (others ? translate`${fmt.count(others, translate("autre instrument"), translate("autres instruments"))} dans la tolérance` : translate("Tous les envois dépassent le seuil d’écart."))
      : translate`${fmt.count(pairs.length, "instrument")} dans la marge de ± ${fmt.num(state.alert_threshold, 1)} dB autour de la cible ${fmt.db(state.target.value, 1)}`;
    const copy = el("button", { class: "btn primary", type: "button" }, icon("i-copy"), translate("Copier les envois"));
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(copyText()); toast(translate("Envois conseillés copiés")); } catch (e) { toast(translate("Copie impossible : autorisez l'accès au presse-papiers."), "err"); }
    });
    ctx.output({ title, sub, actions: [csv, json, copy] });
    ctx.status(alerts.length ? translate`${fmt.count(alerts.length, translate("envoi"))} à corriger sur ${pairs.length}` : translate`${pairs.length} envois bons`);
  }

  root.append(head, guide,
    el("div", { class: "layout" },
      el("div", {}, exportsCard, roomCard, sendsCard),
      el("aside", {}, targetCard, checksCard)));

  ctx.output(null);
  return safeRefresh();
}

// ---------- Graphiques SVG ----------
const NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs = {}, ...children) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.append(...children.flat());
  return n;
}

function octaveChart(octaves) {
  if (!octaves.length) return el("div", { class: "muted" }, "—");
  const W = 460, row = 20, H = octaves.length * row + 8, mid = 250, scale = 180 / 20;
  const g = octaves.map((o, i) => {
    const y = i * row + 4;
    const v = Number.isFinite(o.r_db) ? Math.max(-20, Math.min(20, o.r_db)) : 0;
    const w = Math.abs(v) * scale;
    const label = o.band >= 1000 ? `${o.band / 1000} kHz` : `${o.band} Hz`;
    return svg("g", {},
      svg("text", { x: 0, y: y + 13 }, label),
      svg("rect", { x: v < 0 ? mid - w : mid, y: y + 3, width: Math.max(w, 1), height: row - 8, rx: 2,
        fill: v < 0 ? "var(--muted)" : "var(--accent)" }),
      svg("text", { x: W, y: y + 13, "text-anchor": "end" }, `${fmt.num(o.r_db, 1, true)} dB`));
  });
  return svg("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": translate("r par bande d'octave") },
    svg("line", { x1: mid, x2: mid, y1: 0, y2: H, class: "axis" }), g);
}

function tailChart(tail) {
  const pts0 = tail.filter((p) => Number.isFinite(p.db));
  if (pts0.length < 2) return el("div", { class: "muted" }, "—");
  const W = 460, H = 130, pad = { l: 34, r: 6, t: 6, b: 18 };
  const dbs = pts0.map((p) => p.db);
  const max = Math.ceil(Math.max(...dbs) / 10) * 10;
  let min = Math.floor(Math.min(...dbs) / 10) * 10;
  if (max - min < 20) min = max - 20;
  const tMax = tail[tail.length - 1].t || 1;
  const x = (t) => pad.l + (t / tMax) * (W - pad.l - pad.r);
  const y = (d) => pad.t + (1 - (d - min) / (max - min)) * (H - pad.t - pad.b);
  const pts = pts0.map((p) => `${x(p.t).toFixed(1)},${y(p.db).toFixed(1)}`).join(" ");
  const ticks = [];
  const stepDb = max - min > 60 ? 20 : 10;
  for (let d = min; d <= max; d += stepDb) {
    ticks.push(svg("line", { x1: pad.l, x2: W - pad.r, y1: y(d), y2: y(d) }),
      svg("text", { x: pad.l - 4, y: y(d) + 3, "text-anchor": "end" }, String(d)));
  }
  return svg("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": translate("Décroissance de la réverbération") },
    svg("g", { class: "grid" }, ticks),
    svg("polyline", { points: pts, fill: "none", stroke: "var(--accent)", "stroke-width": 1.6 }),
    svg("text", { x: pad.l, y: H - 4 }, "0 s"),
    svg("text", { x: W - pad.r, y: H - 4, "text-anchor": "end" }, `${fmt.num(tMax, 1)} s · dBFS`));
}
