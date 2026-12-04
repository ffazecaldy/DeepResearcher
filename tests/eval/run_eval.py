"""CLI dell'evaluation harness (Fase 1).

Run:  .venv/Scripts/python.exe tests/eval/run_eval.py [--ids a,b] [--write-baseline]
                                                    [--out tests/eval/results/eval.json]
Scrive il report JSON (per caso + aggregato) e stampa la tabella markdown.
Con --write-baseline aggiorna tests/eval/baseline.json (l'aggregato e' quello
che test_aggregate_matches_baseline confronta: niente tempi, solo valori
deterministici in modo scriptato).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.eval import harness  # noqa: E402


async def _amain(args: argparse.Namespace) -> int:
    ids = [x.strip() for x in args.ids.split(",")] if args.ids else None
    with tempfile.TemporaryDirectory(prefix="dr_eval_") as tmp:
        results = await harness.run_all(Path(tmp), ids=ids)
    agg = harness.aggregate(results)
    report = {"generated_at": datetime.now().isoformat(timespec="seconds"),
              "mode": "scripted-offline", "aggregate": agg,
              "cases": [{k: v for k, v in r.items() if k != "eval"} | {
                  "eval": {k: v for k, v in r["eval"].items() if k != "phase_latency"}}
                        for r in results]}
    out = Path(args.out) if args.out else (Path(__file__).resolve().parent / "results"
                                           / f"eval_{datetime.now():%Y%m%d_%H%M%S}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n".join(harness.summary_lines(results)))
    print(f"\nreport: {out}")
    if args.write_baseline:
        harness.BASELINE_PATH.write_text(json.dumps(agg, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")
        print(f"baseline aggiornata: {harness.BASELINE_PATH}")
    failed = [r["id"] for r in results if not r["passed"]]
    if failed:
        print(f"casi FALLITI: {', '.join(failed)}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ids", default="", help="solo questi case id (separati da virgola)")
    ap.add_argument("--out", default="", help="percorso del report JSON")
    ap.add_argument("--write-baseline", action="store_true",
                    help="aggiorna tests/eval/baseline.json con l'aggregato")
    return asyncio.run(_amain(ap.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
