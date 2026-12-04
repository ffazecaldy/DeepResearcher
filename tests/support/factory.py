"""Factory condivisa per costruire l'orchestrator con i fake (test ed eval).

Estrae il builder usato da tests/integration/test_pipeline_mock.py: componenti
reali (Planner, Reader, GapChecker, Writer, Verifier, DecisionRouter,
Storage SQLite, EventBus) con client iniettabili e template prompt minimi.
I test esistenti tengono il proprio `_build`: nessuna modifica richiesta.
"""
from __future__ import annotations

from pathlib import Path

from app.agent.gap_checker import GapChecker
from app.agent.orchestrator import Orchestrator
from app.agent.planner import Planner
from app.agent.reader import Reader
from app.agent.verifier import Verifier
from app.agent.writer import Writer
from app.config import Settings
from app.events.bus import EventBus
from app.storage import Storage

# Template minimi: solo i placeholder obbligatori. Reader e Verifier hanno
# etichette di riga (SQ:, C:, EV:) cosi' un LLM scriptato puo' rispondere in
# modo deterministico per chunk / claim / evidenze.
MINIMAL_PROMPTS = {
    "planner.txt": "S\n---SYSTEM---\n{question} {language} {max_subquestions}",
    "reader.txt": "S\n---SYSTEM---\nQ: {question}\nSQ: {subquestion}\n{external_content}",
    "gap_checker.txt": "S\n---SYSTEM---\n{question} {subquestions_json} {evidence_json}",
    "writer.txt": ("S\n---SYSTEM---\nQ: {question}\nL: {language}\n"
                   "EV: {evidence_json}\nSQ: {subquestions_json}"),
    "verifier.txt": "S\n---SYSTEM---\nQ: {question}\nC: {claim}\nE: {evidence_json}",
}


def make_settings(tmp_path: Path, **overrides) -> Settings:
    """Settings isolate dal .env reale, DB e cache in tmp."""
    return Settings(db_path=tmp_path / "t.db", cache_dir=tmp_path / "cache",
                    cache_enabled=False, _env_file=None, **overrides)


def write_minimal_prompts(prompts_dir: Path, templates: dict | None = None) -> Path:
    prompts_dir.mkdir(parents=True, exist_ok=True)
    for name, body in (templates or MINIMAL_PROMPTS).items():
        (prompts_dir / name).write_text(body, encoding="utf-8")
    return prompts_dir


def build_orchestrator(tmp_path: Path, *, settings: Settings | None = None,
                       llm_plan, llm_read, llm_gap, llm_write, llm_verify,
                       llm_shared, searcher, fetcher, decisions,
                       storage: Storage | None = None,
                       prompts_dir: Path | None = None):
    """Orchestrator reale con client iniettabili; ritorna (orch, storage, settings).

    Ogni fase ha il proprio client LLM (pattern di test_pipeline_mock);
    ``llm_shared`` e' il client visto dall'orchestrator (query generator e
    contatori d'uso).
    """
    settings = settings or make_settings(tmp_path)
    storage = storage or Storage(settings.db_path)
    bus = EventBus(persist=storage.add_event)
    prompts = write_minimal_prompts(prompts_dir or (tmp_path / "prompts"))
    orch = Orchestrator(
        settings, storage, bus, llm_shared, searcher, fetcher, decisions,
        Planner(llm_plan, prompts_dir=prompts),
        Reader(llm_read, prompts_dir=prompts),
        GapChecker(llm_gap, prompts_dir=prompts),
        Writer(llm_write, prompts_dir=prompts),
        Verifier(llm_verify, prompts_dir=prompts))
    return orch, storage, settings
