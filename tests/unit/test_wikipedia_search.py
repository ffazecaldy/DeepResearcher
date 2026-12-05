"""Provider wikipedia: parsing dell'API MediaWiki, completamento da en, errori."""
from __future__ import annotations

import httpx
import pytest

from app.clients.search.base import SearchApiError, build_search_client
from app.clients.search.multi import parse_search_providers
from app.clients.search.wikipedia import WikipediaSearchClient
from app.config import SearchProvider, Settings


def _payload(*rows):
    return {"query": {"search": list(rows), "searchinfo": {"totalhits": len(rows)}}}


def _client(handler, lang="it"):
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return WikipediaSearchClient(lang=lang, user_agent="DeepResearcher/test", http=http)


async def _no_sleep(delay, *a, **k):
    return None


async def test_parses_results_and_tops_up_from_english_edition():
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        if "it.wikipedia.org" in str(request.url):
            return httpx.Response(200, json=_payload(
                {"title": "Deep learning", "pageid": 1,
                 "snippet": "Il <span class=\"searchmatch\">deep</span> learning è..."},
                {"title": "Rete neurale", "pageid": 2, "snippet": "b"}))
        return httpx.Response(200, json=_payload(
            {"title": "Deep learning", "pageid": 9, "snippet": "x"},   # titolo duplicato
            {"title": "Machine learning", "pageid": 10, "snippet": "y"}))

    c = _client(handler)
    out = await c.search("deep learning", 5)
    assert [i.title for i in out] == ["Deep learning", "Rete neurale", "Machine learning"]
    assert out[0].url == "https://it.wikipedia.org/?curid=1"
    assert out[0].snippet == "Il deep learning è..."
    assert out[2].url == "https://en.wikipedia.org/?curid=10"
    assert len(calls) == 2  # edizione principale + completamento
    await c.aclose()


async def test_editions_are_interleaved_and_deduped():
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        lang = "it" if "it.wikipedia.org" in str(request.url) else "en"
        return httpx.Response(200, json=_payload(
            *[{"title": f"Voce {lang} {i}", "pageid": (100 if lang == "en" else 0) + i + 1,
               "snippet": ""} for i in range(3)]))

    c = _client(handler)
    out = await c.search("q", 5)
    assert [i.title for i in out] == ["Voce it 0", "Voce en 0", "Voce it 1", "Voce en 1", "Voce it 2"]
    assert [i.url.split("//")[1].split(".")[0] for i in out] == ["it", "en", "it", "en", "it"]
    assert len(calls) == 2
    await c.aclose()


async def test_rate_limit_raises_after_retry(monkeypatch):
    monkeypatch.setattr("app.clients.search.base.asyncio.sleep", _no_sleep)
    attempts = {"n": 0}

    def handler(request):
        attempts["n"] += 1
        return httpx.Response(429, json={})

    c = _client(handler)
    with pytest.raises(SearchApiError):
        await c.search("q", 5)
    assert attempts["n"] == 2  # tentativo + 1 retry (plumbing condivisa)
    await c.aclose()


def test_build_client_from_settings_and_multi_parsing():
    s = Settings(search_provider="wikipedia", wikipedia_lang="it", _env_file=None)
    c = build_search_client(s)
    assert isinstance(c, WikipediaSearchClient)
    assert c.name == "wikipedia" and c.keyless is True and c._lang == "it"
    s2 = Settings(search_provider="duckduckgo", search_providers="wikipedia", _env_file=None)
    # DR_SEARCH_PROVIDERS e' la lista COMPLETA e ordinata dei provider della cascata
    # (vuota = solo il primario): serve per "duckduckgo,wikipedia" senza chiavi
    assert parse_search_providers(s2) == [SearchProvider.WIKIPEDIA]
    s3 = Settings(search_provider="tavily", search_providers="duckduckgo,wikipedia", _env_file=None)
    assert parse_search_providers(s3) == [SearchProvider.DUCKDUCKGO, SearchProvider.WIKIPEDIA]
