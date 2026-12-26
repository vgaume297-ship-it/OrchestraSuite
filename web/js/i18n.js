import english from "./en.js";

const key = "orchestra.language";
const languages = ["fr", "en"];

function readLanguage() {
  if (typeof window === "undefined") return "fr";
  const explicit = new URL(window.location.href).searchParams.get("lang");
  if (languages.includes(explicit)) return explicit;
  try { return window.localStorage.getItem(key) === "en" ? "en" : "fr"; }
  catch { return "fr"; }
}

export const language = readLanguage();
export const locale = language === "en" ? "en-US" : "fr-FR";

export function changeLanguage(next) {
  if (!languages.includes(next) || next === language) return;
  const url = new URL(window.location.href);
  try {
    window.localStorage.setItem(key, next);
    url.searchParams.delete("lang");
  } catch {
    url.searchParams.set("lang", next);
  }
  if (url.href === window.location.href) window.location.reload();
  else window.location.replace(url.href);
}

// Les valeurs interpolées (fichiers, noms des pistes…) ne sont jamais traduites.
export function translate(message, ...values) {
  const template = Array.isArray(message);
  const source = template ? message.reduce((s, part, i) => s + `{${i - 1}}` + part) : message;
  const result = language === "en" && Object.hasOwn(english, source) ? english[source] : source;
  return template ? result.replace(/\{(\d+)\}/g, (_, i) => String(values[i])) : result;
}

const labels = new Set(["label", "type_label", "variante_label", "help", "description", "unit", "definition", "regle_de_base",
  "reference_unit", "important", "caveats", "convention", "basis", "policy"]);

function translateLabels(value, field) {
  if (typeof value === "string") return labels.has(field) ? translate(value) : value;
  if (Array.isArray(value)) return value.map(item => translateLabels(item, field));
  if (value && typeof value === "object" && value.source !== "utilisateur") {
    for (const [k, child] of Object.entries(value)) value[k] = translateLabels(child, k);
  }
  return value;
}

// Uniquement les métadonnées fournies par les outils. Les projets et résultats restent intacts.
export function localizeMetadata(path, payload) {
  if (language !== "en") return payload;
  if (/^\/api\/\w+\/spec$/.test(path) || path === "/api/stagecal/layouts") return translateLabels(payload);
  if (path.startsWith("/api/articulations/roles") && payload?.available_roles) {
    translateLabels(payload.available_roles);
  }
  if (path.startsWith("/api/llm/") && payload?.error) payload.error = translateError(payload.error);
  if (path.startsWith("/api/articulations/ia/profil") && payload?.source === "heuristique") {
    payload.analyse = translate`${Object.keys(payload.suggestions[0].instruments).length} instrument(s) à trier. Rôles déduits de la famille, du registre et du nombre de notes.`;
    for (const suggestion of payload.suggestions) {
      suggestion.nom = translate(suggestion.nom);
      suggestion.description = translate(suggestion.description);
    }
    const warning = payload.avertissement || "";
    if (warning.startsWith("Échec de l'appel au modèle")) {
      payload.avertissement = translate("Appel au modèle impossible. Proposition calculée localement.");
    } else if (warning.startsWith("Réponse IA inexploitable")) {
      payload.avertissement = translate("Réponse inutilisable. Proposition calculée localement.");
    } else payload.avertissement = translate(warning);
  }
  return payload;
}

export function localizeLayout(layout, type) {
  if (language === "en" && layout && type?.source === "reference") translateLabels(layout);
  return layout;
}

export function translateError(message) {
  if (typeof message !== "string" || !message || language === "fr") return message;
  const remote = message.match(/^OpenRouter · (.+) (\(HTTP \d+\))$/);
  if (remote) return `OpenRouter · ${translate(remote[1])} ${remote[2]}`;
  for (const prefix of ["L’assistant ne répond pas. ", "Assistant indisponible. ", "Assistant IA indisponible"]) {
    if (message.startsWith(prefix)) return translate(prefix) + translateError(message.slice(prefix.length));
  }
  return translate(message);
}
