"""OCR de PDF en ligne de commande.

    python -m suite.ocr document.pdf                  # -> document.txt à côté du PDF
    python -m suite.ocr ./scans -o ./sortie -l fr de  # dossier entier (récursif)
    python -m suite.ocr doc.pdf --pages 1-3 --per-page --force --deskew
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import engine
from .output import write_text


def collect_pdfs(inputs: list[str]) -> list[Path]:
    pdfs: list[Path] = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            pdfs.extend(sorted(q for q in p.rglob("*") if q.is_file() and q.suffix.lower() == ".pdf"))
        elif p.is_file() and p.suffix.lower() == ".pdf":
            pdfs.append(p)
        else:
            raise SystemExit(f"Fichier absent ou format autre que PDF : {p}")
    if not pdfs:
        raise SystemExit("Aucun PDF trouvé.")
    return list(dict.fromkeys(p.resolve() for p in pdfs))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m suite.ocr", description="OCR de PDF vers texte (.txt)")
    ap.add_argument("inputs", nargs="+", help="fichiers PDF et/ou dossiers")
    ap.add_argument("-l", "--lang", nargs="+", default=["fr", "en"], help="langues (défaut : fr en)")
    ap.add_argument("-o", "--out", default=None, help="dossier de sortie (défaut : à côté du PDF)")
    ap.add_argument("--dpi", type=int, default=engine.DEFAULT_DPI, help="résolution de rendu (défaut : 300)")
    ap.add_argument("--pages", default=None, help="sélection, ex. 1-3,5")
    ap.add_argument("--per-page", action="store_true", help="un .txt par page")
    ap.add_argument("--force", action="store_true", help="ignorer la couche texte intégrée")
    ap.add_argument("--deskew", action="store_true", help="redresser les pages")
    ap.add_argument("--clean", action="store_true", help="nettoyer les pages")
    args = ap.parse_args(argv)

    ok, reason = engine.ocr_available()
    if not 72 <= args.dpi <= 600:
        ap.error("La résolution doit être comprise entre 72 et 600 DPI.")
    if not ok and args.force:
        print(reason, file=sys.stderr)
        return 2
    languages = engine.normalize_languages(args.lang) if ok else []
    if ok and not languages:
        print("Aucune langue valide. Disponibles : " + ", ".join(engine.available_languages()), file=sys.stderr)
        return 2
    opts = {"pages": args.pages, "dpi": args.dpi, "force": args.force, "deskew": args.deskew, "clean": args.clean}

    failures = 0
    for pdf in collect_pdfs(args.inputs):
        out_dir = Path(args.out) if args.out else pdf.parent
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            texts = engine.process_pdf(pdf, languages, opts,
                                       lambda i, n, name=pdf.name: print(f"\r{name} : page {i}/{n}", end="", flush=True))
            print()
            if args.per_page:
                if args.pages:
                    with engine._pdfium().PdfDocument(str(pdf)) as doc:
                        pages = engine.parse_pages(args.pages, len(doc))
                else:
                    pages = range(len(texts))
                for num, text in zip(pages, texts):
                    write_text(out_dir, f"{pdf.stem}_p{num + 1:03d}", text)
            else:
                target = write_text(out_dir, pdf.stem, "\n\n".join(texts))
                print(f"  -> {target}")
        except Exception as exc:  # on continue avec les autres fichiers
            failures += 1
            print(f"\n{pdf.name} : ERREUR {exc}", file=sys.stderr)
            continue
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
