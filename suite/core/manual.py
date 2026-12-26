"""Manuel local. Le wiki versionné reste l'unique source des chapitres."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from markdown_it import MarkdownIt

WIKI = Path(__file__).resolve().parents[2] / "docs" / "wiki"
CHAPTERS = {
    "articulations.md": "articulations",
    "humanizer.md": "humanizer",
    "niveaux.md": "calibration",
    "scene.md": "stagecal",
    "reverberation.md": "sendcal",
    "tonalmatch.md": "tonalmatch",
    "ocr.md": "ocr",
    "reglages.md": "settings",
    "api.md": "api",
}
LOCAL_LINKS = {"http://127.0.0.1:8770" + path: path for path in ("/openapi.json", "/api/docs")}


def _chapter(markdown: MarkdownIt, source: str) -> tuple[str, str]:
    heading, _, body = source.strip().partition("\n")
    lines = body.strip().splitlines()
    if lines and lines[0].startswith("[Wiki](README.md)"):
        lines.pop(0)
    if lines and lines[-1].startswith("[") and "](../../" in lines[-1]:
        lines.pop()
    tokens = markdown.parse("\n".join(lines))
    # Les chemins vers le code sont utiles sur GitHub. Dans l'application on garde
    # leurs libellés, seuls les chapitres et l'API du serveur sont cliquables.
    for block in tokens:
        if block.type != "inline":
            continue
        linked = False
        for item in block.children or ():
            if item.type == "link_open":
                href = str(item.attrGet("href"))
                linked = href in CHAPTERS or href in LOCAL_LINKS
                if href in CHAPTERS:
                    item.attrs = {"href": "#/manuel?section=" + CHAPTERS[href]}
                elif href in LOCAL_LINKS:
                    item.attrs = {"href": LOCAL_LINKS[href], "target": "_blank", "rel": "noopener"}
            if item.type == "image" or (item.type in ("link_open", "link_close") and not linked):
                item.type = "text"
    return heading.removeprefix("# ").strip(), markdown.renderer.render(tokens, markdown.options, {})


@lru_cache(maxsize=2)
def manual(language: str = "fr") -> dict:
    """Retourne les guides inclus dans la distribution, sans contenu de session."""
    markdown = MarkdownIt("commonmark", {"html": False}).enable("table")
    directory = WIKI / "en" if language == "en" else WIKI
    pages = []
    for name, tool in CHAPTERS.items():
        title, html = _chapter(markdown, (directory / name).read_text(encoding="utf-8"))
        pages.append({"id": tool, "title": title, "html": html})
    return {"pages": pages}
