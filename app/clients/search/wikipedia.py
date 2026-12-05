"""Wikipedia search client: official MediaWiki API (keyless, ToS-friendly).

Fallback enciclopedico quando i provider keyless di web search (DuckDuckGo)
rate-limitano l'IP: ``GET {lang}.wikipedia.org/w/api.php?action=query&list=search``.
Wikimedia esige uno User-Agent descrittivo: gli UA da browser generici
ricevono 429. Fonti = solo voci di Wikipedia (nessuna fonte primaria): va
usato come rete di sicurezza, non come motore principale.
"""
from __future__ import annotations

import re
from itertools import zip_longest

import httpx

from app.clients.search.base import SearchApiError, SearchClient, _send_json
from app.models import SearchResultItem

_TAG_RE = re.compile(r"<[^>]+>")


class WikipediaSearchClient(SearchClient):
    """``action=query&list=search`` sull'edizione ``lang``; se restano meno di
    ``max_results`` voci si completa con l'edizione ``fallback_lang``."""

    name = "wikipedia"
    keyless = True  # API pubblica con rate-limit per client: rispetta lo stagger

    def __init__(self, lang: str = "it", *, user_agent: str,
                 fallback_lang: str = "en", timeout_s: float = 20.0,
                 http: httpx.AsyncClient | None = None) -> None:
        self._lang = (lang or "it").strip().lower()[:2] or "it"
        self._fallback = (fallback_lang or "en").strip().lower()[:2] or "en"
        self._http = http or httpx.AsyncClient(
            timeout=timeout_s,
            headers={"User-Agent": user_agent or "DeepResearcher/0.1",
                     "Accept": "application/json"})

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _search_lang(self, query: str, max_results: int,
                           lang: str) -> list[SearchResultItem]:
        data = await _send_json(
            self._http, method="GET",
            url=f"https://{lang}.wikipedia.org/w/api.php",
            client_name=self.name,
            params={"action": "query", "list": "search", "srsearch": query,
                    "srlimit": str(max(1, int(max_results))), "format": "json",
                    "srprop": "snippet|wordcount"})
        rows = (data.get("query") or {}).get("search") or []
        out: list[SearchResultItem] = []
        for i, r in enumerate(rows):
            if not isinstance(r, dict):
                continue
            title = str(r.get("title") or "").strip()
            pageid = r.get("pageid")
            if not title or not pageid:
                continue
            # ?curid= evita problemi di encoding del titolo; il fetcher segue il
            # redirect alla voce con la consueta ri-validazione dell'URL
            out.append(SearchResultItem(
                query_id="", url=f"https://{lang}.wikipedia.org/?curid={pageid}",
                title=title,
                snippet=_TAG_RE.sub("", str(r.get("snippet") or "")).strip(),
                position=i))
        return out

    async def search(self, query: str, max_results: int) -> list[SearchResultItem]:
        """Intercala l'edizione principale e quella di completamento (it, en, it,
        en...): il Searcher tiene al piu' max_pages_per_domain per dominio, cosi'
        passano voci di entrambe le edizioni invece delle prime N di una sola."""
        primary = await self._search_lang(query, max_results, self._lang)
        if self._fallback == self._lang:
            return primary[:max_results]
        try:
            extra = await self._search_lang(query, max_results, self._fallback)
        except SearchApiError:  # l'edizione principale ha risposto: basta quella
            extra = []
        seen: set[str] = set()
        out: list[SearchResultItem] = []
        for pair in zip_longest(primary, extra):
            for it in pair:
                if it is None or it.title in seen:
                    continue
                seen.add(it.title)
                out.append(it)
        return out[:max_results]


__all__ = ["WikipediaSearchClient"]
