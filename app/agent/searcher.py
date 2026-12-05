"""Searcher: runs plan queries through a SearchClient with cache + dedup."""
from __future__ import annotations

import asyncio
import logging

from app.clients.search.base import SearchClient
from app.limits import DiskCache
from app.models import GeneratedQuery, SearchResultItem
from app.security import normalize_for_dedupe, strip_tracking, validate_public_http_url

log = logging.getLogger(__name__)


class Searcher:
    """Query fan-out: cached, parallel, SSRF-filtered, deduplicated."""

    def __init__(self, client: SearchClient, cache: DiskCache, settings):
        self._client = client
        self._cache = cache
        self._settings = settings

    def _cache_key(self, query: str, max_results: int) -> str:
        from app.limits import DiskCache
        return DiskCache._key(self._client.name, query, str(max_results))

    async def _run_one(self, query: GeneratedQuery,
                       max_results: int) -> list[SearchResultItem]:
        key = self._cache_key(query.text, max_results)
        cached = self._cache.get_json("search", key)
        if isinstance(cached, list):
            items = [SearchResultItem(**d) for d in cached]
        else:
            raw = await self._client.search(query.text, max_results)
            items = []
            for i, r in enumerate(raw):
                items.append(SearchResultItem(
                    query_id=query.query_id, url=r.url, title=r.title,
                    snippet=r.snippet, position=i,
                ))
            self._cache.set_json("search", key,
                                 [i.model_dump() for i in items])
        for it in items:
            it.query_id = query.query_id
        return items

    async def run_queries(self, queries: list[GeneratedQuery],
                          max_pages_per_query: int) -> list[SearchResultItem]:
        """Run all queries (parallel for keyed providers; sequential + stagger for
        keyless ones, which rate-limit by IP); per-query failures never crash the run."""
        if getattr(self._client, "keyless", False) and len(queries) > 1:
            results: list = []
            for i, q in enumerate(queries):
                if i and self._settings.search_stagger_s > 0:
                    await asyncio.sleep(self._settings.search_stagger_s)
                try:
                    results.append(await self._run_one(q, max_pages_per_query))
                except Exception as exc:  # noqa: BLE001 - isolata per query
                    results.append(exc)
        else:
            results = await asyncio.gather(
                *(self._run_one(q, max_pages_per_query) for q in queries),
                return_exceptions=True,
            )
        flat: list[SearchResultItem] = []
        for q, res in zip(queries, results):
            if isinstance(res, BaseException):
                log.warning("search failed for query %r: %s", q.text, res)
                continue
            flat.extend(res)

        out: list[SearchResultItem] = []
        seen: set[str] = set()
        domain_used: dict[str, int] = {}
        for item in flat:
            try:
                url = strip_tracking(item.url)
                validate_public_http_url(url,
                                         blocked_domains=self._settings.blocked_domains())
            except Exception as exc:  # unsafe/unparsable URL: drop
                log.debug("searcher: dropped URL %r (%s)", item.url, exc)
                continue
            item.url = url
            key = normalize_for_dedupe(url)
            if key in seen:
                continue
            # per-domain cap: more variety across sources (0 = unlimited)
            cap = getattr(self._settings, "max_pages_per_domain", 2)
            if cap:
                from urllib.parse import urlsplit
                d = (urlsplit(url).hostname or "?").lower()
                if domain_used.get(d, 0) >= cap:
                    log.debug("searcher: domain cap reached for %s: %s", d, url)
                    continue
                domain_used[d] = domain_used.get(d, 0) + 1
            seen.add(key)
            out.append(item)
        return out
