import { locale, translate } from "../i18n.js";
// Onglet Réglages : préférences générales, assistant IA, réglages par défaut de
// chaque outil, lancement des tests et journal de l'application.

import {
  api, clear, el, fmt, icon, numberField, prefGroup, prefRow, segmented, slider,
  switchCtl, toast,
} from "../ui.js";

const SECTIONS = [
  ["general", "i-sliders", translate("Général")], ["llm", "i-spark", translate("Assistant IA")], null,
  ["articulations", "i-articulations", "Articulations"], ["humanizer", "i-humanizer", "Humanizer"],
  ["calibration", "i-calibration", translate("Niveaux")], ["sendcal", "i-sendcal", translate("Réverbération")], ["ocr", "i-ocr", translate("OCR de PDF")], null,
  ["tests", "i-check", "Tests"], ["log", "i-log", translate("Journal")], ["about", "i-info", translate("À propos")],
];

const SAVED = () => toast(translate("Réglage enregistré"));

/** En-tête d'une section. */
function head(ic, title, text, actions = []) {
  return el("div", { class: "shead" },
    el("div", {}, el("h2", {}, icon(ic), title), text ? el("p", {}, text) : null),
    el("div", { class: "sact" }, actions));
}

/** Contrôle compact pour une ligne de réglage (curseur + saisie, liste, interrupteur…). */
function rangeCtl({ min, max, step, value, unit = "", digits, onChange }) {
  const d = digits ?? (Number.isInteger(step) ? 0 : String(step).split(".")[1]?.length || 2);
  const s = slider({ label: "", min, max, step, value, editable: true, format: (v) => `${fmt.num(v, d)}${unit ? ` ${unit}` : ""}`, onChange });
  s.querySelector(".field-top").remove(); // la case de saisie affiche déjà la valeur
  s.style.width = "100%";
  return s;
}
function selectCtl(options, value, onChange) {
  const s = el("select", { class: "input", style: { width: "100%" } }, options.map(([v, l]) => el("option", { value: String(v) }, l)));
  s.value = String(value);
  s.addEventListener("change", () => onChange(s.value));
  return s;
}
const fmtDefault = (v) => (v === null || v === undefined || v === "" ? translate("automatique") : typeof v === "boolean" ? (v ? translate("oui") : translate("non"))
  : Array.isArray(v) ? (v.length ? v.join(", ") : translate("aucun")) : typeof v === "number" ? fmt.num(v, Number.isInteger(v) ? 0 : 2) : String(v));

export function mount(root, ctx) {
  const panes = {};
  const navButtons = {};
  const loaders = {};
  let active = null;

  const nav = el("nav", { class: "snav", "aria-label": translate("Sections des réglages") }, el("h1", { class: "snav-title" }, translate("Réglages")),
    SECTIONS.map((s) => {
      if (!s) return el("div", { class: "snav-sep" });
      const b = el("button", { type: "button" }, icon(s[1]), s[2]);
      b.addEventListener("click", () => ctx.go("settings?section=" + s[0]));
      navButtons[s[0]] = b;
      return b;
    }));
  const body = el("div", { style: { minWidth: "0" } });
  clear(root, el("div", { class: "settings" }, nav, body));
  ctx.output(null);

  function show(id) {
    clearTimeout(logTimer);
    clearTimeout(testTimer);
    active = id;
    Object.entries(navButtons).forEach(([k, b]) => {
      b.classList.toggle("on", k === id);
      if (k === id) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
    if (!panes[id]) { panes[id] = el("div"); body.append(panes[id]); }
    Object.entries(panes).forEach(([k, p]) => p.classList.toggle("hidden", k !== id));
    return loaders[id](panes[id]).catch(error => {
      clear(panes[id], el("p", { class: "notice err", role: "alert" }, error.message));
    });
  }

  // ======================================================================= Général
  loaders.general = async (pane) => {
    const g = ctx.prefs.general;
    const D = ctx.defaults.general || {};
    const save = async (patch) => { try { await ctx.savePrefs("general", patch); SAVED(); } catch (e) { toast(e.message, "err"); } };
    let info = {};
    try { info = await api("/api/version"); } catch (e) { /* facultatif */ }
    const theme = segmented([["", translate("Automatique")], ["light", translate("Clair")], ["dark", translate("Sombre")]], g.theme || "", (v) => save({ theme: v }));
    const port = numberField({ label: "", min: 1024, max: 65535, step: 1, value: g.port });
    port.input.addEventListener("change", () => { const v = port.get(); if (v) save({ port: Math.round(v) }); });
    clear(pane,
      head("i-sliders", translate("Général"), translate("Démarrage, stockage local et affichage.")),
      prefGroup("Session", [
        prefRow({ label: translate("Nouvelle session au lancement"), help: translate("Si cette option est activée, le lanceur efface les fichiers de travail à chaque démarrage. Il conserve les préférences, la scène et la bibliothèque de cibles."),
          control: switchCtl(g.fresh_session, (v) => save({ fresh_session: v })), def: fmtDefault(D.fresh_session) }),
        prefRow({ label: translate("Dossier de travail"), help: translate("Fichiers importés, exports, caches et préférences."),
          control: el("div", { class: "row" }, el("code", {}, info.data_dir || "data"),
            el("button", { class: "btn small ghost", type: "button", onclick: () => navigator.clipboard.writeText(info.data_dir || "").then(() => toast(translate("Chemin copié"))) }, icon("i-copy", "sm"))) }),
      ]),
      prefGroup(translate("Serveur local"), [
        prefRow({ label: "Port", help: translate("Port du serveur sur 127.0.0.1. Le changement prend effet au prochain lancement."), control: port.input, def: fmtDefault(D.port) }),
        prefRow({ label: translate("Ouvrir le navigateur au lancement"), help: "", control: switchCtl(g.open_browser, (v) => save({ open_browser: v })), def: fmtDefault(D.open_browser) }),
      ]),
      prefGroup(translate("Affichage"), [
        prefRow({ label: translate("Thème"), help: translate("Le mode automatique suit le thème du système."), control: theme, def: translate("automatique") }),
        prefRow({ label: translate("Séparateur décimal"), help: translate("Affichage des valeurs (−1,46 dB ou −1.46 dB)."),
          control: selectCtl([[",", translate("Virgule (−1,46 dB)")], [".", "Point (−1.46 dB)"]], g.decimal || ",", (v) => save({ decimal: v })), def: translate("virgule") }),
        prefRow({ label: translate("Afficher les guides"), help: translate("Déplier le guide à la première visite de chaque outil."),
          control: switchCtl(g.guides_open, (v) => save({ guides_open: v })), def: fmtDefault(D.guides_open) }),
      ]));
  };

  // ======================================================================= Assistant IA
  loaders.llm = async (pane) => {
    const c = ctx.prefs.llm;
    const D = ctx.defaults.llm || {};
    const save = async (patch) => { try { await ctx.savePrefs("llm", patch); SAVED(); } catch (e) { toast(e.message, "err"); } };
    const remote = c.url.replace(/\/$/, "") === D.url;
    const provider = selectCtl([["remote", "OpenRouter"], ["local", "Ollama"]], remote ? "remote" : "local", async v => {
      if (!remote) {
        try { localStorage.setItem("ollama.local", JSON.stringify({ url: c.url, model: c.model })); }
        catch { /* Stockage facultatif. */ }
      }
      let local = { url: "http://localhost:11434", model: "llama3.2" };
      try {
        const saved = JSON.parse(localStorage.getItem("ollama.local"));
        if (saved?.url && saved.model) local = { url: saved.url, model: saved.model };
      } catch { /* Réglages manuels disponibles. */ }
      await save(v === "remote" ? { url: D.url, model: D.model } : local);
      loaders.llm(pane);
    });
    const key = el("input", { type: "password", class: "input", autocomplete: "off", placeholder: "sk-or-…", "aria-label": translate("Clé OpenRouter") });
    async function updateKey(remove) {
      if (remove && !confirm(translate("Supprimer la clé OpenRouter de ce Mac ?"))) return;
      if (!remove && !key.value.trim()) return toast(translate("Saisissez une clé OpenRouter."), "err");
      try {
        await api("/api/llm/key", { method: translate("PUT"), json: { key: remove ? "" : key.value.trim() } });
        key.value = "";
        toast(remove ? translate("Clé supprimée") : translate("Clé vérifiée et enregistrée"));
        await test();
      } catch (e) { toast(e.message, "err"); }
    }
    const status = el("div", { class: "statusline idle", role: "status" });
    const testBtn = el("button", { class: "btn small", type: "button" }, translate("Tester la connexion"));
    async function test() {
      clear(status, el("span", { class: "spin" }), translate("Test en cours…"));
      status.className = "statusline idle";
      try {
        const r = await api("/api/llm/test", { method: "POST" });
        window.dispatchEvent(new Event("suite:llm"));
        status.className = `statusline ${r.ok && r.model_available ? "ok" : r.ok ? "warn" : "err"}`;
        if (remote) {
          clear(status, el("b", {}, r.ok ? translate("Clé OpenRouter valide") : "OpenRouter"),
            el("span", {}, r.error || r.model + " · " + r.latency_ms + " ms"), el("span", { class: "sp" }), testBtn);
          return;
        }
        clear(status, icon(r.ok ? "i-check" : "i-alert", "sm"),
          el("b", {}, r.ok && r.model_available ? translate("Connecté") : r.ok ? translate("Ollama répond, modèle absent") : translate("Hors ligne")),
          el("span", {}, r.ok ? translate` · Ollama ${r.version || ""} sur ${r.url} · ${r.model_available ? translate`modèle ${r.model} disponible` : translate`« ${r.model} » non installé (ollama pull ${r.model})`} · ${r.latency_ms} ms`
            : translate` · aucune réponse de ${r.url}. Lancez Ollama ou corrigez l'adresse. Les fonctions IA utilisent alors des heuristiques.`),
          el("span", { class: "sp" }), testBtn);
      } catch (e) { status.className = "statusline err"; clear(status, e.message, el("span", { class: "sp" }), testBtn); }
    }
    testBtn.addEventListener("click", test);

    const url = el("input", { class: "input", value: c.url });
    url.addEventListener("change", async () => { await save({ url: url.value.trim() }); test(); loadModels(); });
    const modelBox = el("div", { style: { width: "100%" } });
    async function loadModels() {
      const r = await api("/api/llm/models").catch(() => ({ ok: false, models: [] }));
      if (!r.ok || !r.models.length) {
        const inp = el("input", { class: "input", value: c.model, placeholder: translate("nom du modèle") });
        inp.addEventListener("change", () => save({ model: inp.value.trim() }).then(test));
        clear(modelBox, inp);
        return;
      }
      const names = r.models.map((m) => m.name);
      const opts = r.models.map((m) => [m.name, `${m.name}${m.parameters ? ` — ${m.parameters}` : ""}${m.size_gb ? translate`, ${fmt.num(m.size_gb, 1)} Go` : ""}`]);
      if (!names.includes(ctx.prefs.llm.model)) opts.unshift([ctx.prefs.llm.model, translate`${ctx.prefs.llm.model} (non installé)`]);
      clear(modelBox, selectCtl(opts, ctx.prefs.llm.model, (v) => save({ model: v }).then(test)));
    }
    const feat = (key) => switchCtl(c.features?.[key] !== false, (v) => save({ features: { [key]: v } }));
    const tryText = el("textarea", { class: "input", rows: 2, "aria-label": translate("Demande d’essai") }, translate("Propose un réglage d'humanisation pour une ballade jazz intime."));
    const tryOut = el("pre", { class: "log hidden", style: { margin: "12px 18px 16px" } });
    const tryBtn = el("button", { class: "btn primary", type: "button" }, icon("i-play", "sm"), translate("Envoyer"));
    tryBtn.addEventListener("click", async () => {
      tryBtn.disabled = true;
      tryOut.classList.remove("hidden");
      tryOut.textContent = translate("En attente de la réponse du modèle…");
      try {
        const r = await api("/api/llm/try", { json: { prompt: tryText.value } });
        tryOut.textContent = translate`${r.text}\n\n${r.model} · ${fmt.num(r.seconds, 1)} s · ${r.tokens ?? "?"} jetons`;
      } catch (e) { tryOut.textContent = e.message; }
      tryBtn.disabled = false;
    });

    clear(pane,
      head("i-spark", translate("Assistant IA"), translate("Avec OpenRouter, les demandes IA envoient les consignes et les données musicales analysées au service distant. Les appels peuvent être facturés. Sans clé, les outils locaux restent disponibles.")),
      status,
      prefGroup(translate("Connexion"), [
        prefRow({ label: translate("Service IA"), help: translate("OpenRouter en ligne ou Ollama sur cet ordinateur."), control: provider }),
        remote ? prefRow({ label: translate("Clé OpenRouter"), help: translate("La clé est conservée dans un fichier privé non chiffré du compte utilisateur, en dehors du projet."), control:
          el("div", { class: "row", style: {flexWrap:"wrap"} }, key,
            el("button", {class:"btn small", onclick: () => updateKey(false)}, translate("Enregistrer")),
            el("button", {class:"btn small ghost", onclick: () => updateKey(true)}, translate("Supprimer"))) }) :
        prefRow({ label: translate("Adresse d'Ollama"), help: translate("Adresse sur cet ordinateur."), control: url, def: "http://localhost:11434" }),
        prefRow({ label: translate("Modèle"), help: remote ? "Mistral 5 Nano" : translate("Modèles présents sur cet ordinateur."), control: modelBox, def: D.model }),
        prefRow({ label: translate("Délai maximal"), help: translate("La demande s’arrête à l’expiration de ce délai."),
          control: rangeCtl({ min: 30, max: 1800, step: 30, value: c.timeout, unit: "s", onChange: (v) => save({ timeout: v }) }), def: `${D.timeout} s` }),
      ]),
      prefGroup(translate("Génération"), [
        remote ? null : prefRow({ label: translate("Température"), help: translate("Une valeur basse réduit la variation entre deux réponses."),
          control: rangeCtl({ min: 0, max: 1.5, step: 0.05, value: c.temperature, onChange: (v) => save({ temperature: v }) }), def: fmtDefault(D.temperature) }),
        prefRow({ label: translate("Longueur maximale de réponse"), help: remote ? translate("Le budget inclut le raisonnement de Mistral et sa réponse. Augmentez-le si la réponse est tronquée.") : translate("Une limite trop basse peut interrompre la réponse."),
          control: rangeCtl({ min: 1024, max: 16384, step: 512, value: c.num_predict, onChange: (v) => save({ num_predict: v }) }), def: fmtDefault(D.num_predict) }),
        remote ? null : prefRow({ label: translate("Mode réflexion"), help: translate("Pour les modèles compatibles, augmente le temps de calcul et triple le budget maximal de jetons."),
          control: switchCtl(c.no_think === false, (v) => save({ no_think: !v })), def: D.no_think === false ? translate("activé") : translate("désactivé") }),
      ]),
      prefGroup(translate("Fonctions qui utilisent l'IA"), [
        prefRow({ label: translate("Humanizer — suggestions de réglages"), help: translate("Propose des réglages à partir des caractéristiques du MIDI."), control: feat("humanizer_suggestions") }),
        prefRow({ label: translate("Humanizer — courbes de nuances"), help: translate("Si cette option est désactivée, le calcul se fait localement à partir de la mélodie."), control: feat("humanizer_curves") }),
        prefRow({ label: translate("Articulations — rôles et seuils"), help: translate("L’analyse locale des rôles reste disponible sans IA."), control: feat("articulations") }),
      ]),
      prefGroup(translate("Essai"), [el("div", { class: "row", style: { padding: "14px 18px 0", flexWrap: "nowrap", alignItems: "flex-start" } }, tryText, tryBtn), tryOut]));
    if (remote) {
      const current = await api("/api/llm/status");
      const label = current.checked ? current.ok ? translate("Clé vérifiée") : current.error
        : current.configured ? translate("Clé enregistrée") : translate("Aucune clé enregistrée");
      clear(status, el("b", {}, label), el("span", { class: "sp" }), testBtn);
    } else await test();
    await loadModels();
  };

  // ======================================================================= Humanizer
  loaders.humanizer = async (pane) => {
    let spec;
    try { spec = await api("/api/humanizer/spec"); } catch (e) { clear(pane, el("div", { class: "notice err" }, e.message)); return; }
    const values = () => ({ ...spec.defaults, ...(ctx.prefs.humanizer || {}) });
    const rows = {};
    async function save(key, v) {
      const next = { ...(ctx.prefs.humanizer || {}) };
      if (JSON.stringify(v) === JSON.stringify(spec.defaults[key])) delete next[key]; else next[key] = v;
      try { await ctx.savePrefs("humanizer", next, { replace: true }); rows[key]?.setModified(key in next); SAVED(); } catch (e) { toast(e.message, "err"); }
    }
    function control(p, v) {
      if (p.type === "bool") return switchCtl(v, (x) => save(p.key, x));
      if (p.type === "enum") return selectCtl(p.options.map((o) => [o.value, o.label]), v, (x) => save(p.key, p.options.find((o) => String(o.value) === x)?.value ?? x));
      if (p.type === "list_int") {
        const t = el("input", { class: "input", value: (v || []).join(", "), placeholder: translate("ex. 1, 11") });
        t.addEventListener("change", () => save(p.key, t.value.split(/[\s,;]+/).map(Number).filter((n) => Number.isInteger(n) && n >= 0 && n <= 127)));
        return t;
      }
      if (p.nullable || p.min === null) {
        const n = numberField({ label: "", min: p.min ?? undefined, max: p.max ?? undefined, step: p.step || 1, value: v, placeholder: translate("automatique") });
        n.input.addEventListener("change", () => save(p.key, n.get()));
        return n.input;
      }
      return rangeCtl({ min: p.min, max: p.max, step: p.step || 1, value: v, unit: p.unit && p.unit !== translate("note MIDI") ? p.unit : "", onChange: (x) => save(p.key, x) });
    }
    function render() {
      const v = values();
      const groups = spec.groups.map((g) => prefGroup(g.label, spec.params.filter((p) => p.group === g.id).map((p) => {
        const row = prefRow({ label: p.label + (p.scope === "global" ? translate(" (fichier)") : ""), help: p.help, control: control(p, v[p.key]),
          def: fmtDefault(spec.defaults[p.key]), modified: p.key in (ctx.prefs.humanizer || {}) });
        rows[p.key] = row;
        return row;
      })));
      const reset = el("button", { class: "btn ghost", type: "button" }, translate("Valeurs par défaut"));
      reset.addEventListener("click", async () => {
        if (!confirm(translate("Revenir aux valeurs du moteur pour tous les paramètres du Humanizer ?"))) return;
        await ctx.resetPrefs("humanizer"); render(); toast(translate("Valeurs par défaut rétablies"));
      });
      clear(pane, head("i-humanizer", "Humanizer", translate`Valeurs de départ des ${spec.params.length} paramètres (caractère « Naturel »). Les caractères, familles et réglages par piste de la page Humanizer s'appliquent par-dessus. ● = valeur modifiée.`, [reset]), groups);
    }
    render();
  };

  // ======================================================================= Articulations
  loaders.articulations = async (pane) => {
    let spec, reg, roles;
    try {
      [spec, reg, roles] = await Promise.all([api("/api/articulations/spec"), api("/api/articulations/reglages"), api("/api/articulations/roles")]);
    } catch (e) { clear(pane, el("div", { class: "notice err" }, e.message)); return; }
    const rows = {};
    const thresholds = spec.reglages.map((p) => {
      const isInt = Number.isInteger(p.step);
      const row = prefRow({ label: p.label, help: p.description, def: fmtDefault(p.default), modified: reg.provenance[p.key] === "reglages",
        control: rangeCtl({ min: p.min, max: p.max, step: p.step, value: reg.valeurs[p.key], digits: isInt ? 0 : 2, onChange: async (v) => {
          try {
            const r = await api("/api/articulations/reglages", { json: { [p.key]: v } });
            row.setModified(r.provenance[p.key] === "reglages");
            SAVED();
          } catch (e) { toast(e.message, "err"); }
        } }) });
      rows[p.key] = row;
      return row;
    });
    const labels = spec.articulations;
    const grid = el("table", { class: "rgrid" },
      el("tr", {}, el("th"), labels.map((a) => el("th", {}, a.nom))),
      spec.roles.filter((r) => r.role !== "auto").map((ro) => el("tr", {},
        el("td", { title: ro.description }, el("b", {}, ro.label)),
        labels.map((a) => {
          const cb = el("input", { type: "checkbox", "aria-label": `${ro.label} : ${a.nom}` });
          cb.checked = (roles.role_profiles[ro.role] || []).includes(a.label);
          cb.addEventListener("change", async () => {
            const cur = new Set(roles.role_profiles[ro.role] || []);
            cb.checked ? cur.add(a.label) : cur.delete(a.label);
            try {
              roles = await api("/api/articulations/roles", { json: { role_profiles: { [ro.role]: [...cur] } } });
              SAVED();
            } catch (e) { toast(e.message, "err"); cb.checked = !cb.checked; }
          });
          return el("td", {}, cb);
        }))));
    const reset = el("button", { class: "btn ghost", type: "button" }, translate("Valeurs par défaut"));
    reset.addEventListener("click", async () => {
      if (!confirm(translate("Revenir aux seuils et aux articulations par rôle d'origine ?"))) return;
      await api("/api/articulations/reglages", { method: "DELETE" });
      await api("/api/articulations/roles/profiles", { method: "DELETE" });
      loaders.articulations(pane);
      toast(translate("Valeurs par défaut rétablies"));
    });
    clear(pane,
      head("i-articulations", "Articulations", translate("Seuils de détection utilisés pour classer chaque note, et articulations autorisées selon le rôle musical de la piste. Conservés d'une session à l'autre. ● = valeur modifiée."), [reset]),
      prefGroup(translate("Seuils de détection"), thresholds.slice(0, 12)),
      prefGroup(translate("Contrôle et phrases"), thresholds.slice(12)),
      prefGroup(translate("Articulations autorisées par rôle"), [grid], translate("Une articulation détectée hors du vocabulaire du rôle est remplacée par l'articulation la plus probable de ce rôle.")),
      prefGroup(translate("Définitions (lecture seule)"), labels.map((a) => prefRow({ label: a.nom, help: a.definition, control: el("span") }))));
  };

  // ======================================================================= Niveaux
  loaders.calibration = async (pane) => {
    let spec;
    try { spec = await api("/api/calibration/spec"); } catch (e) { clear(pane, el("div", { class: "notice err" }, e.message)); return; }
    const saved = () => ctx.prefs.calibration || {};
    const rows = {};
    async function save(key, v) {
      const p = spec.parameters.find((x) => x.key === key);
      const next = { ...saved() };
      if (v === p.default) delete next[key]; else next[key] = v;
      try {
        await ctx.savePrefs("calibration", next, { replace: true });
        rows[key]?.setModified(key in next);
        await api("/api/calibration/settings", { json: { [key]: v } }).catch(() => null); // appliqué aussi à la session en cours
        SAVED();
      } catch (e) { toast(e.message, "err"); }
    }
    function control(p) {
      const v = saved()[p.key] ?? p.default;
      if (p.type === "boolean") return switchCtl(v, (x) => save(p.key, x));
      if (p.type === "enum") return selectCtl(p.choices.map((c) => [c.value, c.label]), v, (x) => save(p.key, x));
      return rangeCtl({ min: p.min, max: p.max, step: p.step, value: v, unit: p.unit || "", onChange: (x) => save(p.key, x) });
    }
    const row = (key) => {
      const p = spec.parameters.find((x) => x.key === key);
      if (!p) return null;
      if (p.type === "file_id") return prefRow({ label: p.label, help: translate("Choisi pour chaque lot dans la page Niveaux : par défaut l'articulation tenue (« Long », « Sustain »), sinon le premier fichier."), control: el("span", { class: "muted" }, translate("par lot")) });
      const r = prefRow({ label: p.label, help: p.help, control: control(p), def: fmtDefault(p.default), modified: key in saved() });
      rows[key] = r;
      return r;
    };
    const w = spec.weights || {};
    const reset = el("button", { class: "btn ghost", type: "button" }, translate("Valeurs par défaut"));
    reset.addEventListener("click", async () => {
      if (!confirm(translate("Revenir aux réglages d'origine des Niveaux ?"))) return;
      await ctx.resetPrefs("calibration");
      await api("/api/calibration/settings", { json: Object.fromEntries(spec.parameters.filter((p) => p.type !== "file_id").map((p) => [p.key, p.default])) }).catch(() => null);
      loaders.calibration(pane);
      toast(translate("Valeurs par défaut rétablies"));
    });
    clear(pane,
      head("i-calibration", translate("Niveaux"), translate("Mesure LUFS (EBU R128), équilibre orchestral et protection contre l'écrêtage. Valeurs utilisées pour chaque nouvelle session. ● = valeur modifiée."), [reset]),
      prefGroup(translate("Étape 1 — alignement du niveau perçu"), ["mode", "reference", "fixed_lufs", "skip_ms"].map(row)),
      prefGroup(translate("Étape 2 — équilibre orchestral (Korsakov)"), ["step2", "table", "lam", "lam_estimate", "max_target_drop"].map(row)),
      prefGroup(translate("Sortie"), [row("true_peak_limit"),
        prefRow({ label: translate("Format des fichiers calibrés"), help: translate("Même format et même résolution que la source ; les MP3 sont écrits en WAV 24 bits ; les marqueurs AIFF (MARK, INST…) sont recopiés."), control: el("span", { class: "muted" }, translate("automatique")) })]),
      prefGroup(translate("Table de poids"), [prefRow({ label: "weights.json", help: translate`${(w.forte || []).length} poids Korsakov chiffrés et ${(w.special || []).length} cas estimés, chacun avec sa source. ${w.meta?.regle_de_base || ""}`,
        control: el("button", { class: "btn small", type: "button", onclick: () => ctx.go("calibration") }, translate("Consulter dans Niveaux")) })]));
  };

  // ======================================================================= Réverbération
  loaders.sendcal = async (pane) => {
    let st;
    try { st = await api("/api/sendcal/state"); } catch (e) { clear(pane, el("div", { class: "notice err" }, e.message)); return; }
    const save = async (patch) => {
      try { await api("/api/sendcal/config", { json: patch }); SAVED(); } catch (e) { toast(e.message, "err"); loaders.sendcal(pane); }
    };
    const targetInput = el("input", { class: "input num-input", style: { width: "120px" }, value: st.target_manual ?? "", placeholder: translate("médiane des ancres") });
    targetInput.addEventListener("change", () => save({ target: targetInput.value.trim() === "" ? null : targetInput.value }));
    const fixed = (label, help, value) => prefRow({ label, help, control: el("span", { class: "num" }, value) });
    clear(pane,
      head("i-sendcal", translate("Réverbération"), translate("Calcul du rapport réverbération/signal et règles de recommandation des envois. Mémorisés d'une session à l'autre.")),
      prefGroup(translate("Cible"), [
        prefRow({ label: translate("Cible ρ"), help: translate("Vide : médiane des instruments de référence (★). Une valeur fixe décale tous les envois conseillés du même nombre de dB."), control: el("div", { class: "row", style: { justifyContent: "flex-end" } }, targetInput, el("span", { class: "muted" }, "dB")) }),
        fixed(translate("Incertitude minimale"), translate("Plancher de la marge affichée autour de chaque envoi conseillé (écart-type des ancres sinon)."), translate("1,0 dB")),
      ]),
      prefGroup(translate("Recommandations"), [
        prefRow({ label: translate("Seuil d'alerte"), help: translate("Écart entre envoi conseillé et envoi actuel au-delà duquel la piste est « à corriger »."),
          control: rangeCtl({ min: 0.5, max: 10, step: 0.5, value: st.alert_threshold, unit: "dB", onChange: (v) => save({ alert_threshold: v }) }), def: "3 dB" }),
        prefRow({ label: translate("Base de calcul de r"), help: translate("Énergie brute, ou pondération K (BS.1770, plus proche de la perception). Les deux restent affichées."),
          control: segmented([["energy", translate("Énergie brute")], ["k", translate("Pondérée K")]], st.base, (v) => save({ base: v })), def: translate("énergie brute") }),
        fixed(translate("Plage d'envoi applicable"), translate("Au-delà de 0 dB : plafonné ; en dessous de −30 dB : réverbération négligeable."), "−30 … 0 dB"),
      ]),
      prefGroup(translate("Contrôles des exports (valeurs fixes)"), [
        fixed(translate("Fin de piste silencieuse"), translate("Alerte si la dernière demi-seconde dépasse ce niveau (queue de réverbération coupée)."), "−80 dBFS"),
        fixed(translate("Décalage entre exports"), translate("Corrélation croisée sur ±0,1 s pour repérer deux exports qui ne démarrent pas au même point."), translate("activé")),
        fixed(translate("Écart de linéarité toléré"), translate("Avec un 3ᵉ export, écart maximal admis entre les deux mesures de r."), translate("1,0 dB")),
      ]));
  };

  // ======================================================================= OCR
  loaders.ocr = async (pane) => {
    const o = ctx.prefs.ocr;
    const D = ctx.defaults.ocr || {};
    const save = async (patch) => { try { await ctx.savePrefs("ocr", patch); SAVED(); } catch (e) { toast(e.message, "err"); } };
    let status = { available: false, languages: [] };
    try { status = await api("/api/ocr/status"); } catch (e) { /* OCR indisponible */ }
    let names;
    try { names = new Intl.DisplayNames([locale], { type: "language" }); } catch (e) { names = null; }
    const label = (c) => { try { const n = names?.of(c); return n ? n[0].toUpperCase() + n.slice(1) : c; } catch (e) { return c; } };
    const chosen = new Set(o.langs || []);
    const langBox = el("div", { class: "lang", style: { justifyContent: "flex-end" } });
    const renderLangs = () => clear(langBox, status.languages.slice().sort((a, b) => label(a).localeCompare(label(b), locale)).map((c) => {
      const b = el("button", { type: "button", class: chosen.has(c) ? "on" : "", title: c }, label(c));
      b.addEventListener("click", () => { chosen.has(c) ? chosen.delete(c) : chosen.add(c); renderLangs(); save({ langs: [...chosen] }); });
      return b;
    }));
    renderLangs();
    clear(pane,
      head("i-ocr", translate("OCR de PDF"), translate("Valeurs proposées à chaque nouveau document.")),
      status.available ? null : el("div", { class: "notice warn", style: { marginBottom: "14px" } }, status.reason || translate("Moteur OCR indisponible sur ce système.")),
      prefGroup(translate("Reconnaissance"), [
        prefRow({ label: translate("Langues par défaut"), help: translate("Plus la liste est courte et juste, plus la reconnaissance est fiable."), control: langBox }),
        prefRow({ label: translate("Résolution de rendu"), help: translate("Image envoyée au moteur Vision de macOS."),
          control: selectCtl([[200, translate("200 DPI — rapide")], [300, translate("300 DPI — recommandé")], [400, translate("400 DPI — petits caractères")]], o.dpi, (v) => save({ dpi: Number(v) })), def: `${D.dpi} DPI` }),
      ]),
      prefGroup(translate("Préparation des pages"), [
        prefRow({ label: translate("Redresser les pages"), help: translate("Corrige une inclinaison jusqu'à ±8°."), control: switchCtl(o.deskew, (v) => save({ deskew: v })), def: fmtDefault(D.deskew) }),
        prefRow({ label: translate("Nettoyer"), help: translate("Filtre les taches et la poussière."), control: switchCtl(o.clean, (v) => save({ clean: v })), def: fmtDefault(D.clean) }),
        prefRow({ label: translate("Supprimer l'arrière-plan"), help: translate("Noir et blanc pur : efface le papier jauni, peut effacer un texte pâle."), control: switchCtl(o.bg, (v) => save({ bg: v })), def: fmtDefault(D.bg) }),
        prefRow({ label: translate("Toujours reconnaître les pages"), help: translate("Ignore le texte déjà présent dans le PDF."), control: switchCtl(o.force, (v) => save({ force: v })), def: fmtDefault(D.force) }),
      ]),
      prefGroup(translate("Sortie"), [prefRow({ label: translate("Fichiers produits"), help: translate("Un .txt par PDF, ou un seul fichier pour tout le lot."),
        control: selectCtl([["single", translate("Un fichier par PDF")], ["merge", translate("Un seul fichier fusionné")]], o.output, (v) => save({ output: v })), def: translate("un fichier par PDF") })]));
  };

  // ======================================================================= Tests
  let testTimer = null;
  loaders.tests = async (pane) => {
    const slow = switchCtl(false, null, translate("Inclure les tests lents"));
    const statusBox = el("div");
    const table = el("div");
    const failBox = el("div");
    const runBtn = el("button", { class: "btn primary small", type: "button" }, icon("i-play", "sm"), translate("Lancer les tests"));
    runBtn.addEventListener("click", async () => {
      try { await api("/api/tests/run", { json: { slow: slow.get() } }); poll(); } catch (e) { toast(e.message, "err"); }
    });
    function render(s) {
      const r = s.result;
      const when = s.finished ? new Date(s.finished * 1000).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" }) : null;
      if (!s.available) { clear(statusBox, el("div", { class: "statusline err" }, translate("Dossier des tests introuvable dans cette installation."))); runBtn.disabled = true; return; }
      runBtn.disabled = s.status === "running";
      const line = s.status === "running" ? el("div", { class: "statusline idle" }, el("span", { class: "spin" }), el("b", {}, translate("Tests en cours…")), el("span", {}, translate(" compter 30 s à 2 min")), el("span", { class: "sp" }), runBtn)
        : s.status === "error" ? el("div", { class: "statusline err" }, icon("i-alert", "sm"), el("b", {}, translate("Les tests n'ont pas pu s'exécuter")), el("span", { class: "sp" }), runBtn)
        : r ? el("div", { class: `statusline ${r.failed ? "err" : "ok"}` }, icon(r.failed ? "i-alert" : "i-check", "sm"),
            el("b", {}, r.failed ? translate`${fmt.count(r.failed, translate("échec"))} sur ${r.total} tests` : translate`${r.passed} tests réussis`),
            el("span", {}, ` · ${fmt.count(r.skipped, translate("ignoré"))} · ${when ? translate`à ${when} · ` : ""}${fmt.num(s.seconds, 0)} s${s.slow ? translate(" · tests lents inclus") : ""}`), el("span", { class: "sp" }), runBtn)
        : el("div", { class: "statusline idle" }, translate("Aucune exécution pendant cette session."), el("span", { class: "sp" }), runBtn);
      clear(statusBox, line);
      clear(table, r ? prefGroup(translate("Résultats par outil"), [el("table", { class: "rgrid" },
        el("tr", {}, [translate("Outil"), "Tests", translate("Réussis"), translate("Échecs"), translate("Ignorés"), translate("Durée")].map((h, i) => el("th", { style: i ? {} : { textAlign: "left" } }, h))),
        r.modules.map((m) => el("tr", {}, el("td", {}, el("span", { class: `okdot${m.failed ? " err" : ""}` }), m.label),
          el("td", { class: "num" }, m.total), el("td", { class: "num" }, m.passed), el("td", { class: "num" }, m.failed),
          el("td", { class: "num" }, m.skipped), el("td", { class: "num" }, `${fmt.num(m.seconds, 1)} s`))))]) : null);
      clear(failBox, r?.failures?.length ? prefGroup(translate("Échecs"), r.failures.map((f) => el("details", { class: "more", style: { padding: "10px 18px", borderTop: "1px solid var(--line)" } },
        el("summary", {}, f.test), el("pre", { class: "log", style: { marginTop: "8px" } }, `${f.message}\n\n${f.detail}`)))) :
        s.status === "error" ? el("pre", { class: "log" }, s.output || "") : null);
    }
    async function poll() {
      clearTimeout(testTimer);
      try {
        const s = await api("/api/tests");
        render(s);
        if (s.status === "running" && active === "tests") testTimer = setTimeout(poll, 1500);
      } catch (e) { toast(e.message, "err"); }
    }
    clear(pane,
      head("i-check", "Tests", translate("Vérifie les moteurs et les API. Les scénarios qui nécessitent un fichier local absent sont signalés comme ignorés.")),
      statusBox,
      prefGroup("Options", [prefRow({ label: translate("Inclure les tests lents"), help: translate("Ajoute les essais sur les fichiers audio volumineux lorsqu’ils sont disponibles."), control: slow, def: translate("non") })]),
      table, failBox);
    poll();
  };

  // ======================================================================= Journal
  let logTimer = null;
  loaders.log = async (pane) => {
    let lines = [];
    let last = 0;
    const level = selectCtl([["INFO", translate("Tous les niveaux")], ["WARNING", translate("Avertissements et erreurs")], ["ERROR", translate("Erreurs seulement")], ["DEBUG", translate("Diagnostic (détaillé)")]], "INFO", () => reload());
    const tool = selectCtl([["", translate("Tous les outils")], ["articulations", "Articulations"], ["humanizer", "Humanizer"], ["calibration", translate("Niveaux")], ["sendcal", translate("Réverbération")], ["stagecal", "Stage Calibrator"], ["tonalmatch", "TonalMatch"], ["ocr", "OCR"], ["llm", translate("Assistant IA")], ["tests", "Tests"], ["app", "Application"]], "", () => reload());
    const q = el("input", { class: "input", placeholder: translate("Rechercher…"), style: { width: "200px" } });
    q.addEventListener("input", () => { clearTimeout(q.t); q.t = setTimeout(reload, 250); });
    [level, tool].forEach((s) => { s.style.width = "auto"; });
    const box = el("pre", { class: "logbox", "aria-live": "polite" });
    const params = () => `level=${level.value}&tool=${encodeURIComponent(tool.value)}&q=${encodeURIComponent(q.value)}`;
    const copy = el("button", { class: "btn small", type: "button" }, icon("i-copy", "sm"), translate("Copier"));
    copy.addEventListener("click", () => navigator.clipboard.writeText(lines.map((l) => l.text).join("\n")).then(() => toast(translate("Journal copié"))));
    const exp = el("a", { class: "btn small", href: "/api/logs/export" }, icon("i-down", "sm"), translate("Exporter"));
    const wipe = el("button", { class: "btn small ghost", type: "button" }, translate("Vider"));
    wipe.addEventListener("click", async () => { await api("/api/logs", { method: "DELETE" }); reload(); });
    const detail = switchCtl(false, async (v) => { await api("/api/logs/detail", { json: { detailed: v } }); toast(v ? translate("Journal détaillé activé") : translate("Journal normal")); });
    function draw() {
      const atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 20;
      clear(box, lines.length ? lines.map((l) => el("span", { class: `l-${l.level}` }, l.text + "\n")) : el("span", { class: "l-DEBUG" }, translate("Aucune entrée pour ce filtre.")));
      if (atBottom) box.scrollTop = box.scrollHeight;
    }
    async function reload() { lines = []; last = 0; await fetchMore(); }
    async function fetchMore() {
      try {
        const r = await api(`/api/logs?${params()}&after=${last}`);
        if (r.lines.length) { lines = lines.concat(r.lines).slice(-2000); }
        last = r.last;
        detail.set(r.detail);
        exp.href = `/api/logs/export?${params()}`;
        draw();
      } catch (e) { /* serveur momentanément indisponible */ }
    }
    function loop() { clearTimeout(logTimer); if (active === "log") { fetchMore(); logTimer = setTimeout(loop, 3000); } }
    clear(pane,
      head("i-log", translate("Journal"), translate("Ce que fait l'application, pour comprendre un résultat ou signaler un problème. Mis à jour en continu.")),
      el("div", { class: "logbar" }, level, tool, q, el("span", { class: "sp" }), copy, exp, wipe),
      box,
      prefGroup("Options", [prefRow({ label: translate("Journal détaillé"), help: translate("Ajoute les messages de diagnostic (plus verbeux). Revient au niveau normal au prochain lancement."), control: detail })]));
    await reload();
    loop();
  };

  // ======================================================================= À propos
  loaders.about = async (pane) => {
    let v = {};
    try { v = await api("/api/version"); } catch (e) { /* facultatif */ }
    const logo = el("img", { class: "logo", src: "/logo.svg", alt: "" });
    clear(pane, head("i-info", translate("À propos"), ""),
      el("div", { class: "aboutbox" }, logo, el("div", {}, el("h3", {}, `Orchestra Suite ${v.version || ""}`),
        el("p", { class: "muted" }, translate("Sept outils pour préparer les fichiers MIDI, équilibrer un mix, placer les instruments et extraire le texte des partitions.")),
        el("p", { class: "muted" }, `Python ${v.python || "?"} · ${v.platform || ""}`),
        el("p", { class: "muted" }, translate("FastAPI · pretty_midi · mido · pyloudnorm · soundfile · Vision (macOS) · OpenRouter ou Ollama (facultatif)")))),
      prefGroup("Installation", [
        prefRow({ label: translate("Données"), help: translate("Fichiers de travail et réglages."), control: el("code", {}, v.data_dir || "—") }),
        prefRow({ label: "Python", help: translate("Environnement utilisé par le serveur."), control: el("code", {}, v.executable || "—") }),
        prefRow({ label: translate("Documentation de l'API"), help: translate("Toutes les routes du serveur, testables."), control: el("a", { class: "btn small", href: "/api/docs", target: "_blank" }, translate("Ouvrir")) }),
      ]));
  };

  // La route fixe la section. Un seul chargement par changement de section.
  ctx.onPrefs((section) => { if (section === active && ["general"].includes(section)) loaders[section](panes[section]); });
  window.addEventListener("suite:route", (e) => {
    if (e.detail !== "settings") {
      clearTimeout(logTimer);
      clearTimeout(testTimer);
      active = null;
      return;
    }
    const requested = new URLSearchParams(location.hash.split("?")[1]).get("section");
    const id = Object.hasOwn(loaders, requested) ? requested : "general";
    if (active !== id) show(id);
  });
}
