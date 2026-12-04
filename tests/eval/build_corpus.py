"""Genera il corpus offline del dataset (HTML/PDF) e lo valida.

Run:  .venv/Scripts/python.exe tests/eval/build_corpus.py          # genera + valida
      .venv/Scripts/python.exe tests/eval/build_corpus.py --check  # solo validazione

Ogni documento del dataset_spec viene renderizzato in
tests/eval/corpus/<case_id>/<doc_id>.html (o .pdf) e poi passato
dall'estrazione REALE (trafilatura / pypdf): ogni quote delle evidenze deve
sopravvivere nell'estrazione (match normalizzato, come fa il Reader) e il
testo deve superare la soglia SUCCESS del fetcher (200 caratteri).
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.eval.dataset_spec import QUERIES  # noqa: E402

CORPUS = Path(__file__).resolve().parent / "corpus"


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKC", s)
    return "".join(ch for ch in s if not ch.isspace()).lower()


def render_html(doc: dict, lang: str) -> str:
    t = html.escape(doc["title"])
    head = f'<meta charset="utf-8"><title>{t}</title>'
    if doc.get("doi"):
        head += (f'<meta name="citation_doi" content="{html.escape(doc["doi"])}">'
                 f'<meta name="citation_title" content="{t}">')
    if doc.get("date"):
        head += f'<meta name="dc.date" content="{html.escape(doc["date"])}">'
    nav = ('<nav><a href="/">Home</a> | <a href="/archivio">Archivio</a> | '
           '<a href="/contatti">Contatti</a></nav>')
    paras = "".join(f"<p>{html.escape(p)}</p>" for p in doc["body"])
    footer = f"<footer>© 2026 {html.escape(doc['domain'])}. Tutti i diritti riservati.</footer>"
    return (f'<!DOCTYPE html><html lang="{lang}"><head>{head}</head><body>{nav}'
            f'<article><h1>{t}</h1>{paras}</article>{footer}</body></html>')


def render_pdf(doc: dict) -> bytes:
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", size=14)
    pdf.multi_cell(0, 8, doc["title"])
    pdf.ln(3)
    pdf.set_font("Helvetica", size=11)
    for p in doc["body"]:
        pdf.multi_cell(0, 6, p)
        pdf.ln(3)
    return bytes(pdf.output())


def build(only_check: bool = False) -> int:
    from app.extraction.extract import extract_html
    from app.extraction.pdf import extract_pdf
    problems = 0
    n_docs = n_pdf = 0
    for case in QUERIES:
        out_dir = CORPUS / case["id"]
        out_dir.mkdir(parents=True, exist_ok=True)
        for doc in case["docs"]:
            fmt = doc.get("format", "html")
            path = out_dir / f"{doc['id']}.{fmt}"
            if not only_check:
                if fmt == "pdf":
                    path.write_bytes(render_pdf(doc))
                else:
                    path.write_text(render_html(doc, case["lang"]), encoding="utf-8")
            n_docs += 1
            n_pdf += fmt == "pdf"
            if fmt == "pdf":
                text = extract_pdf(path.read_bytes()) or ""
            else:
                text = extract_html(path.read_text(encoding="utf-8"), doc["url"])[0] or ""
            if len(text) < 200:
                print(f"KO  {case['id']}/{doc['id']}: testo estratto troppo corto ({len(text)})")
                problems += 1
            ntext = _norm(text)
            for i, ev in enumerate(doc["evidences"]):
                if _norm(ev["quote"]) not in ntext:
                    print(f"KO  {case['id']}/{doc['id']} ev{i}: quote non presente nell'estrazione")
                    problems += 1
    print(f"{'check' if only_check else 'build'}: {len(QUERIES)} casi, {n_docs} documenti "
          f"({n_pdf} PDF), problemi: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(build(only_check="--check" in sys.argv))
