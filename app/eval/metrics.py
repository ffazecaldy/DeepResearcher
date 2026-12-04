"""Metriche di verifica di un run: funzioni PURE (nessuna I/O, nessuna LLM).

Sono la base dell'evaluation harness (tests/eval) e di stats["eval"] /
GET /api/runs/{id}/metrics. Non modificano Storage.metrics_for_run, il cui
schema e' congelato da test_metrics_for_run.

Unsupported Claim Rate (UCR): claim che il verifier non conferma come sono.
  - merit     = CORRECTED + REMOVED + WEAKENED (merito: frase piu' forte della
                fonte, popolazione allargata, numeri non in evidenza, ...)
  - technical = FAILED (verifica NON conclusa: errore provider, output non
                valido, frase non ritrovata) -- non e' un esito di merito
  - all       = merit + technical
Citation Precision: frazione dei marker [n] del report finale il cui claim
  owner (risolto per POSIZIONE con le stesse regole di
  citations.renumber_citations) ha verdict supportato: VERIFIED, oppure
  CORRECTED confermato dalla seconda verifica. I marker fuori da ogni span di
  claim sono 'unowned' (non attribuibili a un claim) e vengono contati a
  parte, mai scartati in silenzio.
Phase latency / tokens: da ctx.timings, righe {cycle, step, s, calls, tin, tout}
  dove calls/tin/tout sono i DELTA dei contatori LLM durante la fase.
"""
from __future__ import annotations

import json
from typing import Any, Iterable

VERDICTS = ("VERIFIED", "WEAKENED", "CORRECTED", "REMOVED", "FAILED")
# suffisso che il verifier appende al reason quando la formulazione corretta
# e' stata riverificata e confermata (app/agent/verifier.py, seconda verifica)
_RECHECK_OK = "confermata dalla seconda verifica"


def _field(obj: Any, name: str, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def verdict_of(claim: Any) -> str:
    v = str(_field(claim, "verdict", "") or "").upper()
    return v if v in VERDICTS else "FAILED"


def is_supported(claim: Any) -> bool:
    """Claim che il verifier conferma: VERIFIED, o CORRECTED la cui formulazione
    corretta e' passata la seconda verifica (CORRECTED senza conferma = no)."""
    v = verdict_of(claim)
    if v == "VERIFIED":
        return True
    if v == "CORRECTED":
        return _RECHECK_OK in str(_field(claim, "verdict_reason", "") or "")
    return False


def unsupported_claim_rate(claims: Iterable[Any]) -> dict[str, Any]:
    counts = {v: 0 for v in VERDICTS}
    claims = list(claims)
    for c in claims:
        counts[verdict_of(c)] += 1
    total = len(claims)
    merit = counts["CORRECTED"] + counts["REMOVED"] + counts["WEAKENED"]
    technical = counts["FAILED"]

    def rate(n: int) -> float | None:
        return round(n / total, 3) if total else None

    return {"claims": total, "verdicts": counts,
            "merit_unsupported": merit, "technical_failed": technical,
            "unsupported": merit + technical,
            "merit_rate": rate(merit), "technical_rate": rate(technical),
            "rate": rate(merit + technical)}


def citation_precision(markdown: str, claims: Iterable[Any]) -> dict[str, Any]:
    """Marker [n] del report finale -> claim owner (per posizione) -> verdict."""
    empty = {"markers": 0, "owned": 0, "supported": 0, "unsupported": 0,
             "unowned": 0, "precision": None, "unowned_ratio": None}
    claims = list(claims)
    if not markdown or not claims:
        return empty
    from app.agent.citations import _seen_order
    _md, _dropped, _by_no, spans, tokens, _seen = _seen_order(markdown, claims)
    owned = supported = unsupported = unowned = 0
    for t in tokens:
        owner = next((c for s, e, c in spans if s <= t.start() < e), None)
        if owner is None:
            unowned += 1
            continue
        owned += 1
        if is_supported(owner):
            supported += 1
        else:
            unsupported += 1
    n = len(tokens)
    return {"markers": n, "owned": owned, "supported": supported,
            "unsupported": unsupported, "unowned": unowned,
            "precision": round(supported / owned, 3) if owned else None,
            "unowned_ratio": round(unowned / n, 3) if n else None}


def phase_latency(timings: Iterable[dict]) -> dict[str, dict[str, float]]:
    """Aggregato per step delle righe di ctx.timings (secondi, chiamate, token)."""
    out: dict[str, dict[str, float]] = {}
    for row in timings or []:
        step = str(row.get("step") or "?")
        agg = out.setdefault(step, {"seconds": 0.0, "calls": 0, "tokens_in": 0,
                                    "tokens_out": 0, "rows": 0})
        agg["seconds"] += float(row.get("s") or 0.0)
        agg["calls"] += int(row.get("calls") or 0)
        agg["tokens_in"] += int(row.get("tin") or 0)
        agg["tokens_out"] += int(row.get("tout") or 0)
        agg["rows"] += 1
    for agg in out.values():
        agg["seconds"] = round(agg["seconds"], 2)
    return out


def evidence_coverage(subquestions: Iterable[Any], gap_status: dict) -> dict[str, Any]:
    """Copertura delle sotto-domande dall'ultimo gap status (deciso in codice:
    coperta = >=2 fonti indipendenti, parziale = 1)."""
    ids = [str(_field(s, "subquestion_id", None) or _field(s, "id", "") or "")
           for s in (subquestions or [])]
    total = len(ids)
    status = {str(k): str(v) for k, v in (gap_status or {}).items()}
    covered = sum(1 for i in ids if status.get(i) == "coperta")
    partial = sum(1 for i in ids if status.get(i) == "parziale")
    return {"plan_total": total, "covered": covered, "partial": partial,
            "unresolved": total - covered - partial,
            "covered_ratio": round(covered / total, 3) if total else None}


def usage_totals(usage_delta: Iterable[int]) -> dict[str, int]:
    d = tuple(usage_delta or (0, 0, 0))
    d = (tuple(d) + (0, 0, 0))[:3]
    return {"llm_calls": int(d[0]), "tokens_in": int(d[1]),
            "tokens_out": int(d[2]), "tokens_total": int(d[1]) + int(d[2])}


def summarize_run(*, markdown: str, claims: Iterable[Any], evidences: Iterable[Any],
                  subquestions: Iterable[Any], gap_status: dict,
                  timings: Iterable[dict], usage_delta: Iterable[int]) -> dict[str, Any]:
    """Snapshot delle metriche di verifica di un run (tutte calcolate in codice)."""
    claims = list(claims or [])
    evidences = list(evidences or [])
    return {
        "unsupported_claim_rate": unsupported_claim_rate(claims),
        "citation_precision": citation_precision(markdown or "", claims),
        "evidence_coverage": evidence_coverage(subquestions, gap_status),
        "evidences": len(evidences),
        "claims_without_evidence": sum(
            1 for c in claims if not (_field(c, "evidence_ids", None) or [])),
        "phase_latency": phase_latency(timings),
        "usage": usage_totals(usage_delta),
    }


def metrics_from_storage(storage: Any, run_id: str) -> dict[str, Any]:
    """Metriche complete di un run persistito: metrics_for_run (schema storico,
    invariato) + 'eval' da runs.limits_json; per i run precedenti alla Fase 1
    la sezione eval viene ricalcolata dalle righe persistite."""
    base = storage.metrics_for_run(run_id)
    run = storage.get_run(run_id) or {}
    try:
        stats = json.loads(run.get("limits_json") or "{}")
    except ValueError:
        stats = {}
    ev = dict(stats.get("eval") or {})
    if not ev:
        ev = _eval_from_rows(storage, run_id)
    return {**base, "eval": ev}


def _eval_from_rows(storage: Any, run_id: str) -> dict[str, Any]:
    from app.models import ReportClaim
    report = storage.report_for_run(run_id) or {}
    verifs: dict[str, dict] = {}
    for v in storage.verifications_for_run(run_id):  # ORDER BY id: l'ultima vince
        verifs[v.get("claim_id")] = v
    claims: list[ReportClaim] = []
    for row in storage.claims_for_run(run_id):
        v = verifs.get(row.get("id")) or {}
        try:
            eids = [str(x) for x in json.loads(row.get("evidence_ids_json") or "[]")]
        except ValueError:
            eids = []
        verdict = v.get("verdict")
        claims.append(ReportClaim(
            claim_id=row["id"], text=row.get("text") or "",
            citation_no=int(row.get("citation_no") or 0), evidence_ids=eids,
            final_citation_no=row.get("final_citation_no"),
            verdict=verdict if verdict in VERDICTS else None,
            verdict_reason=v.get("reason"), corrected_text=v.get("corrected_text")))
    sqs = storage.subquestions_for_run(run_id)
    return {
        "unsupported_claim_rate": unsupported_claim_rate(claims),
        "citation_precision": citation_precision(report.get("markdown") or "", claims),
        "claims_without_evidence": sum(1 for c in claims if not c.evidence_ids),
        "evidences": len(storage.evidences_for_run(run_id)),
        "evidence_coverage": evidence_coverage(sqs, _last_gap_status(storage, run_id)),
        "phase_latency": {}, "usage": usage_totals(None),
    }


def _last_gap_status(storage: Any, run_id: str) -> dict:
    for row in reversed(storage.events_for_run(run_id)):
        if row.get("type") == "cycle_registry":
            try:
                gs = json.loads(row.get("payload_json") or "{}").get("gap_status")
            except ValueError:
                continue
            if isinstance(gs, dict) and gs:
                return gs
    return {}
