import { translate } from "../i18n.js";
// Les chapitres sont rendus depuis les mêmes fichiers Markdown que le wiki du dépôt.
import { api, clear, el, fmt, icon } from "../ui.js";

function normalized(text) {
  return text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/[’‘]/g, "'");
}

export function searchChapters(chapters, query) {
  const terms = normalized(query).trim().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  return chapters.flatMap(({ id, title, entries }) => {
    const matches = [];
    for (const [index, entry] of entries.entries()) {
      if (!terms.every(term => entry.keys.includes(term))) continue;
      const start = Math.max(0, entry.keys.indexOf(terms[0]) - 42);
      const end = start + 175;
      const snippet = (start ? "…" : "") + entry.text.slice(start, end) + (end < entry.text.length ? "…" : "");
      matches.push({ index, snippet });
    }
    return matches.length ? [{ id, title, matches }] : [];
  });
}

function chapter({ id, title, html }) {
  // Seul le serveur construit ce HTML, à partir de la liste des guides livrés.
  const body = el("div", { class: "manual-body", html });
  const titleNode = el("h1", {}, title);
  const items = [titleNode, ...body.querySelectorAll("h2, h3, p, pre, li, tr")];
  const entries = items.filter(item => !item.querySelector("p, li")).map(node => {
    const text = node.textContent.replace(/\s+/g, " ").trim();
    return { node, text, keys: normalized(text) };
  });
  const action = id === "api"
    ? el("a", { class: "btn small", href: "/openapi.json", target: "_blank", rel: "noopener" }, translate("Schéma OpenAPI"))
    : el("a", { class: "btn small", href: id === "settings" ? "#/settings?section=llm" : `#/${id}` },
      id === "settings" ? translate("Ouvrir les réglages") : translate("Ouvrir l’outil"));
  const article = el("article", { class: "manual-article" },
    el("header", {}, titleNode, action), body);
  return { id, title, article, entries };
}

export async function mount(root) {
  const { pages } = await api("/api/manuel");
  const chapters = pages.map(chapter);
  const content = el("div", { class: "manual-content" });
  const search = el("input", { type: "search", class: "input", placeholder: translate("Rechercher…"),
    "aria-label": translate("Rechercher dans le manuel"), autocomplete: "off", maxlength: 120 });
  const picker = el("select", { class: "input", "aria-label": translate("Chapitre"),
    onchange: () => { location.hash = `#/manuel?section=${picker.value}`; } },
    chapters.map(({ id, title }) => el("option", { value: id }, title)));
  const nav = el("nav", { "aria-label": translate("Chapitres du manuel") }, chapters.map(({ id, title }) =>
    el("a", { href: `#/manuel?section=${id}`, "data-id": id }, title)));
  const count = el("div", { class: "manual-count", role: "status" });
  root.append(el("div", { class: "manual-layout" },
    el("aside", {}, el("div", { class: "manual-title" }, icon("i-book"), translate("Manuel")), search, count, picker, nav), content));

  function read() {
    search.value = "";
    count.textContent = "";
    const params = new URLSearchParams(location.hash.split("?")[1]);
    const current = chapters.find(item => item.id === params.get("section")) || chapters[0];
    picker.value = current.id;
    for (const link of nav.children) {
      if (link.dataset.id === current.id) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    clear(content, current.article);
    content.querySelector(".manual-hit")?.classList.remove("manual-hit");
    if (params.has("point")) {
      const match = current.entries[Number(params.get("point"))]?.node;
      if (match) {
        match.classList.add("manual-hit");
        match.tabIndex = -1;
        match.focus({ preventScroll: true });
        match.scrollIntoView({ block: "center" });
      }
    }
  }

  search.addEventListener("input", () => {
    if (!search.value.trim()) { read(); return; }
    const results = searchChapters(chapters, search.value);
    const total = results.reduce((sum, item) => sum + item.matches.length, 0);
    count.textContent = total ? `${fmt.count(total, "passage")} · ${fmt.count(results.length, translate("chapitre"))}` : translate("Aucun résultat");
    clear(content, el("div", { class: "manual-results" }, el("h1", {}, translate("Résultats de recherche")),
      results.length ? results.map(({ id, title, matches }) => el("section", {}, el("h2", {}, title),
        matches.map(({ index, snippet }) => el("a", {
          href: `#/manuel?section=${id}&point=${index}`,
        }, snippet)))) : el("p", {}, translate("Essayez un autre terme ou une partie du nom de la commande."))));
    window.scrollTo(0, 0);
  });
  // Un lien qui pointe sur le chapitre déjà ouvert ne déclenche pas hashchange.
  root.addEventListener("click", event => {
    const link = event.target.closest("a");
    if (link && link.hash === location.hash && !event.ctrlKey && !event.metaKey) {
      event.preventDefault();
      window.scrollTo(0, 0);
      read();
    }
  });
  window.addEventListener("suite:route", event => { if (event.detail === "manuel") read(); });
}
