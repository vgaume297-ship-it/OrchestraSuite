"""OCR de PDF via le moteur Vision de macOS (ocrmac) et rendu pypdfium2.

Chaque page utilise sa couche texte intégrée quand elle existe ; sinon (ou si
l'OCR est forcé) la page est rendue en image, prétraitée puis reconnue.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image, ImageFilter, ImageOps

DEFAULT_DPI = 300
_PUNCT_NO_SPACE = re.compile(r"^[.,;:!?%)\]»”’]")


class OcrUnavailable(RuntimeError):
    """Le moteur Vision (macOS) ou une dépendance est absent."""


def _vision():
    try:
        from ocrmac import ocrmac as vision_ocr  # macOS uniquement
    except Exception as exc:  # ImportError, ou erreur pyobjc hors macOS
        raise OcrUnavailable(
            "Moteur OCR indisponible : nécessite macOS et le paquet « ocrmac »."
        ) from exc
    return vision_ocr


def _pdfium():
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise OcrUnavailable("Le paquet « pypdfium2 » est requis pour lire les PDF.") from exc
    return pdfium


@lru_cache(maxsize=1)
def available_languages() -> tuple[str, ...]:
    """Langues reconnues par Vision (codes régionaux), mises en cache."""
    vision = _vision()
    request = vision.Vision.VNRecognizeTextRequest.alloc().init()
    langs = sorted(request.supportedRecognitionLanguagesAndReturnError_(None)[0])
    return tuple(str(l) for l in langs)


def ocr_available() -> tuple[bool, str]:
    try:
        available_languages()
        _pdfium()
    except OcrUnavailable as exc:
        return False, str(exc)
    except Exception as exc:  # pyobjc peut lever autre chose sur un système incomplet
        return False, f"Moteur OCR indisponible : {exc}"
    return True, ""


def normalize_languages(codes: list[str], available: Optional[tuple[str, ...]] = None) -> list[str]:
    """Convertit des codes courts (« fr ») en codes régionaux (« fr-FR »).

    Les codes inconnus sont ignorés ; la liste retournée peut être vide.
    """
    if available is None:
        available = available_languages()
    resolved: list[str] = []
    for code in codes:
        code = code.strip().replace("_", "-")
        if not code:
            continue
        if code in available:
            match = code
        else:
            candidates = sorted(l for l in available if l.lower().startswith(code.lower() + "-"))
            match = candidates[0] if candidates else None
        if match and match not in resolved:
            resolved.append(match)
    return resolved


def default_languages(available: tuple[str, ...]) -> list[str]:
    return [l for l in ("fr-FR", "en-US") if l in available] or list(available[:2])


# --------------------------------------------------------------------------- #
# Reconnaissance
# --------------------------------------------------------------------------- #

def tokens_to_text(tokens: list) -> str:
    """Reconstitue le texte ligne par ligne à partir des jetons Vision.

    ``tokens`` = [(texte, confiance, (x, y, largeur, hauteur)), ...] avec des
    coordonnées normalisées 0..1, origine en bas à gauche.
    """
    items = [{"text": t, "x": x, "cy": y + h / 2, "h": h} for t, _conf, (x, y, w, h) in tokens]
    if not items:
        return ""
    heights = sorted(t["h"] for t in items)
    tol = heights[len(heights) // 2] * 0.6

    items.sort(key=lambda t: (-t["cy"], t["x"]))
    lines: list[list[dict]] = []
    for tok in items:
        # comparaison au centre moyen de la ligne : évite la dérive en escalier
        if lines:
            line = lines[-1]
            centre = sum(t["cy"] for t in line) / len(line)
            if abs(tok["cy"] - centre) <= tol:
                line.append(tok)
                continue
        lines.append([tok])

    out = []
    for line in lines:
        line.sort(key=lambda t: t["x"])
        text = ""
        for tok in line:
            word = tok["text"]
            if not text:
                text = word
            elif _PUNCT_NO_SPACE.match(word):
                text += word
            else:
                text += " " + word
        out.append(text)
    return "\n".join(out)


def ocr_image(image: Image.Image, languages: list[str]) -> str:
    vision = _vision()
    tokens = vision.OCR(image, language_preference=languages, detail=True).recognize()
    return tokens_to_text(tokens or [])


# --------------------------------------------------------------------------- #
# Prétraitement d'image
# --------------------------------------------------------------------------- #

def remove_background(img: Image.Image) -> Image.Image:
    """Fond blanc pur : contraste automatique puis seuillage."""
    gray = ImageOps.autocontrast(img.convert("L"))
    return gray.point(lambda x: 255 if x > 170 else 0).convert("RGB")


def clean_page(img: Image.Image) -> Image.Image:
    """Réduction du bruit (taches, poussière) + contraste + netteté."""
    cleaned = img.convert("L").filter(ImageFilter.MedianFilter(3))
    cleaned = ImageOps.autocontrast(cleaned)
    return cleaned.filter(ImageFilter.SHARPEN).convert("RGB")


def estimate_skew(img: Image.Image) -> float:
    """Angle (°, sens anti-horaire PIL) qui redresse les lignes de texte.

    Recherche grossière (±8°, pas 1°) puis fine (±1°, pas 0,25°) du maximum
    de variance de la projection horizontale : les lignes sont alors bien
    séparées par des interlignes blancs.
    """
    gray = img.convert("L")
    w, h = gray.size
    scale = min(1.0, 900 / max(w, h))
    if scale < 1.0:
        gray = gray.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.BILINEAR)

    def score(angle: float) -> float:
        rotated = gray.rotate(angle, resample=Image.BILINEAR, fillcolor=255)
        profile = np.asarray(rotated, dtype=np.float32).mean(axis=1)
        return float(np.var(profile))

    best_angle, best_score = 0.0, score(0.0)
    for step, span in ((1.0, 8.0), (0.25, 1.0)):
        centre = best_angle
        for angle in np.arange(centre - span, centre + span + 1e-9, step):
            s = score(float(angle))
            if s > best_score:
                best_score, best_angle = s, float(angle)
    return best_angle


def realign_page(img: Image.Image) -> Image.Image:
    angle = estimate_skew(img)
    if abs(angle) < 0.3:
        return img
    return img.rotate(angle, resample=Image.BICUBIC, fillcolor=(255, 255, 255) if img.mode == "RGB" else 255,
                      expand=True)


def apply_options(img: Image.Image, opts: dict) -> Image.Image:
    rotate = int(opts.get("rotate") or 0)
    if rotate:
        # PIL tourne dans le sens anti-horaire : on inverse pour un angle horaire
        img = img.rotate(-rotate, expand=True, fillcolor=(255, 255, 255) if img.mode == "RGB" else 255)
    if opts.get("deskew"):
        img = realign_page(img)
    if opts.get("clean"):
        img = clean_page(img)
    if opts.get("bg"):
        img = remove_background(img)
    return img


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #

def page_ranges(spec: str) -> list[tuple[int, int]]:
    """Valider les intervalles sans développer une plage potentiellement très longue."""
    ranges = []
    for part in spec.split(","):
        if not part.strip():
            continue
        match = re.fullmatch(r"\s*(\d{1,12})(?:\s*-\s*(\d{1,12}))?\s*", part)
        if not match:
            raise ValueError(f"Sélection de pages illisible « {part} ». Exemple valide : 1-3,5.")
        first, last = int(match[1]), int(match[2] or match[1])
        if min(first, last) < 1:
            raise ValueError("La numérotation des pages commence à 1.")
        ranges.append((min(first, last), max(first, last)))
    if not ranges:
        raise ValueError("Aucune page sélectionnée.")
    return ranges


def parse_pages(spec: Optional[str], total: int) -> list[int]:
    """Retourner les indices réels du document, ordonnés et sans doublon."""
    if spec is None or not spec.strip():
        return list(range(total))
    indices = set()
    for lo, hi in page_ranges(spec):
        indices.update(range(lo - 1, min(hi, total)))
    if not indices:
        raise ValueError(f"Aucune des pages sélectionnées ne figure dans ce document de {total} pages.")
    return sorted(indices)


def _page_text(page, languages, opts, dpi):
    if not opts.get("force"):
        textpage = page.get_textpage()
        try:
            text = textpage.get_text_bounded().strip()
        finally:
            textpage.close()
        if text:
            return text
    if not languages:
        raise OcrUnavailable("Cette page nécessite la reconnaissance d’image de macOS Vision.")
    scale = dpi / 72
    if page.get_width() * page.get_height() * scale ** 2 > 64_000_000:
        raise ValueError("Page trop grande à cette résolution. Réduisez le nombre de DPI.")
    bitmap = page.render(scale=scale)
    try:
        with bitmap.to_pil() as image:
            cleaned = apply_options(image, opts)
            try:
                return ocr_image(cleaned, languages)
            finally:
                if cleaned is not image:
                    cleaned.close()
    finally:
        bitmap.close()


def process_pdf(
    pdf_path: Path,
    languages: list[str],
    opts: dict,
    progress: Optional[Callable[[int, int], None]] = None,
) -> list[str]:
    """Texte de chaque page sélectionnée : couche texte intégrée, ou OCR si forcé/vide."""
    pdfium = _pdfium()
    dpi = int(opts.get("dpi") or DEFAULT_DPI)
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        indices = parse_pages(opts.get("pages"), len(doc))
        texts: list[str] = []
        for n, i in enumerate(indices, start=1):
            if progress:
                progress(n, len(indices))
            page = doc[i]
            try:
                texts.append(_page_text(page, languages, opts, dpi))
            except OcrUnavailable as exc:
                raise OcrUnavailable(f"Page {i + 1}. {exc}") from exc
            finally:
                page.close()
        return texts
    finally:
        doc.close()
