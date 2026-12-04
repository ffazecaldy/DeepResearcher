"""Fake deterministici per l'evaluation harness (tests/eval).

- Corpus offline: documenti caricati dai fixture di tests/eval/corpus e passati
  per l'estrazione REALE (extract_html / extract_pdf), con gli stessi status,
  content_hash e identity_key del Fetcher. Nessuna rete.
- LLM scriptato per fase: ogni fase risponde dal dataset; i contatori d'uso
  (chiamate, token) sono condivisi e stimati come il client reale quando il
  provider non riporta l'usage (~4 caratteri per token), cosi' i delta per
  fase e per run dell'orchestrator vengono esercitati davvero.
- DecisionEngine da corpus: rilevanza / tipo / qualita' dichiarati dal dataset
  per URL (lo stato contiene "DOCUMENT (url):").
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from app.agent.fetcher import (content_fingerprint, ensure_dynamic_meta,
                               identity_keys, set_dynamic_meta)
from app.extraction.extract import extract_html
from app.extraction.pdf import extract_pdf
from app.models import (DecisionKind, DecisionResult, FetchStatus,
                        FetchedDocument, SearchResultItem)
from tests.fakes import FakeLLMClient


def estimate_tokens(text: str) -> int:
    """Stima identica al fallback del client reale (app/clients/llm/base.py)."""
    return len(text) // 4


class UsageCounters:
    """Contatori d'uso condivisi da tutti i client fake di un run."""

    def __init__(self) -> None:
        self.llm_calls = 0
        self.tokens_in = 0
        self.tokens_out = 0

    def snapshot(self) -> tuple[int, int, int]:
        return (self.llm_calls, self.tokens_in, self.tokens_out)


class EvalLLM(FakeLLMClient):
    """FakeLLMClient con contatori d'uso: registra ogni chiamata, stima i token
    e delega la risposta a ``respond`` (sottoclasse per fase)."""

    def __init__(self, usage: UsageCounters):
        super().__init__([])
        self.usage = usage

    @property
    def llm_calls(self) -> int:
        return self.usage.llm_calls

    @property
    def tokens_in(self) -> int:
        return self.usage.tokens_in

    @property
    def tokens_out(self) -> int:
        return self.usage.tokens_out

    def respond(self, system: str, user: str) -> str:
        raise NotImplementedError

    async def complete(self, system: str, user: str, *, max_tokens=None,
                       temperature=None, force_json: bool = False) -> str:
        self.calls.append({"system": system, "user": user,
                           "max_tokens": max_tokens, "temperature": temperature,
                           "force_json": force_json})
        out = self.respond(system, user)
        self.usage.llm_calls += 1
        self.usage.tokens_in += estimate_tokens(system) + estimate_tokens(user)
        self.usage.tokens_out += estimate_tokens(out)
        return out


class SilentLLM(EvalLLM):
    """Client dell'orchestrator (query generator) e del fallback LLM delle
    decisioni: in un run a ciclo singolo non deve mai essere chiamato."""

    def respond(self, system: str, user: str) -> str:
        raise AssertionError("SilentLLM: chiamata LLM non scriptata")


class PlanLLM(EvalLLM):
    def __init__(self, usage: UsageCounters, case: dict):
        super().__init__(usage)
        self.plan = {"title": case["title"], "language": case["lang"],
                     "subquestions": [{"subquestion_id": s["id"], "text": s["text"]}
                                      for s in case["subquestions"]],
                     "queries": [{"subquestion_id": q["subquestion_id"], "text": q["text"]}
                                 for q in case["queries"]]}

    def respond(self, system: str, user: str) -> str:
        return json.dumps(self.plan, ensure_ascii=False)


class GapLLM(EvalLLM):
    """Gap check: nessuna contraddizione, nessuna nuova query (la copertura e'
    decisa in codice)."""

    def respond(self, system: str, user: str) -> str:
        return json.dumps({"contradictions": [], "new_queries": []})


_EXT_RE = re.compile(r"<external_web_content>\n(.*?)\n</external_web_content>", re.DOTALL)
_SQ_RE = re.compile(r"^SQ: (.*)$", re.MULTILINE)
_EV_RE = re.compile(r"^EV: (.*)$", re.MULTILINE)
_CLAIM_RE = re.compile(r"^C: (.*)$", re.MULTILINE)
_STATE_URL_RE = re.compile(r"DOCUMENT \(([^)]+)\)")
_DEFAULT_VERDICT = {"verdict": "VERIFIED", "support": "supported",
                    "cause": None, "reason": "quote matches"}
_DEFAULT_RECHECK = {"verdict": "VERIFIED", "support": "supported",
                    "cause": None, "reason": "recheck ok"}


class CorpusReaderLLM(EvalLLM):
    """Risponde con le evidenze dichiarate dal dataset per il documento che
    contiene il chunk (il chunk e' una porzione del testo del documento)."""

    def __init__(self, usage: UsageCounters, docs: list[dict]):
        super().__init__(usage)
        self.docs = docs

    def respond(self, system: str, user: str) -> str:
        m = _EXT_RE.search(user)
        chunk = m.group(1) if m else ""
        sq = _SQ_RE.search(user)
        sq_text = sq.group(1).strip() if sq else ""
        for d in self.docs:
            if chunk and chunk in d["doc"].text:
                evs = [e for e in d["ev"]
                       if not e.get("sq") or e["sq"] == sq_text]
                return json.dumps({"evidences": [{"claim": e["claim"], "quote": e["quote"]}
                                                 for e in evs]}, ensure_ascii=False)
        return json.dumps({"evidences": []})


class CorpusWriterLLM(EvalLLM):
    """Report e claim dichiarati dal dataset; gli evidence_id sono risolti
    dal prompt (claim dell'evidenza -> evidence_id). Un claim che referencia
    un'evidenza assente resta senza id e viene scartato dal Writer (trappola
    \"claim senza evidenza\")."""

    def __init__(self, usage: UsageCounters, case: dict):
        super().__init__(usage)
        self.writer = case["writer"]

    def respond(self, system: str, user: str) -> str:
        m = _EV_RE.search(user)
        try:
            ev_json = json.loads(m.group(1)) if m else []
        except ValueError:
            ev_json = []
        by_claim = {e["claim"]: e["evidence_id"] for e in ev_json if isinstance(e, dict)}
        claims = []
        for c in self.writer["claims"]:
            ids = [by_claim[x] for x in c.get("evidence", []) if x in by_claim]
            claims.append({"citation_no": 0, "text": c["text"], "evidence_ids": ids,
                           "hedged": bool(c.get("hedged", False))})
        return json.dumps({"title": self.writer["title"],
                           "markdown": self.writer["markdown"], "claims": claims},
                          ensure_ascii=False)


class CorpusVerifierLLM(EvalLLM):
    """Verdetto scriptato per testo del claim (default VERIFIED+supported):
    le guardie deterministiche del verifier devono scattare da sole."""

    def __init__(self, usage: UsageCounters, case: dict):
        super().__init__(usage)
        self.verdicts = case.get("verifier", {})

    def respond(self, system: str, user: str) -> str:
        if "SECOND VERIFICATION" in user:
            return json.dumps(self.verdicts.get("__recheck__", _DEFAULT_RECHECK))
        m = _CLAIM_RE.search(user)
        spec = self.verdicts.get(m.group(1).strip()) if m else None
        return json.dumps(spec or _DEFAULT_VERDICT, ensure_ascii=False)


class CorpusSearcher:
    """Risultati di ricerca programmati dal dataset: testo query -> URL."""

    name = "corpus"

    def __init__(self, case: dict):
        self.map = {q["text"]: list(q["urls"]) for q in case["queries"]}

    async def run_queries(self, queries, max_pages_per_query):
        out = []
        for q in queries:
            for pos, url in enumerate(self.map.get(q.text, [])[:max_pages_per_query]):
                out.append(SearchResultItem(query_id=q.query_id, url=url,
                                            title=url, position=pos))
        return out

    async def aclose(self) -> None:
        pass


class CorpusFetcher:
    """Sostituisce il Fetcher (niente rete): un FetchedDocument per URL del
    corpus, con estrazione, status, content_hash e identity_key reali."""

    def __init__(self, docs: list[dict]):
        self.by_url = {d["doc"].url: d["doc"] for d in docs}

    async def fetch_all(self, items, budget=None, on_event=None) -> list[FetchedDocument]:
        out = []
        for it in items:
            doc = self.by_url.get(it.url)
            if on_event:
                on_event("source_queued", it.url)
                on_event("source_fetching", it.url)
            if budget is not None:
                try:
                    budget.consume_page()
                except Exception as exc:  # LimitReached: come il fetcher reale
                    d = FetchedDocument(url=it.url,
                                        fetch_status=FetchStatus.FETCH_FAILED,
                                        error=f"not fetched, {exc}")
                    ensure_dynamic_meta(d)
                    out.append(d)
                    continue
            if doc is None:
                d = FetchedDocument(url=it.url, fetch_status=FetchStatus.FETCH_FAILED,
                                    error="http 404")
                ensure_dynamic_meta(d)
                out.append(d)
            else:
                out.append(doc)
        return out

    async def aclose(self) -> None:
        pass


class CorpusDecisionEngine:
    """is_relevant / source_type / quality dal dataset, per URL del documento."""

    name = "fake"

    def __init__(self, docs: list[dict]):
        self.by_url = {d["doc"].url: d["spec"] for d in docs}

    async def decide(self, spec, state, *, subject_kind="", subject_id=""):
        return (await self.decide_many([spec], state, subject_kind=subject_kind,
                                       subject_id=subject_id))[0]

    async def decide_many(self, specs, state, *, subject_kind="", subject_id=""):
        m = _STATE_URL_RE.search(state or "")
        spec_doc = self.by_url.get(m.group(1)) if m else None
        out = []
        for s in specs:
            if s.kind == DecisionKind.BINARY:
                value = bool(spec_doc.get("relevant", True)) if spec_doc else False
            elif s.kind == DecisionKind.CHOICE:
                value = spec_doc.get("source_type", "news") if spec_doc else "other"
            else:
                value = int(spec_doc.get("quality", 2)) if spec_doc else 0
            out.append(DecisionResult(name=s.name, kind=s.kind, engine=self.name,
                                      value=value, confidence=0.9,
                                      subject_kind=subject_kind, subject_id=subject_id))
        return out


def load_corpus_docs(corpus_dir: Path, case: dict, run_id: str) -> list[dict]:
    """Materializza i FetchedDocument del caso dai fixture, passando per
    l'estrazione reale (HTML via trafilatura, PDF via pypdf)."""
    docs = []
    for spec in case["docs"]:
        fmt = spec.get("format", "html")
        path = corpus_dir / case["id"] / f"{spec['id']}.{fmt}"
        if fmt == "pdf":
            data = path.read_bytes()
            text = extract_pdf(data)
            meta: dict = {}
            content_type, byte_len = "application/pdf", len(data)
        else:
            html = path.read_text(encoding="utf-8")
            text, meta = extract_html(html, spec["url"])
            content_type, byte_len = "text/html", len(html.encode("utf-8"))
        # PDF: come il fetcher reale, nessun titolo/autore dall'estrazione
        title = (meta.get("title") or spec["title"]) if fmt != "pdf" else ""
        doc = FetchedDocument(
            source_id=f"src_{run_id[:12]}_{spec['id']}", url=spec["url"],
            final_url=spec["url"], domain=spec["domain"], title=title,
            text=text or "", http_status=200, content_type=content_type,
            byte_len=byte_len)
        if not doc.text.strip():
            doc.fetch_status, doc.error = FetchStatus.EXTRACTION_FAILED, "empty extraction"
        elif len(doc.text) < 200:
            doc.fetch_status = FetchStatus.PARTIAL_CONTENT
        else:
            doc.fetch_status = FetchStatus.SUCCESS
        if doc.fetch_status in (FetchStatus.SUCCESS, FetchStatus.PARTIAL_CONTENT):
            doc.content_hash = content_fingerprint(doc.text)
        ikey, ialias = identity_keys(meta, spec["url"], spec["url"])
        set_dynamic_meta(doc, "identity_key", ikey)
        set_dynamic_meta(doc, "identity_aliases", list(ialias))
        set_dynamic_meta(doc, "published_at_validated", bool(meta.get("published_at")))
        set_dynamic_meta(doc, "abstract_only", False)
        doc.published_at = meta.get("published_at")
        docs.append({"doc": doc, "spec": spec, "ev": spec.get("evidences", [])})
    return docs
