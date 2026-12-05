"""Rilevamento lingua condiviso e stagger delle query per provider keyless."""
from __future__ import annotations

import pytest

from app.agent.searcher import Searcher
from app.clients.search.base import SearchClient
from app.clients.search.multi import MultiProviderSearchClient
from app.config import Settings
from app.lang_check import detect_language, language_name
from app.limits import DiskCache
from app.models import GeneratedQuery, SearchResultItem


@pytest.fixture(autouse=True)
def _fake_dns(monkeypatch):
    """Niente DNS reale nei test: ogni host resolve su un IP pubblico."""
    monkeypatch.setattr("app.security._DNS_RESOLVER", lambda host: ["93.184.216.34"])


@pytest.mark.parametrize("question, expected", [
    # la domanda del run reale classificata "en" dalla vecchia euristica
    ("miglior metodo per studiare reti neurali e deep learning", "it"),
    ("migliori libri per migliorare concentrazione e focus", "it"),
    ("come faccio a diventare chimicamente attratto dallo studio?", "it"),
    ("Chi ha brevettato il telefono e in che anno?", "it"),
    ("Qual è la capitale dell'Australia?", "it"),
    ("quanta vitamina D al giorno per un adulto sano?", "it"),
    ("What is the capital of Australia, why was it chosen?", "en"),
    ("How much vitamin D per day does a healthy adult need?", "en"),
    ("When did the Berlin Wall fall?", "en"),
    ("deep learning roadmap", "en"),
])
def test_detect_language(question, expected):
    assert detect_language(question) == expected


def test_language_name():
    assert language_name("it") == "italiano"
    assert language_name("en-US") == "inglese"
    assert language_name("") == "italiano"
    assert language_name("de") == "de"


class _KeylessClient(SearchClient):
    name = "fake"
    keyless = True
    fail_on: str | None = None

    def __init__(self):
        self.order: list[str] = []

    async def search(self, query: str, max_results: int) -> list[SearchResultItem]:
        self.order.append(query)
        if query == self.fail_on:
            raise RuntimeError("http 403")
        # dominio diverso per query: il cap per-dominio del Searcher non scarta nulla
        return [SearchResultItem(query_id="", url=f"https://site{len(self.order)}.org/x",
                                 title="t")]


class _KeyedClient(_KeylessClient):
    keyless = False


def _queries(n: int) -> list[GeneratedQuery]:
    return [GeneratedQuery(query_id=f"q{i}", subquestion_id="sq1", text=f"query {i}")
            for i in range(n)]


async def test_keyless_provider_runs_queries_sequentially_with_stagger(tmp_path, monkeypatch):
    sleeps: list[float] = []

    async def _sleep(delay, *a, **k):
        sleeps.append(delay)

    monkeypatch.setattr("app.agent.searcher.asyncio.sleep", _sleep)
    client = _KeylessClient()
    settings = Settings(db_path=tmp_path / "t.db", cache_dir=tmp_path / "c",
                        cache_enabled=False, _env_file=None, search_stagger_s=1.0)
    s = Searcher(client, DiskCache(tmp_path / "c", False), settings)
    out = await s.run_queries(_queries(4), 5)
    assert client.order == ["query 0", "query 1", "query 2", "query 3"]  # in sequenza
    assert sleeps == [1.0, 1.0, 1.0]  # una pausa tra una query e l'altra
    assert len(out) == 4


async def test_keyed_provider_stays_parallel(tmp_path, monkeypatch):
    async def _sleep(delay, *a, **k):
        raise AssertionError("nessuno stagger per provider con API key")

    monkeypatch.setattr("app.agent.searcher.asyncio.sleep", _sleep)
    client = _KeyedClient()
    settings = Settings(db_path=tmp_path / "t.db", cache_dir=tmp_path / "c",
                        cache_enabled=False, _env_file=None, search_stagger_s=1.0)
    s = Searcher(client, DiskCache(tmp_path / "c", False), settings)
    out = await s.run_queries(_queries(3), 5)
    assert len(out) == 3


async def test_keyless_query_failure_is_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr("app.agent.searcher.asyncio.sleep", _no_sleep)
    client = _KeylessClient()
    client.fail_on = "query 1"
    settings = Settings(db_path=tmp_path / "t.db", cache_dir=tmp_path / "c",
                        cache_enabled=False, _env_file=None)
    s = Searcher(client, DiskCache(tmp_path / "c", False), settings)
    out = await s.run_queries(_queries(3), 5)
    assert client.order == ["query 0", "query 1", "query 2"]  # la query fallita non ferma le altre
    assert len(out) == 2


async def _no_sleep(delay, *a, **k):
    return None


def test_multi_client_is_keyless_if_any_provider_is():
    multi = MultiProviderSearchClient([_KeyedClient(), _KeylessClient()])
    assert multi.keyless is True
    assert MultiProviderSearchClient([_KeyedClient()]).keyless is False
