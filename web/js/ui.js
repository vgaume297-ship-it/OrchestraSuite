import { language, locale, localizeMetadata, translate, translateError } from "./i18n.js";
// Composants d'interface partagés par tous les outils (aucune dépendance externe).

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "style" && typeof value === "object") Object.assign(node.style, value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else if (key === "html") node.innerHTML = value;
    else if (value === true) node.setAttribute(key, "");
    else node.setAttribute(key, value);
  }
  append(node, children);
  return node;
}

function append(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

const SVG_NS = "http://www.w3.org/2000/svg";
/** Icône du jeu intégré à index.html : icon("i-play"), icon("i-gear", "sm"). */
export function icon(name, size = "") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", `ico${size ? ` ${size}` : ""}`);
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#${name}`);
  svg.append(use);
  return svg;
}

export function clear(node, ...children) {
  node.replaceChildren();
  append(node, children);
  return node;
}

/** Séparateur décimal d'affichage (réglage « Général ») : setDecimal(",") ou setDecimal("."). */
let DECIMAL = ",";
export function setDecimal(sep) { DECIMAL = sep === "." ? "." : ","; }

export const fmt = {
  count(value, singular, plural = singular + "s") {
    const n = Number(value);
    return `${n.toLocaleString(locale)} ${(language === "en" ? Math.abs(n) === 1 : Math.abs(n) < 2) ? singular : plural}`;
  },
  num(value, digits = 1, signed = false) {
    if (value === null || value === undefined || Number.isNaN(value)) return "—";
    const n = Number(value);
    if (!Number.isFinite(n)) return n > 0 ? "+∞" : "−∞";
    const raw = Math.abs(n).toFixed(digits);
    const s = raw.replace(".", DECIMAL);
    if (n < 0 && Number(raw) !== 0) return "−" + s;
    return (signed && n > 0 ? "+" : "") + s;
  },
  db(value, digits = 1) { return value === null || value === undefined ? "—" : `${fmt.num(value, digits, true)} dB`; },
  bytes(n) {
    if (n < 1024) return translate`${n} o`;
    if (n < 1024 ** 2) return translate`${fmt.num(n / 1024, 0)} Kio`;
    if (n < 1024 ** 3) return translate`${fmt.num(n / (1024 ** 2), 1)} Mio`;
    return translate`${fmt.num(n / (1024 ** 3), 2)} Gio`;
  },
  dur(seconds) {
    if (seconds === null || seconds === undefined) return "—";
    const rounded = Math.round(seconds);
    const m = Math.floor(rounded / 60);
    const s = rounded % 60;
    return m ? `${m} min ${String(s).padStart(2, "0")} s` : `${fmt.num(seconds, 1)} s`;
  },
};

/** Une cellule de texte lors d’un collage dans un tableur. */
export function sheetLabel(value) {
  const name = String(value ?? "").replace(/[\r\n\t]+/g, " ").trim();
  return /^[=+@-]/.test(name) ? "'" + name : name;
}

// ---------- Réseau ----------

export class ApiError extends Error {
  constructor(message, status, payload) {
    super(translateError(message));
    this.status = status;
    this.payload = payload;
  }
}

/** Erreurs de validation FastAPI (anglais) → message français lisible. */
function validationMessage(details) {
  const FR = { "Field required": translate("champ manquant"), "Input should be a valid number": translate("nombre attendu"),
    "Input should be a valid integer": translate("nombre entier attendu"), "Input should be a valid boolean": translate("oui/non attendu") };
  return details.map((d) => {
    const where = (d.loc || []).filter((x) => x !== "body" && x !== "query").join(".");
    const text = FR[d.msg] || (d.msg || "").replace(/^Value error, /, "");
    return where ? `${where} : ${text}` : text;
  }).join(" ; ");
}

export async function api(path, { method = "GET", json, form, raw = false, signal } = {}) {
  const opts = { method, signal, headers: { "X-Orchestra-Language": language } };
  if (json !== undefined) {
    opts.method = method === "GET" ? "POST" : method;
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(json);
  } else if (form) {
    opts.method = method === "GET" ? "POST" : method;
    opts.body = form;
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new ApiError(translate("Serveur injoignable. Relancez Orchestra Suite."), 0);
  }
  if (raw && res.ok) return res;
  const type = res.headers.get("content-type") || "";
  const payload = type.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    let msg = typeof payload === "string" ? payload : payload.detail ?? payload.error ?? payload.erreur;
    if (Array.isArray(msg)) msg = validationMessage(msg);
    throw new ApiError(msg || translate`Erreur ${res.status}`, res.status, payload);
  }
  return localizeMetadata(path, payload);
}

/**
 * Envoi multipart avec progression (fetch ne la fournit pas).
 * ``onProgress(fraction 0–1, octetsEnvoyés, total)`` ; résout avec le JSON de réponse.
 */
export function upload(path, form, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", path);
    xhr.setRequestHeader("X-Orchestra-Language", language);
    xhr.responseType = "text";
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total, e.loaded, e.total); };
    xhr.upload.onload = () => onProgress?.(1);
    xhr.onerror = () => reject(new ApiError(translate("Serveur injoignable. Relancez Orchestra Suite."), 0));
    xhr.onload = () => {
      let payload = xhr.responseText;
      try { payload = JSON.parse(xhr.responseText); } catch (e) { /* texte brut */ }
      if (xhr.status >= 200 && xhr.status < 300) { resolve(payload); return; }
      let msg = typeof payload === "string" ? payload : payload.detail ?? payload.error;
      if (Array.isArray(msg)) msg = validationMessage(msg);
      reject(new ApiError(msg || translate`Erreur ${xhr.status}`, xhr.status, payload));
    };
    xhr.send(form);
  });
}

export function filesForm(files, field = "files", extra = {}) {
  const fd = new FormData();
  for (const f of files) fd.append(field, f, f.name);
  for (const [k, v] of Object.entries(extra)) fd.append(k, typeof v === "object" ? JSON.stringify(v) : v);
  return fd;
}

export function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = el("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function downloadUrl(url) {
  const a = el("a", { href: url, download: "" });
  document.body.append(a);
  a.click();
  a.remove();
}

export function b64ToBlob(b64, type = "application/octet-stream") {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type });
}

// ---------- Retours utilisateur ----------

export function toast(message, kind = "") {
  let host = document.querySelector(".toasts");
  if (!host) {
    host = el("div", { class: "toasts", role: "status", "aria-live": "polite" });
    document.body.append(host);
  }
  const t = el("div", { class: `toast ${kind}` }, message);
  host.append(t);
  setTimeout(() => t.remove(), kind === "err" ? 7000 : 3500);
}

export function notice(kind, content) {
  return el("div", { class: `notice ${kind}` }, content);
}

/** Exécute ``fn`` en mettant le bouton en état « occupé » ; affiche l'erreur en toast. */
export async function busy(button, fn, label) {
  const original = [...button.childNodes];
  button.disabled = true;
  clear(button, el("span", { class: "spin" }), label || button.textContent);
  try {
    return await fn();
  } catch (e) {
    if (e.name !== "AbortError") toast(e.message || String(e), "err");
    return undefined;
  } finally {
    button.disabled = false;
    clear(button, original);
  }
}

// ---------- Champs de formulaire documentés ----------

/** Champ générique : libellé, contrôle, valeur affichée et texte d'aide. */
export function field({ label, help, control, value, id }) {
  const top = el("div", { class: "field-top" }, el("label", { for: id }, label), value || null);
  return el("div", { class: "field" }, top, control, help ? el("div", { class: "field-help" }, help) : null);
}

let uid = 0;
const nextId = (p) => `${p}-${++uid}`;

/** Curseur avec valeur affichée. ``format`` met en forme la valeur. */
export function slider({ label, help, min, max, step = 1, value, format, onInput, onChange, editable = false }) {
  const id = nextId("sl");
  const show = el("span", { class: "field-value" });
  const input = el("input", { type: "range", id, min, max, step, value });
  const box = editable ? el("input", { class: "input small num-input slider-box", type: "number", min, max, step, "aria-label": label }) : null;
  const render = () => {
    show.textContent = format ? format(Number(input.value)) : input.value;
    if (box && document.activeElement !== box) box.value = input.value;
  };
  input.addEventListener("input", () => { render(); onInput?.(Number(input.value)); });
  // « change » = relâchement du curseur (ou flèches clavier) : on valide la valeur
  input.addEventListener("change", () => onChange?.(Number(input.value)));
  box?.addEventListener("change", () => {
    if (!box.value.trim()) { box.value = input.value; return; }
    const v = Math.min(Number(max), Math.max(Number(min), Number(box.value)));
    if (!Number.isFinite(v)) { render(); return; }
    input.value = v;
    box.value = input.value;
    render();
    onInput?.(Number(input.value));
    onChange?.(Number(input.value));
  });
  render();
  const control = box ? el("div", { class: "slider-row" }, input, box) : input;
  const node = field({ label, help, control, value: show, id });
  node.input = input;
  node.get = () => Number(input.value);
  node.set = (v) => {
    if (document.activeElement === input || document.activeElement === box) return; // l'utilisateur est en train de régler
    input.value = v;
    render();
  };
  return node;
}

export function numberField({ label, help, min, max, step = "any", value, placeholder, onChange, unit }) {
  const id = nextId("nb");
  const input = el("input", { class: "input num-input", type: "number", id, min, max, step, placeholder });
  if (value !== null && value !== undefined) input.value = value;
  input.addEventListener("change", () => onChange?.(node.get()));
  const control = unit ? el("div", { class: "row", style: { flexWrap: "nowrap" } }, input, el("span", { class: "muted" }, unit)) : input;
  const node = field({ label, help, control, id });
  node.input = input;
  node.get = () => (input.value === "" ? null : Number(input.value));
  node.set = (v) => { input.value = v === null || v === undefined ? "" : v; };
  return node;
}

export function textField({ label, help, value = "", placeholder, multiline = false, onChange }) {
  const id = nextId("tx");
  const input = multiline
    ? el("textarea", { class: "input", id, placeholder })
    : el("input", { class: "input", type: "text", id, placeholder });
  input.value = value;
  input.addEventListener("change", () => onChange?.(input.value));
  const node = field({ label, help, control: input, id });
  node.input = input;
  node.get = () => input.value;
  node.set = (v) => { input.value = v ?? ""; };
  return node;
}

/** Liste déroulante ; ``options`` = [[valeur, libellé], ...]. */
export function selectField({ label, help, options, value, onChange }) {
  const id = nextId("se");
  const input = el("select", { class: "input", id });
  const fill = (opts) => {
    clear(input, opts.map(([v, l]) => el("option", { value: v }, l)));
  };
  fill(options);
  if (value !== undefined) input.value = value;
  input.addEventListener("change", () => onChange?.(input.value));
  const node = field({ label, help, control: input, id });
  node.input = input;
  node.get = () => input.value;
  node.set = (v) => { input.value = v; };
  node.setOptions = (opts, keep = true) => {
    const prev = input.value;
    fill(opts);
    if (keep && opts.some(([v]) => String(v) === prev)) input.value = prev;
  };
  return node;
}

export function checkField({ label, help, checked = false, onChange }) {
  const input = el("input", { type: "checkbox" });
  input.checked = checked;
  input.addEventListener("change", () => onChange?.(input.checked));
  const node = el("div", { class: "field" },
    el("label", { class: "check" }, input, el("span", {}, el("span", { class: "field-label" }, label),
      help ? el("div", { class: "field-help" }, help) : null)));
  node.input = input;
  node.get = () => input.checked;
  node.set = (v) => { input.checked = !!v; };
  return node;
}

/** Sélecteur segmenté ; ``options`` = [[valeur, libellé], ...]. */
export function segmented(options, value, onChange) {
  const wrap = el("div", { class: "seg", role: "group" });
  const buttons = options.map(([v, l]) => {
    const b = el("button", { type: "button", "data-v": v, "aria-pressed": "false" }, l);
    b.addEventListener("click", () => {
      const previous = wrap.get();
      set(v);
      if (onChange?.(v) === false) set(previous); // choix refusé : on revient en arrière
    });
    return b;
  });
  wrap.append(...buttons);
  const set = (v) => buttons.forEach((b) => {
    const on = b.dataset.v === String(v);
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", String(on));
  });
  set(value);
  wrap.get = () => buttons.find((b) => b.classList.contains("on"))?.dataset.v;
  wrap.set = set;
  return wrap;
}

// ---------- Mise en page ----------

export function card({ title, sub, actions, body, foot, flush = false, id, icon: ic, step }) {
  const stepNode = step === undefined ? null : stepBadge(step);
  const head = title || actions
    ? el("div", { class: "card-head" }, stepNode,
        el("div", { class: "card-caption" },
          title ? el("h2", { class: "card-title", tabindex: "-1" }, ic ? icon(ic) : null, title) : null, sub ? el("div", { class: "card-sub" }, sub) : null),
        actions ? el("div", { class: "row" }, actions) : null)
    : null;
  const bodyNode = el("div", { class: `card-body${flush ? " flush" : ""}` }, body);
  const node = el("section", { class: "card", id }, head, bodyNode, foot ? el("div", { class: "card-foot" }, foot) : null);
  node.body = bodyNode;
  node.setStep = (v) => { const cur = node.stepNode || stepNode; if (cur) cur.replaceWith(node.stepNode = stepBadge(v)); };
  return node;
}

/** Pastille d'étape : un nombre, ou true = étape faite (coche). */
export function stepBadge(v) {
  return v === true ? el("span", { class: "step-n done" }, icon("i-check")) : el("span", { class: "step-n" }, String(v));
}

/** Zone de dépôt de fichiers (clic ou glisser-déposer). */
export function dropzone({ title, sub, accept, multiple = true, onFiles, compact = false }) {
  const input = el("input", { type: "file", accept, multiple, hidden: true });
  const zone = el("div", { class: `drop${compact ? " compact" : ""}`, tabindex: "0", role: "button" },
    icon("i-up"), el("div", {}, el("div", { class: "drop-title" }, title), sub ? el("div", { class: "drop-sub" }, sub) : null), input);
  const accepts = (accept || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
  const filter = (files) => [...files].filter((f) => !accepts.length || accepts.some((a) => f.name.toLowerCase().endsWith(a)));
  const handle = (files) => {
    if (zone.classList.contains("busy")) { toast(translate("Un envoi est déjà en cours."), "err"); return; }
    const ok = filter(files);
    const rejected = files.length - ok.length;
    if (rejected) toast(translate`${fmt.count(rejected, translate("fichier ignoré"), translate("fichiers ignorés"))}. Formats acceptés — ${accept}`, "err");
    if (!multiple && ok.length > 1) toast(translate`Un seul fichier à la fois : « ${ok[0].name} » est utilisé.`);
    if (ok.length) return onFiles(multiple ? ok : [ok[0]]);
  };
  zone.acceptFiles = handle;
  zone.addEventListener("click", (e) => {
    if (!zone.classList.contains("busy") && e.target !== input && !e.target.closest("button")) input.click();
  });
  zone.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && !zone.classList.contains("busy")) { e.preventDefault(); input.click(); } });
  input.addEventListener("change", () => { handle([...input.files]); input.value = ""; });
  const status = el("div", { class: "drop-status hidden" }, el("div", { class: "drop-sub" }), el("div", { class: "progress" }, el("span", { style: { width: "0%" } })));
  zone.append(status);
  /** Affiche une opération en cours dans la zone (texte + barre) ; ``setBusy(false)`` pour finir. */
  zone.setBusy = (text, fraction) => {
    const on = text !== false && text !== undefined && text !== null;
    zone.classList.toggle("busy", on);
    zone.setAttribute("aria-busy", String(on));
    status.classList.toggle("hidden", !on);
    if (!on) return;
    status.firstChild.textContent = text;
    const bar = status.querySelector(".progress");
    bar.classList.toggle("indeterminate", fraction === undefined);
    bar.firstChild.style.width = `${Math.round((fraction ?? 1) * 100)}%`;
  };
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("over"); handle([...e.dataTransfer.files]); });
  return zone;
}

export function badge(text, kind = "") {
  return el("span", { class: `badge ${kind}` }, text);
}

export function stats(items) {
  return el("div", { class: "stats" }, items.map(([label, value, unit]) =>
    el("div", { class: "stat" }, el("div", { class: "stat-label" }, label),
      el("div", { class: "stat-value" }, value, unit ? el("small", {}, ` ${unit}`) : null))));
}

/**
 * Contrôle généré depuis une description de paramètre envoyée par le serveur :
 * {key, type: number|integer|boolean|enum, min, max, step, unit, label, help, choices:[{value,label}]}.
 * Retourne un nœud avec .get() / .set(v) ; ``onChange(valeur)`` à chaque modification validée.
 */
export function specControl(p, value, onChange) {
  const v = value === undefined ? p.default : value;
  const unit = p.unit ? ` ${p.unit}` : "";
  if (p.type === "boolean") {
    return checkField({ label: p.label, help: p.help, checked: !!v, onChange });
  }
  if (p.type === "enum") {
    const options = (p.choices || []).map((c) => (typeof c === "object" ? [String(c.value), c.label] : [String(c), String(c)]));
    const node = selectField({ label: p.label, help: p.help, options, value: String(v), onChange: (x) => {
      const choice = (p.choices || []).find((c) => String(typeof c === "object" ? c.value : c) === x);
      onChange?.(typeof choice === "object" ? choice.value : choice);
    } });
    const rawGet = node.get;
    node.get = () => {
      const x = rawGet();
      const choice = (p.choices || []).find((c) => String(typeof c === "object" ? c.value : c) === x);
      return typeof choice === "object" ? choice.value : choice;
    };
    const rawSet = node.set;
    node.set = (x) => rawSet(String(x));
    return node;
  }
  const digits = p.type === "integer" ? 0 : Math.max(0, Math.min(3, String(p.step ?? 1).split(".")[1]?.length || 0));
  const span = (p.max ?? 0) - (p.min ?? 0);
  if (p.min !== undefined && p.max !== undefined && p.min !== null && p.max !== null && span / (p.step || 1) <= 2000) {
    return slider({
      label: p.label, help: p.help, min: p.min, max: p.max, step: p.step || 1, value: v ?? p.min, editable: true,
      format: (x) => `${fmt.num(x, digits, p.min < 0 && p.max > 0)}${unit}`,
      onChange,
    });
  }
  return numberField({ label: p.label, help: p.help, min: p.min, max: p.max, step: p.step || "any", value: v, unit: p.unit, onChange });
}


// ---------- En-têtes et réglages communs ----------

/**
 * En-tête d'outil : icône, catégorie, titre, description,
 * entrée/sortie, bouton « Guide d'utilisation ».
 * Retourne [en-tête, guide] (le guide est replié).
 */
export function toolHeader({ tool, kicker, title, lead, input, output, guide, actions = [] }) {
  const guideBox = el("div", { id: nextId("guide"), class: "guide hidden" }, guide);
  if (guide) {
    const section = tool === "effectif" ? "stagecal" : tool;
    guideBox.append(el("a", { class: "manual-link", href: `#/manuel?section=${section}` },
      icon("i-book", "sm"), translate("Consulter le manuel technique")));
  }
  const toggle = guide ? el("button", { class: "btn ghost small", type: "button", "aria-expanded": "false", "aria-controls": guideBox.id }, icon("i-info", "sm"), "Guide") : null;
  toggle?.addEventListener("click", () => {
    const hidden = guideBox.classList.toggle("hidden");
    toggle.setAttribute("aria-expanded", String(!hidden));
  });
  const io = (label, value, ic) => el("div", {}, icon(ic), el("span", {}, el("b", {}, label), " ", value));
  const head = el("div", { class: "q" },
    el("div", { class: "head" }, el("span", { class: `tile t-${tool}` }, icon(`i-${tool}`)),
      el("div", {}, el("div", { class: "kicker" }, kicker), el("h1", {}, title), lead ? el("p", { class: "lead" }, lead) : null)),
    el("div", { class: "q-side" },
      input || output ? el("div", { class: "io" }, input ? io(translate("Entrée"), input[0], input[1]) : null, output ? io(translate("Sortie"), output[0], output[1]) : null) : null,
      el("div", { class: "row tool-links" }, actions, toggle)));
  return [head, guideBox];
}

/** Affiche une rubrique sans changer d’outil ou de fragment d’URL. */
export function focusSection(section) {
  if (section.matches("details.adv > summary")) section.parentElement.open = true;
  const title = section.querySelector(":scope > .card-head .card-title") || section;
  title.focus({ preventScroll: true });
  section.scrollIntoView({ block: "start" });
}

/** Fichier chargé : icône, nom, méta, actions à droite. */
export function fileLine({ name, meta, ic = "i-midi", extra = [] }) {
  return el("div", { class: "file" }, el("div", { class: "ic" }, icon(ic)),
    el("div", { style: { minWidth: "0" } }, el("div", { class: "name" }, name), el("div", { class: "meta" }, meta)),
    el("span", { class: "sp" }), extra);
}

/** Ligne de diagnostic : kind = ok | info | warn | err. */
export function checkItem(kind, title, text, tag) {
  const ic = { ok: "i-check", info: "i-info", warn: "i-alert", err: "i-alert" }[kind] || "i-info";
  const tagKind = { ok: "ok", info: "accent", warn: "warn", err: "err" }[kind] || "";
  return el("div", { class: "check-item" }, el("span", { class: `dot ${kind}` }, icon(ic)),
    el("div", {}, el("b", {}, title), text ? el("p", {}, text) : null), tag ? badge(tag, tagKind) : el("span"));
}

/** Choix exclusifs en grandes cartes ; options = [{value, title, text, recommended}]. */
export function choiceGroup(options, value, onChange, label) {
  const wrap = el("div", { class: "choices", role: "radiogroup", "aria-label": label });
  const render = () => clear(wrap, options.map((o) => {
    const b = el("button", { type: "button", class: `choice${o.value === wrap.value ? " on" : ""}`, role: "radio", tabindex: o.value === wrap.value ? "0" : "-1", "aria-checked": String(o.value === wrap.value) },
      el("span", { class: "radio" }), el("div", {}, el("b", {}, o.title, o.recommended ? [" ", el("span", { class: "rec" }, translate("recommandé"))] : null), el("span", { class: "d" }, o.text)));
    b.addEventListener("click", () => {
      if (o.value === wrap.value) return;
      wrap.set(o.value);
      onChange?.(o.value);
      wrap.querySelector('[aria-checked="true"]')?.focus({ preventScroll: true });
    });
    return b;
  }));
  wrap.value = value;
  wrap.set = (v) => { wrap.value = v; render(); };
  wrap.addEventListener("keydown", event => {
    const delta = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!delta || event.altKey || event.metaKey || event.ctrlKey) return;
    event.preventDefault();
    const index = options.findIndex(item => item.value === wrap.value);
    wrap.children[(index + delta + options.length) % options.length].click();
  });
  wrap.setOptions = (opts) => { options = opts; render(); };
  wrap.get = () => wrap.value;
  render();
  return wrap;
}

/** Interrupteur (rôle switch). */
export function switchCtl(on, onChange, label = "") {
  const b = el("button", { type: "button", class: `switch${on ? " on" : ""}`, role: "switch", "aria-checked": String(!!on), "aria-label": label });
  b.addEventListener("click", () => { b.set(!b.get()); onChange?.(b.get()); });
  b.get = () => b.classList.contains("on");
  b.set = (v) => { b.classList.toggle("on", !!v); b.setAttribute("aria-checked", String(!!v)); };
  return b;
}

/** Ligne de réglage (onglet Réglages) : libellé + explication à gauche, contrôle à droite. */
export function prefRow({ label, help, control, def, modified = false }) {
  const node = el("div", { class: `prow${modified ? " modified" : ""}` },
    el("div", { class: "plabel" }, el("b", {}, label), help ? el("p", {}, help) : null),
    el("div", { class: "pctl" }, control, def !== undefined ? el("span", { class: "def" }, translate`par défaut : ${def}`) : null));
  for (const input of node.querySelectorAll("input, select, textarea, [role=switch]")) {
    if (!input.getAttribute("aria-label") && !input.labels?.length) input.setAttribute("aria-label", label);
  }
  node.setModified = (v) => node.classList.toggle("modified", !!v);
  return node;
}

/** Groupe de réglages avec titre. */
export function prefGroup(title, rows, note) {
  return el("div", { class: "pgroup" }, title ? el("h3", {}, title) : null, note ? el("p", { class: "gnote" }, note) : null, rows);
}

/** Bloc « Réglages fins » replié. */
export function advanced(summary, body, open = false) {
  return el("details", { class: "adv", open }, el("summary", {}, icon("i-sliders", "sm"), summary), el("div", { class: "adv-body" }, body));
}
