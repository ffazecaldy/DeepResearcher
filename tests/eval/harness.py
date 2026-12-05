"""Runner dell'harness (Fase 1): esegue un caso del dataset OFFLINE e valuta
le attese. Nessuna rete: search/fetch dal corpus, LLM scriptati per fase,
DecisionEngine da corpus; tutto il resto (orchestrator, reader, gap checker,
writer, verifier, storage, provenance) e' il codice reale.

Metriche per caso (tutte calcolate in codice, app/eval/metrics.py):
  UCR merit / technical, citation precision, evidence coverage, latenza e
  token per fase, usage del run; piu' i controlli sulle attese del dataset
  (claim totali, nessun claim orfano, trappole con il verdict atteso, fatti
  ritrovati con la fonte attesa, fonti scartate, frasi non coperte).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
import unicodedata
from pathlib import Path

from app.config import Depth
from app.decision.base import DecisionRouter
from app.decision.llm_fallback import LLMDecisionEngine
from app.security import normalize_for_dedupe
from app.storage import Storage
from tests.eval.dataset_spec import QUERIES
from tests.eval.fakes import (CorpusDecisionEngine, CorpusFetcher, CorpusReaderLLM,
                              CorpusSearcher, CorpusVerifierLLM, CorpusWriterLLM,
                              GapLLM, PlanLLM, SilentLLM, UsageCounters,
                              load_corpus_docs)
from tests.support.factory import build_orchestrator, make_settings

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"
BASELINE_PATH = Path(__file__).resolve().parent / "baseline.json"
UNCOVERED_MARK = "non coperta da alcuna evidenza verificata"
_CASE_CACHE: dict[str, dict] = {}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    return "".join(ch for ch in s if not ch.isspace()).lower()


async def run_case(case: dict, tmp_path: Path, *, run_id: str | None = None,
                   cache: bool = True) -> dict:
    run_id = run_id or f"eval_{case['id']}"
    usage = UsageCounters()
    docs = load_corpus_docs(CORPUS_DIR, case, run_id)
    shared = SilentLLM(usage)
    settings = make_settings(tmp_path, report_language=case["lang"])
    storage = Storage(settings.db_path)
    decisions = DecisionRouter(CorpusDecisionEngine(docs),
                               LLMDecisionEngine(shared), storage=storage)
    orch, storage, _settings = build_orchestrator(
        tmp_path, settings=settings, storage=storage,
        llm_plan=PlanLLM(usage, case), llm_read=CorpusReaderLLM(usage, docs),
        llm_gap=GapLLM(usage), llm_write=CorpusWriterLLM(usage, case),
        llm_verify=CorpusVerifierLLM(usage, case), llm_shared=shared,
        searcher=CorpusSearcher(case), fetcher=CorpusFetcher(docs),
        decisions=decisions)
    t0 = time.perf_counter()
    # l'orchestrator scrive reports/ relativo alla CWD: il run gira nella tmp
    # del caso per non toccare la cartella del repo
    with contextlib.chdir(tmp_path):
        outcome = await orch.run(case["question"], case["lang"], Depth.RAPIDA,
                                  run_id, asyncio.Event())
    jp = Path(outcome.json_path) if outcome.json_path else None
    if jp is not None and not jp.is_absolute():
        outcome.json_path = str(tmp_path / jp)
    md_path = Path(outcome.markdown_path) if outcome.markdown_path else None
    if md_path is not None and not md_path.is_absolute():
        outcome.markdown_path = str(tmp_path / md_path)
    result = {
        "id": case["id"], "lang": case["lang"], "run_id": run_id,
        "status": outcome.status,
        "stop_reason": outcome.stats.get("stop_reason"),
        "wall_s": round(time.perf_counter() - t0, 3),
        "eval": outcome.stats.get("eval", {}),
        "usage_db": storage.usage_for_run(run_id),
        "llm_calls": outcome.stats.get("llm_calls"),
        "checks": check_case(case, storage, run_id, outcome),
        "traps": _trap_results(case, storage, run_id, outcome),
    }
    result["passed"] = all(v is not False for v in result["checks"].values())
    storage.close()  # Windows: la connessione aperta bloccherebbe la rimozione della tmp
    if cache:
        _CASE_CACHE[case["id"]] = result
    return result


def _rows(storage, run_id):
    claims = storage.claims_for_run(run_id)
    verifs = {v["claim_id"]: v for v in storage.verifications_for_run(run_id)}
    evidences = {e["id"]: e for e in storage.evidences_for_run(run_id)}
    sources = {s["id"]: s for s in storage.sources_for_run(run_id)}
    by_text = {c["text"]: c for c in claims}
    return claims, verifs, evidences, sources, by_text


def _ids(c) -> list[str]:
    try:
        return [str(x) for x in json.loads(c.get("evidence_ids_json") or "[]")]
    except ValueError:
        return []


def _fact_found(claim, quote_sub: str, url: str, verifs, evidences, sources) -> bool:
    v = verifs.get(claim["id"]) or {}
    if v.get("verdict") not in ("VERIFIED", "CORRECTED"):
        return False
    for eid in _ids(claim):
        ev = evidences.get(eid)
        if not ev or _norm(quote_sub) not in _norm(ev.get("quote") or ""):
            continue
        src = sources.get(ev.get("source_id")) or {}
        src_url = src.get("url_final") or src.get("url") or ""
        if normalize_for_dedupe(src_url) == normalize_for_dedupe(url):
            return True
    return False


def _trap_results(case, storage, run_id, outcome) -> list[dict]:
    _claims, verifs, _ev, _src, by_text = _rows(storage, run_id)
    out = []
    for t in case["expected"].get("traps", []):
        c = by_text.get(t["claim"])
        if t.get("dropped"):
            ok, actual = c is None, ("absent" if c is None else "present")
            reason = ""
        else:
            v = verifs.get(c["id"]) if c else None
            actual = (v or {}).get("verdict", "absent")
            reason = (v or {}).get("reason") or ""
            ok = actual == t["verdict"]
            if ok and t.get("reason_contains"):
                ok = t["reason_contains"] in reason
        out.append({"claim": t["claim"][:60], "expected": t.get("verdict", "dropped"),
                    "actual": actual, "xfail": bool(t.get("xfail")),
                    "status": ("ok" if ok else "FAIL") if not t.get("xfail")
                    else ("known-issue" if not ok else "unexpected-pass"),
                    "reason": reason[:140]})
    return out


def check_case(case, storage, run_id, outcome) -> dict:
    """Controlli deterministici sulle attese del caso (False = fallito)."""
    exp = case["expected"]
    checks: dict[str, bool | None] = {}
    claims, verifs, evidences, sources, _by_text = _rows(storage, run_id)
    checks["completed"] = outcome.status == "completed"
    checks["claims_count"] = len(claims) == exp["claims"]
    checks["no_orphan_claims"] = all(_ids(c) for c in claims) if claims else None
    checks["cited_evidences_exist"] = all(
        eid in evidences for c in claims for eid in _ids(c)) if claims else None
    md = (storage.report_for_run(run_id) or {}).get("markdown") or ""
    checks["uncovered_min"] = md.count(UNCOVERED_MARK) >= exp.get("uncovered_min", 0)
    for t in exp.get("traps", []):
        if t.get("xfail"):
            continue  # noto: registrato in traps[], non fa fallire
        c = next((x for x in claims if x["text"] == t["claim"]), None)
        if t.get("dropped"):
            ok = c is None
        else:
            v = verifs.get(c["id"]) if c else {}
            ok = bool(v) and v.get("verdict") == t["verdict"]
            if ok and t.get("reason_contains"):
                ok = t["reason_contains"] in (v.get("reason") or "")
            if ok and t.get("corrected_contains"):
                ok = (t["corrected_contains"] in (v.get("corrected_text") or "")
                      and t["corrected_contains"] in md)
        checks[f"trap:{t['claim'][:40]}"] = ok
    found = sum(1 for q, url in exp["facts"]
                if any(_fact_found(c, q, url, verifs, evidences, sources) for c in claims))
    checks["facts_recall"] = found == len(exp["facts"])
    events = storage.events_for_run(run_id)
    for reason, n in (exp.get("rejected") or {}).items():
        got = 0
        for e in events:
            if e["type"] == "source_rejected":
                try:
                    got += json.loads(e["payload_json"]).get("reason") == reason
                except ValueError:
                    pass
        checks[f"rejected:{reason}"] = got >= n
    # usage reale: delta del run, scritta nel DB e dentro report.json
    udb = storage.usage_for_run(run_id) or {}
    stats = outcome.stats
    checks["usage_delta_positive"] = bool(stats.get("llm_calls", 0) > 0)
    checks["usage_db_matches_stats"] = (
        udb.get("llm_calls") == stats.get("llm_calls")
        and udb.get("llm_tokens_in") == stats.get("llm_tokens_in"))
    checks["report_json_provenance"] = None  # compilato sotto se il report esiste
    # i tempi di fase devono essere durate reali (secondi), non perf_counter
    checks["timings_sane"] = all(0 <= float(r.get("s", 0)) < 30
                                 for r in stats.get("timings", [])) if stats.get("timings") else None
    if outcome.json_path:
        payload = json.loads(Path(outcome.json_path).read_text(encoding="utf-8"))
        checks["report_json_usage_nonzero"] = (payload.get("usage") or {}).get("llm_calls", 0) > 0
        checks["report_json_provenance"] = bool((payload.get("provenance") or {}).get("nodes"))
    return checks


def aggregate(results: list[dict]) -> dict:
    """Aggregato DETERMINISTICO (niente tempi) su tutti i casi: e' la baseline."""
    verdicts: dict[str, int] = {}
    claims = merit = technical = 0
    markers = owned = supported = unowned = 0
    cov = []
    calls: dict[str, int] = {}
    tokens: dict[str, int] = {}
    for r in results:
        ev = r.get("eval") or {}
        u = ev.get("unsupported_claim_rate") or {}
        claims += u.get("claims", 0)
        merit += u.get("merit_unsupported", 0)
        technical += u.get("technical_failed", 0)
        for k, v in (u.get("verdicts") or {}).items():
            verdicts[k] = verdicts.get(k, 0) + v
        cp = ev.get("citation_precision") or {}
        markers += cp.get("markers", 0)
        owned += cp.get("owned", 0)
        supported += cp.get("supported", 0)
        unowned += cp.get("unowned", 0)
        if (ev.get("evidence_coverage") or {}).get("covered_ratio") is not None:
            cov.append(ev["evidence_coverage"]["covered_ratio"])
        for step, agg in (ev.get("phase_latency") or {}).items():
            calls[step] = calls.get(step, 0) + int(agg.get("calls", 0))
            tokens[step] = tokens.get(step, 0) + int(agg.get("tokens_in", 0)) + int(agg.get("tokens_out", 0))

    def div(a, b):
        return round(a / b, 3) if b else None
    return {
        "cases": len(results),
        "claims": claims,
        "verdicts": dict(sorted(verdicts.items())),
        "merit_rate": div(merit, claims),
        "technical_rate": div(technical, claims),
        "citation_markers": markers,
        "citation_precision": div(supported, owned),
        "unowned_markers": unowned,
        "grounded_facts_failed": sum(1 for r in results if r["checks"].get("facts_recall") is False),
        "coverage_ratio_mean": round(sum(cov) / len(cov), 3) if cov else None,
        "phase_calls": dict(sorted(calls.items())),
        "phase_tokens": dict(sorted(tokens.items())),
    }


async def run_all(tmp_path: Path, ids: list[str] | None = None) -> list[dict]:
    out = []
    for i, case in enumerate(QUERIES):
        if ids and case["id"] not in ids:
            continue
        if case["id"] in _CASE_CACHE:
            out.append(_CASE_CACHE[case["id"]])
            continue
        sub = tmp_path / f"case_{i}_{case['id']}"
        sub.mkdir(parents=True, exist_ok=True)
        out.append(await run_case(case, sub))
    return out


def summary_lines(results: list[dict]) -> list[str]:
    lines = ["| caso | lang | claim | merit | tech | cit.prec | cov | esito |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        ev = r["eval"]
        u = ev.get("unsupported_claim_rate") or {}
        cp = ev.get("citation_precision") or {}
        cv = ev.get("evidence_coverage") or {}
        trap = ", ".join(f"{t['actual']}{'(xfail)' if t['xfail'] else ''}"
                         for t in r["traps"]) or "-"
        lines.append(f"| {r['id']} | {r['lang']} | {u.get('claims', 0)} | "
                     f"{u.get('merit_rate')} | {u.get('technical_rate')} | "
                     f"{cp.get('precision')} | {cv.get('covered_ratio')} | "
                     f"{'OK' if r['passed'] else 'FAIL'} {trap} |")
    a = aggregate(results)
    lines.append("")
    lines.append(f"Aggregato: {a['claims']} claim, merit_rate={a['merit_rate']}, "
                 f"technical_rate={a['technical_rate']}, citation_precision={a['citation_precision']} "
                 f"(unowned={a['unowned_markers']}), coverage_media={a['coverage_ratio_mean']}")
    return lines
