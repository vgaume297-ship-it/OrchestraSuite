import { language, changeLanguage, translate } from "./i18n.js";
// Les outils restent montés pendant la session. Le dépôt ne contient que des références aux fichiers locaux.
import { api, clear, dropzone, el, focusSection, icon, setDecimal, toast } from "./ui.js";
import { compatibleTools, TOOLS } from "./imports.js";

document.documentElement.lang = language;
for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = translate(node.textContent);
document.getElementById("path").setAttribute("aria-label", translate("Outils"));
const languagePicker = document.getElementById("language");
languagePicker.value = language;
languagePicker.addEventListener("change", () => {
  const next = languagePicker.value;
  if (!mounted.size) return changeLanguage(next);
  languagePicker.value = language;
  const dialog = el("dialog", { class: "language-confirm", "aria-labelledby": "switch-title", "aria-describedby": "switch-note" },
    el("h2", { id: "switch-title" }, translate("Changer de langue")),
    el("p", { id: "switch-note" }, translate("Changer de langue recharge la page. Les réglages non enregistrés et les résultats non téléchargés risquent d’être perdus. Continuer ?")),
    el("form", { method: "dialog", class: "row" },
      el("button", { class: "btn", value: "cancel", autofocus: true }, translate("Annuler")),
      el("button", { class: "btn primary", value: "switch", lang: next }, next === "en" ? "English" : "Français")));
  dialog.addEventListener("close", () => {
    dialog.remove();
    if (dialog.returnValue === "switch") changeLanguage(next);
    else languagePicker.focus();
  });
  document.body.append(dialog);
  dialog.showModal();
});

const groups = ["MIDI", translate("Mixage"), "Documents"];
const importers = new Map();
let transfer = null;
const page = document.getElementById("page");
const path = document.getElementById("path");
const outbar = document.getElementById("outbar");
new ResizeObserver(() => {
  document.documentElement.style.setProperty("--out-height", `${outbar.offsetHeight}px`);
}).observe(outbar);
const outWhat = document.getElementById("outWhat");
const outActions = document.getElementById("outActions");
const mounted = new Map();
const outputs = new Map();     // outil -> {title, sub, actions}
const statuses = new Map();    // outil -> texte court pour l'accueil
let current = null;

// ---------- Préférences partagées ----------
const prefListeners = new Set();
const ctxBase = {
  prefs: { general: {}, llm: {}, humanizer: {}, articulations: {}, calibration: {}, ocr: {} },
  defaults: {},
  onPrefs(fn) { prefListeners.add(fn); return () => prefListeners.delete(fn); },
  /** Enregistre une section de préférences et prévient toutes les pages. */
  async savePrefs(section, values, { replace = false } = {}) {
    const r = await api(`/api/prefs/${section}${replace ? "?replace=true" : ""}`, { method: translate("PUT"), json: values });
    ctxBase.prefs[section] = r.values;
    applyPrefs(section);
    prefListeners.forEach((fn) => fn(section, r.values));
    return r.values;
  },
  async resetPrefs(section) {
    const r = await api(`/api/prefs/${section}`, { method: "DELETE" });
    ctxBase.prefs[section] = r.values;
    applyPrefs(section);
    prefListeners.forEach((fn) => fn(section, r.values));
    return r.values;
  },
  openFiles(id, files) {
    transfer = { id, files };
    ctxBase.go(id);
  },
  go(id) { location.hash = `#/${id}`; },
};

function applyPrefs(section) {
  const g = ctxBase.prefs.general || {};
  if (section === "general" || section === "*") {
    setDecimal(g.decimal || ",");
    applyTheme(g.theme || "");
  }
  if (section === "llm" || section === "*") checkLlm();
}

function applyTheme(value) {
  if (value) document.documentElement.dataset.theme = value; else delete document.documentElement.dataset.theme;
  try { value ? localStorage.setItem("theme", value) : localStorage.removeItem("theme"); } catch (e) { /* stockage indisponible */ }
}

/** Contexte propre à un outil : barre de sortie et état affiché à l'accueil. */
function contextFor(id) {
  return {
    ...ctxBase,
    acceptFiles(fn) { importers.set(id, fn); },
    get prefs() { return ctxBase.prefs; },
    /** Barre du bas : {title, sub, actions: [nœuds]} ou null pour la masquer. */
    output(state) { outputs.set(id, state); if (current === id) renderOutbar(); },
    /** Phrase courte affichée sur la carte de l'outil à l'accueil. */
    status(text) {
      statuses.set(id, text);
      const note = page.querySelector(`[data-status="${id}"]`);
      if (note) note.textContent = text;
    },
  };
}

function renderOutbar() {
  const o = current ? outputs.get(current) : null;
  outbar.classList.toggle("hidden", !o);
  if (!o) { clear(outWhat); clear(outActions); return; }
  clear(outWhat, el("b", {}, o.title || ""), o.sub ? el("span", {}, o.sub) : null);
  clear(outActions, o.actions || []);
}

// ---------- Navigation ----------
// Le sommaire n’énumère que les rubriques disponibles au moment de l’ouverture.
const compact = window.matchMedia("(max-width: 1120px)");
const sectionLabel = el("summary");
const sections = el("nav");
const outline = el("details", { class: "outline" }, sectionLabel, sections);

function placeOutline() {
  outline.open = false;
  const tool = TOOLS.find(t => t.id === current);
  const links = mounted.get(current)?.node.querySelector(".tool-links");
  if (!links) { outline.remove(); return; }
  sectionLabel.textContent = compact.matches ? tool.title : "Sections";
  sectionLabel.setAttribute("aria-label", `Sections · ${tool.title}`);
  sections.setAttribute("aria-label", translate`Sommaire · ${tool.title}`);
  if (compact.matches) document.getElementById("menu").before(outline);
  else links.prepend(outline);
}

function navigation() {
  compact.addEventListener("change", placeOutline);
  outline.addEventListener("toggle", () => {
    if (!outline.open) { clear(sections); return; }
    expand(false);
    const root = mounted.get(current)?.node;
    if (!root) return;
    const jump = (text, target) => el("button", { type: "button", onclick: () => {
      outline.open = false;
      if (target.isConnected && target.getClientRects().length) focusSection(target);
      else sectionLabel.focus();
    } }, text);
    const cards = [...root.querySelectorAll(".card-head .card-title, details.adv > summary")].filter(h => h.getClientRects().length);
    clear(sections, jump(translate("Haut de page"), page), cards.map(h => jump(h.textContent.trim(), h.matches("summary") ? h : h.closest(".card"))));
  });
  document.addEventListener("focusin", event => {
    if (!outline.contains(event.target)) outline.open = false;
  });
  const menu = document.getElementById("menu");
  const rail = document.getElementById("rail");
  function expand(value) {
    if (value) outline.open = false;
    rail.classList.toggle("expanded", value);
    menu.setAttribute("aria-expanded", String(value));
  }
  menu.addEventListener("click", () => expand(!rail.classList.contains("expanded")));
  document.addEventListener("click", (event) => {
    if (!outline.contains(event.target)) outline.open = false;
    if (!rail.contains(event.target) || event.target.closest("a")) expand(false);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && outline.open) {
      outline.open = false;
      sectionLabel.focus();
    } else if (event.key === "Escape" && rail.classList.contains("expanded")) {
      expand(false);
      menu.focus();
    }
  });
  document.querySelector(".skip").addEventListener("click", event => {
    event.preventDefault();
    page.focus();
  });
  const link = t => el("a", { href: "#/" + t.id, "data-tool": t.id },
    icon(t.icon || "i-" + t.id), t.title);
  path.append(link({ id: "", title: translate("Accueil"), icon: "i-home" }));
  for (const group of groups) {
    path.append(el("h2", {}, group), ...TOOLS.filter(t => t.group === group).map(link));
  }
}

function openPanel() {
  const choices = el("div", { class: "file-choices hidden" });
  const zone = dropzone({
    title: translate("Ouvrir des fichiers"),
    sub: translate("Déposez un MIDI, des pistes audio, un projet de scène JSON ou des PDF."),
    accept: [...new Set(TOOLS.flatMap(t => t.formats || []))].map(ext => "." + ext).join(","),
    onFiles(files) {
      const matches = compatibleTools(files);
      if (!matches.length) {
        toast(translate("Choisissez un seul MIDI ou projet de scène, un lot audio compatible ou des PDF."), "err");
        return;
      }
      if (matches.length === 1 && matches[0].id === "ocr") {
        ctxBase.openFiles("ocr", files);
        return;
      }
      const cancel = el("button", { class: "btn small ghost", onclick: () => {
        choices.classList.add("hidden");
        zone.classList.remove("hidden");
        clear(choices);
        zone.focus();
      } }, translate("Annuler"));
      clear(choices, el("strong", {}, files.length === 1 ? files[0].name : files.length + translate(" fichiers")),
        el("div", {class: "file-routes"}, ...matches.map(t => el("button", {
          class: "file-route", onclick: () => ctxBase.openFiles(t.id, files)
        }, icon(t.icon || "i-" + t.id), el("b", {}, t.title), el("span", {}, t.action), icon("i-arrow", "sm")))), cancel);
      zone.classList.add("hidden");
      choices.classList.remove("hidden");
      choices.querySelector("button").focus();
    },
  });
  return el("section", { class: "open-panel", "aria-label": "Import" }, zone, choices);
}

function renderHome() {
  const row = t => el("a", { class: "tool-row", href: "#/" + t.id },
    icon(t.icon || "i-" + t.id, "lg"), el("b", {}, t.title),
    el("span", { class: "summary" }, t.action, el("small", { "data-status": t.id }, statuses.get(t.id))),
    el("span", { class: "format" }, t.result), icon("i-arrow", "sm"));
  return el("div", { "data-tool": "home" },
    el("h1", {}, translate("Espace de travail")),
    openPanel(),
    ...groups.map(group => el("section", { class: "directory" },
      el("h2", {}, group), ...TOOLS.filter(t => t.group === group).map(row))));
}

async function mount(tool, node) {
  try {
    const mod = await import(`./tools/${tool.id}.js`);
    await mod.mount(node, contextFor(tool.id));
    if (ctxBase.prefs.general.guides_open) node.querySelector(".q button[aria-controls]")?.click();
    return true;
  } catch (error) {
    console.error(error);
    clear(node, el("div", { class: "notice err", role: "alert" }, translate("Chargement impossible. ") + error.message));
    return false;
  }
}

let navigationId = 0;
async function route() {
  const turn = ++navigationId;
  const id = location.hash.replace(/^#\/?/, "").split("?")[0];
  const tool = TOOLS.find(t => t.id === id);
  if (id === "page") { page.focus(); return; }
  if (id && !tool) { location.replace("#/"); return; }
  const pending = transfer;
  transfer = null;
  outline.open = false;
  outline.remove();
  current = tool?.id || null;
  document.title = tool ? `${tool.title} — Orchestra Suite` : "Orchestra Suite";
  document.querySelectorAll(".rail [data-tool]").forEach(link => {
    if (link.dataset.tool === id) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  for (const [key, { node }] of mounted) {
    node.classList.toggle("hidden", key !== id);
    if (key !== id) node.querySelectorAll("audio").forEach(player => player.pause());
  }
  page.querySelector('[data-tool="home"]')?.remove();
  renderOutbar();
  window.scrollTo(0, 0);
  page.focus({ preventScroll: true });
  if (!tool) {
    page.append(renderHome());
  } else {
    if (!mounted.has(id)) {
      const node = el("div", { "data-tool": id, "aria-busy": "true" });
      page.append(node);
      mounted.set(id, { node, ready: mount(tool, node) });
    }
    const { node, ready } = mounted.get(id);
    const ok = await ready;
    node.removeAttribute("aria-busy");
    if (turn !== navigationId) return;
    if (ok) placeOutline();
    if (pending?.id === id && ok) {
      const accept = importers.get(id);
      if (accept) Promise.resolve().then(() => accept(pending.files)).catch(e => toast(e.message, "err"));
    }
  }
  renderOutbar();
  window.dispatchEvent(new CustomEvent("suite:route", { detail: current }));
}

// ---------- État de l'assistant IA (pastille sur « Réglages ») ----------
window.addEventListener("suite:llm", checkLlm);
async function checkLlm() {
  const dot = document.getElementById("llmDot");
  try {
    const s = await api("/api/llm/status");
    const ready = s.ok && s.model_available;
    const configured = !s.checked && s.configured;
    dot.className = `llm-dot ${ready ? "ok" : s.ok ? "warn" : ""}`;
    const model = s.model === "mistralai/mistral-5-nano" ? "Mistral 5 Nano" : s.model;
    document.getElementById("llmLabel").textContent = ready || configured ? model : translate("Configurer l’IA");
    dot.title = ready ? translate("Connexion vérifiée") : configured ? translate("Clé configurée, connexion à vérifier")
      : s.ok ? translate("Modèle indisponible") : translate("Assistant facultatif");
    dot.setAttribute("aria-hidden", "true");
    document.getElementById("assistant").setAttribute("aria-label", translate`Assistant IA · ${dot.title}`);
  } catch (e) {
    dot.className = "llm-dot";
  }
}

(async () => {
  try {
    const r = await api("/api/prefs");
    Object.assign(ctxBase.prefs, r.prefs);
    ctxBase.defaults = r.defaults;
  } catch (e) { /* préférences par défaut */ }
  navigation();
  applyPrefs("*");
  window.addEventListener("hashchange", route);
  await route();
  window.addEventListener("storage", event => {
    if (event.key === "theme") {
      if (event.newValue) document.documentElement.dataset.theme = event.newValue;
      else delete document.documentElement.dataset.theme;
    }
  });
})();
