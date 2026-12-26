"""Tests de l'outil OCR : reconstitution des lignes, pages, prétraitement, API."""

from __future__ import annotations

import io
import time

import pytest
from PIL import Image, ImageDraw, ImageFont

from suite.ocr import engine
from suite.ocr.api import create_router

OCR_OK, OCR_REASON = engine.ocr_available()
needs_ocr = pytest.mark.skipif(not OCR_OK, reason=f"moteur OCR indisponible : {OCR_REASON}")


def test_tokens_to_text_lignes_et_ponctuation():
    tokens = [
        ("monde", 1.0, (0.30, 0.80, 0.10, 0.02)),
        ("Bonjour", 1.0, (0.10, 0.801, 0.15, 0.02)),
        ("!", 1.0, (0.41, 0.80, 0.01, 0.02)),
        ("Seconde", 1.0, (0.10, 0.70, 0.15, 0.02)),
        ("ligne", 1.0, (0.30, 0.70, 0.10, 0.02)),
    ]
    assert engine.tokens_to_text(tokens) == "Bonjour monde!\nSeconde ligne"
    assert engine.tokens_to_text([]) == ""


def test_parse_pages():
    assert engine.parse_pages(None, 5) == [0, 1, 2, 3, 4]
    assert engine.parse_pages("", 3) == [0, 1, 2]
    assert engine.parse_pages("1-3,5", 10) == [0, 1, 2, 4]
    assert engine.parse_pages("3-1", 10) == [0, 1, 2]  # plage inversée tolérée
    assert engine.parse_pages("2, 9-12", 10) == [1, 8, 9]
    with pytest.raises(ValueError):
        engine.parse_pages("a-b", 10)
    with pytest.raises(ValueError):
        engine.parse_pages("20", 10)


def test_normalize_languages_sans_sortie_brutale():
    available = ("de-DE", "en-GB", "en-US", "fr-FR")
    assert engine.normalize_languages(["fr", "en"], available) == ["fr-FR", "en-GB"]
    assert engine.normalize_languages(["fr_FR", "xx", ""], available) == ["fr-FR"]
    assert engine.normalize_languages([], available) == []  # plus de sys.exit
    assert engine.default_languages(available) == ["fr-FR", "en-US"]


def _text_page(angle: float = 0.0) -> Image.Image:
    img = Image.new("RGB", (900, 1100), "white")
    draw = ImageDraw.Draw(img)
    for i in range(14):
        y = 100 + i * 60
        draw.rectangle((100, y, 800, y + 18), fill="black")
    return img.rotate(angle, resample=Image.BICUBIC, fillcolor="white", expand=True)


def test_estimation_inclinaison():
    assert engine.estimate_skew(_text_page(3.0)) == pytest.approx(-3.0, abs=0.5)
    assert abs(engine.estimate_skew(_text_page(0.0))) < 0.3


def test_redressement_remplit_en_blanc():
    out = engine.apply_options(_text_page(4.0), {"deskew": True})
    corner = out.convert("RGB").getpixel((1, 1))
    assert corner == (255, 255, 255)  # ancien bug : coins remplis en rouge


def test_rotation_et_fond():
    img = Image.new("RGB", (200, 100), (240, 230, 200))
    out = engine.apply_options(img, {"rotate": 90, "bg": True})
    assert out.size == (100, 200)
    assert out.getpixel((50, 50)) == (255, 255, 255)


def _pdf_bytes(text: str) -> bytes:
    img = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 64)
    except OSError:
        font = ImageFont.load_default()
    draw.text((120, 200), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=150)
    return buf.getvalue()


def _wait(client, job, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = client.get(f"/api/ocr/jobs/{job}").json()
        if s["status"] != "running":
            return s
        time.sleep(0.3)
    raise AssertionError("tâche OCR trop longue")


def test_api_rejets_et_securite(router_client, tmp_path):
    c = router_client(create_router, tmp_path / "ocr")
    if not OCR_OK:
        assert c.get("/api/ocr/status").json()["available"] is False
        return
    r = c.post("/api/ocr/jobs", files=[("files", ("notes.txt", b"hello", "text/plain")),
                                       ("files", ("faux.pdf", b"pas un pdf", "application/pdf"))])
    assert r.status_code == 200
    s = _wait(c, r.json()["job"])
    assert s["status"] == "done"
    assert [x["name"] for x in s["results"]] == ["notes.txt", "faux.pdf"]
    assert all("error" in x for x in s["results"])
    assert c.post("/api/ocr/jobs", data={"rotate": "45"},
                  files=[("files", ("a.pdf", b"%PDF-1.4", "application/pdf"))]).status_code == 422
    assert c.post("/api/ocr/jobs", data={"pages": "x-y"},
                  files=[("files", ("a.pdf", b"%PDF-1.4", "application/pdf"))]).status_code == 422
    assert c.get("/api/ocr/download/..%2F..%2Fetc%2Fpasswd").status_code in (400, 404)
    assert c.get("/api/ocr/jobs/inconnu").status_code == 404


@needs_ocr
def test_api_ocr_bout_en_bout(router_client, tmp_path):
    c = router_client(create_router, tmp_path / "ocr")
    status = c.get("/api/ocr/status").json()
    assert status["available"] and "fr-FR" in status["languages"]
    pdf = _pdf_bytes("Traité d'orchestration")
    r = c.post("/api/ocr/jobs", data={"langs": "fr-FR", "output": "single"},
               files=[("files", ("Traité #1.pdf", pdf, "application/pdf")),
                      ("files", ("Traité #1.pdf", pdf, "application/pdf"))])
    s = _wait(c, r.json()["job"])
    assert s["status"] == "done", s
    names = [x["download"] for x in s["results"]]
    assert len(set(names)) == 2  # plus d'écrasement entre fichiers de même nom
    assert "orchestration" in s["results"][0]["text"].lower()
    from urllib.parse import quote
    d = c.get(f"/api/ocr/download/{quote(names[0])}")
    assert d.status_code == 200 and "orchestration" in d.text.lower()


@needs_ocr
def test_api_fusion(router_client, tmp_path):
    c = router_client(create_router, tmp_path / "ocr")
    r = c.post("/api/ocr/jobs", data={"output": "merge", "langs": "fr"},
               files=[("files", ("a.pdf", _pdf_bytes("Premier"), "application/pdf")),
                      ("files", ("b.pdf", _pdf_bytes("Second"), "application/pdf"))])
    s = _wait(c, r.json()["job"])
    assert s["results"][0]["download"] == s["results"][1]["download"]
    text = c.get(f"/api/ocr/download/{s['results'][0]['download']}").text
    assert "===== a.pdf" in text and "===== b.pdf" in text


def _text_pdf():
    """PDF minimal avec une couche texte, sans dépendance au moteur Vision."""
    content = b"BT /F1 14 Tf 40 400 Td (Essai de lecture) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 500] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    doc = b"%PDF-1.4\n"
    xref = b"xref\n0 6\n0000000000 65535 f \n"
    for i, body in enumerate(objects, 1):
        xref += b"%010d 00000 n \n" % len(doc)
        doc += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    return doc + xref + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % len(doc)


def test_pdf_text_only_zip_and_long_names(router_client, tmp_path, monkeypatch):
    import zipfile
    monkeypatch.setattr(engine, "ocr_available", lambda: (False, "Vision absent"))
    c = router_client(create_router, tmp_path / "ocr")
    status = c.get("/api/ocr/status").json()
    assert not status["available"] and status["text_layer"]
    item = ("files", ("É" * 140 + ".pdf", _text_pdf(), "application/pdf"))
    job = c.post("/api/ocr/jobs", files=[item, item]).json()["job"]
    result = _wait(c, job)
    assert result["status"] == "done", result
    assert [r["text"] for r in result["results"]] == ["Essai de lecture"] * 2
    download = c.get("/api/ocr/download/" + result["archive"])
    assert download.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(download.content)) as z:
        assert len(set(z.namelist())) == 2
        for name in z.namelist():
            assert z.read(name) == c.get("/api/ocr/download/" + name).content
    assert c.post("/api/ocr/jobs", files=[item], data={"force": "true"}).status_code == 503
    assert c.post("/api/ocr/jobs", files=[item], data={"output": "unknown"}).status_code == 422
    assert c.post("/api/ocr/reset").is_success
    assert c.get("/api/ocr/jobs/" + job).status_code == 404


def test_cancel_before_next_page(router_client, tmp_path, monkeypatch):
    import threading
    started, resume = threading.Event(), threading.Event()

    def process(path, languages, options, progress):
        progress(1, 2)
        started.set()
        assert resume.wait(8)
        progress(2, 2)
        pytest.fail("la seconde page ne doit pas être traitée")

    monkeypatch.setattr(engine, "ocr_available", lambda: (False, "Vision absent"))
    monkeypatch.setattr(engine, "process_pdf", process)
    c = router_client(create_router, tmp_path / "ocr")
    jid = c.post("/api/ocr/jobs", files={"files": ("test.pdf", _text_pdf())}).json()["job"]
    assert started.wait(5)
    try:
        assert c.post("/api/ocr/reset").status_code == 409
        assert c.post(f"/api/ocr/jobs/{jid}/cancel").is_success
    finally:
        resume.set()
    assert _wait(c, jid)["status"] == "cancelled"


def test_pages_bounded_by_document_and_cli(tmp_path, monkeypatch):
    from suite.ocr.__main__ import main
    assert engine.parse_pages("1-999999999", 2) == [0, 1]
    monkeypatch.setattr(engine, "ocr_available", lambda: (False, "Vision absent"))
    pdf = tmp_path / "page.PDF"
    pdf.write_bytes(_text_pdf())
    original = tmp_path / "page.txt"
    original.write_text("à conserver")
    assert main([str(tmp_path), str(pdf)]) == 0
    assert original.read_text() == "à conserver"
    assert (tmp_path / "page (2).txt").read_text().strip() == "Essai de lecture"
    assert main([str(pdf), "--per-page", "--pages", "1-10"]) == 0
    assert (tmp_path / "page_p001.txt").is_file()


def test_nettoyage_ponctuel():
    from PIL import Image
    from suite.ocr.engine import clean_page

    image = Image.new("RGB", (15, 15), "white")
    image.putpixel((7, 7), (0, 0, 0))
    assert clean_page(image).getpixel((7, 7)) == (255, 255, 255)


def test_export_concurrent_sans_ecrasement(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from suite.ocr import output

    def share(index):
        return output.write_text(tmp_path, "relevé", str(index))

    with ThreadPoolExecutor(max_workers=5) as pool:
        paths = list(pool.map(share, range(16)))
    assert len(set(paths)) == 16
    assert [path.read_text().strip() for path in paths] == list(map(str, range(16)))

    def volume_sans_liens(*args):
        raise OSError("liens physiques indisponibles")

    monkeypatch.setattr(output.os, "link", volume_sans_liens)
    assert share(17).name == "relevé (17).txt"
    assert len(list(tmp_path.iterdir())) == 17


def test_indisponibilite_du_traitement_liberation_puis_reprise(tmp_path, monkeypatch, router_client):
    import threading

    from suite.ocr import api

    start = threading.Thread.start

    def refuse_ocr(self):
        if self.name.startswith("ocr-"):
            raise RuntimeError("Indisponible")
        return start(self)

    c = router_client(create_router, tmp_path / "ocr")
    doc = {"files": ("test.pdf", _text_pdf())}
    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", refuse_ocr)
        m.setattr(api, "_warm", {"started": False})
        api.warm_up()
        assert not api._warm["started"]
        r = c.post("/api/ocr/jobs", files=doc)
        assert r.status_code == 503
        assert not list((tmp_path / "ocr/uploads").iterdir())
        assert c.post("/api/ocr/reset").status_code == 200
    job = c.post("/api/ocr/jobs", files=doc).json()["job"]
    assert _wait(c, job)["status"] == "done"
