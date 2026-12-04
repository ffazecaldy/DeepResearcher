"""Evaluation harness (Fase 1): dataset bilingue offline + metriche di verifica.

Run:  .venv/Scripts/python.exe -m pytest tests/eval -q            # solo harness
      .venv/Scripts/python.exe -m pytest tests/ -m "not live"      # suite completa
      .venv/Scripts/python.exe tests/eval/run_eval.py              # report + baseline
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from tests.eval import harness
from tests.eval.dataset_spec import QUERIES
from tests.eval.fakes import load_corpus_docs

pytestmark = pytest.mark.eval


@pytest.fixture(autouse=True)
def _fast_cosmetic_sleep(monkeypatch):
    """Accorcia SOLO il sleep cosmetico di 0.8 s del writer (orchestrator): il
    tempo di fase non e' oggetto dell'harness in modo scriptato."""
    real = asyncio.sleep

    async def _sleep(delay, *args, **kwargs):
        return await real(0 if delay == 0.8 else delay, *args, **kwargs)

    monkeypatch.setattr(asyncio, "sleep", _sleep)


@pytest.mark.parametrize("case", QUERIES, ids=[c["id"] for c in QUERIES])
async def test_eval_case(case, tmp_path):
    result = await harness.run_case(case, tmp_path)
    failed = {k: v for k, v in result["checks"].items() if v is False}
    assert result["status"] == "completed", result
    assert not failed, {"failed_checks": failed, "traps": result["traps"],
                        "eval": result["eval"]}


async def test_dataset_shape_and_corpus_consistency():
    ids = [c["id"] for c in QUERIES]
    assert len(ids) == len(set(ids)) >= 16
    it = [c for c in QUERIES if c["lang"] == "it"]
    en = [c for c in QUERIES if c["lang"] == "en"]
    assert len(it) == len(en)
    traps = {t for c in QUERIES for t in map(_trap_kind, c["expected"]["traps"])}
    assert {"dropped", "numeric", "attribution", "population", "corrected", "thousands"} <= traps
    for case in QUERIES:
        assert len(case["subquestions"]) == 2
        # due fonti pertinenti su domini distinti per ogni sotto-domanda
        for sq in case["subquestions"]:
            domains = {d["domain"] for d in case["docs"]
                       if d["relevant"] and d["quality"] > 0
                       and any(e["sq"] == sq["text"] for e in d["evidences"])}
            assert len(domains) >= 2, (case["id"], sq["id"])
        assert any(not d["relevant"] for d in case["docs"]), case["id"]
        # corpus: ogni quote sopravvive all'estrazione reale (rigenera con build_corpus.py)
        for d in load_corpus_docs(harness.CORPUS_DIR, case, "chk"):
            for e in d["ev"]:
                assert harness._norm(e["quote"]) in harness._norm(d["doc"].text), (case["id"], d["spec"]["id"])
            assert d["doc"].fetch_status.value == "SUCCESS", (case["id"], d["spec"]["id"])


def _trap_kind(t: dict) -> str:
    if t.get("dropped"):
        return "dropped"
    if t.get("xfail"):
        return "thousands"
    rc = t.get("reason_contains") or t.get("corrected_contains") or ""
    return ("numeric" if "numeric" in rc else "attribution" if "fonte secondaria" in rc
            else "population" if "generico" in rc else "corrected")


async def test_aggregate_matches_baseline(tmp_path):
    """L'aggregato scriptato e' deterministico: deve coincidere con baseline.json
    (ricalcolata con run_eval.py --write-baseline dopo cambimenti intenzionali)."""
    results = await harness.run_all(tmp_path)
    agg = harness.aggregate(results)
    baseline = json.loads(harness.BASELINE_PATH.read_text(encoding="utf-8"))
    diff = {k: (baseline.get(k), agg.get(k)) for k in agg if baseline.get(k) != agg.get(k)}
    assert not diff, {"baseline_vs_actual": diff,
                      "hint": "se il cambio e' intenzionale: python tests/eval/run_eval.py --write-baseline"}


async def test_known_issues_are_registered(tmp_path):
    """Le trappole xfail (separatore migliaia) restano registrate come known-issue
    finche' la guardia numerica non viene corretta (Fase 4)."""
    results = await harness.run_all(tmp_path, ids=[c["id"] for c in QUERIES
                                                   if any(t.get("xfail") for t in c["expected"]["traps"])])
    known = [t for r in results for t in r["traps"] if t["xfail"]]
    assert known, "il dataset deve contenere almeno una trappola xfail"
    assert all(t["status"] in ("known-issue", "unexpected-pass") for t in known)
