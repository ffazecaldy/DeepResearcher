"""Z.ai Web Search MCP (GLM Coding Plan): ricerca web tramite il server MCP
ufficiale ``https://api.z.ai/api/mcp/web_search_prime/mcp`` (Streamable HTTP:
JSON-RPC 2.0 su POST, risposte SSE o JSON).

Usa la STESSA chiave del piano gia' in ``DR_LLM_API_KEY`` e consuma i crediti
strumento del piano (1.2 per ricerca), NON il saldo pay-as-you-go dell'endpoint
REST ``/paas/v4/web_search`` ($0.01 per uso). Il tool si chiama
``web_search_prime`` (la documentazione cita ``webSearchPrime``: non esiste,
il server risponde "Tool not found").
"""
from __future__ import annotations

import asyncio
import json
import logging

import httpx

from app.clients.search.base import SearchApiError, SearchClient, _require_api_key
from app.models import SearchResultItem

log = logging.getLogger(__name__)

DEFAULT_ENDPOINT = "https://api.z.ai/api/mcp/web_search_prime/mcp"
_TOOL = "web_search_prime"
_MAX_QUERY_CHARS = 70  # raccomandato dal server
_RETRY_BACKOFF_S = 2.0
_MAX_ATTEMPTS = 2  # tentativo + 1 retry (429/5xx/timeout)


class _SessionExpired(Exception):
    pass


def _truncate_query(query: str) -> str:
    q = " ".join((query or "").split())
    if len(q) <= _MAX_QUERY_CHARS:
        return q
    cut = q[:_MAX_QUERY_CHARS].rsplit(" ", 1)[0]
    return cut or q[:_MAX_QUERY_CHARS]


def _parse_body(resp: httpx.Response) -> list[dict]:
    """Messaggi JSON-RPC da una risposta SSE (data: {...}) o JSON singolo."""
    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        out: list[dict] = []
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                chunk = line[5:].strip()
                if chunk:
                    try:
                        msg = json.loads(chunk)
                    except ValueError:
                        continue
                    if isinstance(msg, dict):
                        out.append(msg)
        return out
    if resp.status_code == 202 or not resp.text.strip():
        return []
    try:
        data = resp.json()
    except ValueError as exc:
        raise SearchApiError("zai: risposta non JSON") from exc
    if isinstance(data, dict):
        return [data]
    return [m for m in data if isinstance(m, dict)] if isinstance(data, list) else []


class ZaiWebSearchClient(SearchClient):
    name = "zai"

    def __init__(self, *, api_key: str, endpoint: str = DEFAULT_ENDPOINT,
                 location: str = "us", timeout_s: float = 40.0,
                 http: httpx.AsyncClient | None = None) -> None:
        _require_api_key(self.name, api_key)
        self._key = api_key
        self._endpoint = endpoint or DEFAULT_ENDPOINT
        self._location = location or "us"  # cn = regione cinese, us = resto del mondo
        self._http = http or httpx.AsyncClient(timeout=timeout_s)
        self._session: str | None = None
        self._init_lock = asyncio.Lock()

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self, with_session: bool = True) -> dict[str, str]:
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "Authorization": f"Bearer {self._key}"}
        if with_session and self._session:
            headers["Mcp-Session-Id"] = self._session
        return headers

    async def _post(self, payload: dict, *, with_session: bool = True
                    ) -> tuple[httpx.Response, list[dict]]:
        last = ""
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                resp = await self._http.post(self._endpoint, json=payload,
                                             headers=self._headers(with_session))
            except httpx.TimeoutException:
                last = "timeout"
            else:
                if resp.status_code in (401, 403):
                    raise SearchApiError("zai: invalid or missing API key (Coding Plan)")
                if resp.status_code in (400, 404) and with_session and self._session:
                    self._session = None  # sessione scaduta: si rifa' l'handshake
                    raise _SessionExpired()
                if resp.status_code == 429 or resp.status_code >= 500:
                    last = f"http {resp.status_code}"
                else:
                    return resp, _parse_body(resp)
            if attempt < _MAX_ATTEMPTS:
                await asyncio.sleep(_RETRY_BACKOFF_S)
        raise SearchApiError(f"zai: {last} (dopo {_MAX_ATTEMPTS} tentativi)")

    async def _ensure_session(self) -> None:
        async with self._init_lock:
            if self._session:
                return
            _resp, msgs = await self._post(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                            "clientInfo": {"name": "deepresearcher", "version": "0.1"}}},
                with_session=False)
            if not any(isinstance(m, dict) and "result" in m for m in msgs):
                raise SearchApiError("zai: handshake MCP senza risultato")
            # il server ritorna Mcp-Session-Id: va riinviato su ogni chiamata
            self._session = _resp.headers.get("mcp-session-id")
            await self._http.post(self._endpoint,
                                  json={"jsonrpc": "2.0",
                                        "method": "notifications/initialized"},
                                  headers=self._headers(True))

    async def _call(self, arguments: dict) -> dict:
        await self._ensure_session()
        payload = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                   "params": {"name": _TOOL, "arguments": arguments}}
        try:
            _resp, msgs = await self._post(payload)
        except _SessionExpired:
            await self._ensure_session()
            _resp, msgs = await self._post(payload)
        msg = next((m for m in msgs if m.get("id") == 2), None)
        if msg is None:
            raise SearchApiError("zai: nessuna risposta MCP al tools/call")
        if "error" in msg:
            err = msg["error"] or {}
            raise SearchApiError(
                f"zai: errore MCP {err.get('code')}: {str(err.get('message'))[:160]}")
        return msg.get("result") or {}

    async def search(self, query: str, max_results: int) -> list[SearchResultItem]:
        """Una ricerca web via ``web_search_prime``; risultati nell'ordine del server."""
        result = await self._call({
            "search_query": _truncate_query(query),
            "location": self._location,
            "search_recency_filter": "noLimit",
            "content_size": "medium",
        })
        if result.get("isError"):
            raise SearchApiError("zai: tool web_search_prime in errore")
        text = "".join(
            item.get("text") or ""
            for item in (result.get("content") or [])
            if isinstance(item, dict) and item.get("type", "text") == "text")
        rows = _decode_rows(text)
        out: list[SearchResultItem] = []
        for i, r in enumerate(rows):
            if not isinstance(r, dict):
                continue
            url = str(r.get("link") or r.get("url") or "").strip()
            if not url:
                continue
            out.append(SearchResultItem(
                query_id="", url=url, title=str(r.get("title") or "").strip(),
                snippet=str(r.get("content") or "").strip(), position=i))
        return out[:max_results]


def _decode_rows(text: str) -> list:
    """Il server MCP DOPPIA la serializzazione: ``text`` e' il JSON di una
    stringa JSON che contiene l'array dei risultati. Si decodifica finche'
    esce una stringa; dizionari con una lista dentro (results/search_result)
    vengono spacchettati; qualsiasi altra forma -> lista vuota."""
    data: object = None
    try:
        data = json.loads(text) if text.strip() else []
        for _ in range(3):
            if isinstance(data, str):
                data = json.loads(data)
    except ValueError as exc:
        raise SearchApiError("zai: contenuto del tool non JSON") from exc
    if isinstance(data, dict):
        for key in ("search_result", "results", "data", "items"):
            if isinstance(data.get(key), list):
                return data[key]
        return []
    return data if isinstance(data, list) else []


__all__ = ["ZaiWebSearchClient", "DEFAULT_ENDPOINT"]
