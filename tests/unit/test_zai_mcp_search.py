"""Provider zai: client MCP (Streamable HTTP) del Web Search del Coding Plan."""
from __future__ import annotations

import json

import httpx
import pytest

from app.clients.search.base import SearchApiError, build_search_client
from app.clients.search.zai_mcp import ZaiWebSearchClient, _truncate_query
from app.config import Settings

ROWS = [{"title": f"Titolo {i}", "link": f"https://site{i}.org/x",
         "content": f"snippet {i}", "refer": f"ref_{i + 1}"} for i in range(10)]


def _sse(msg: dict, session: str | None = None) -> httpx.Response:
    headers = {"content-type": "text/event-stream;charset=UTF-8"}
    if session:
        headers["mcp-session-id"] = session
    return httpx.Response(200, headers=headers, text="event: message\ndata: " + json.dumps(msg) + "\n\n")


def _transport(state: dict, *, expire_first: bool = False):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") != "Bearer k":
            return httpx.Response(401)
        body = json.loads(request.content)
        state.setdefault("init", 0)
        if body.get("method") == "initialize":
            state["init"] += 1
            state["session"] = f"S{state['init']}"
            return _sse({"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2024-11-05"}},
                        session=state["session"])
        if body.get("method") == "notifications/initialized":
            state["notif"] = state.get("notif", 0) + 1
            return httpx.Response(202)
        if body.get("method") == "tools/call":
            if request.headers.get("Mcp-Session-Id") != state.get("session"):
                return httpx.Response(404)  # sessione scaduta
            if expire_first and not state.get("expired_once"):
                state["expired_once"] = True
                state["session"] = "S-rotated"  # il server ha ruotato la sessione
                return httpx.Response(404)
            state["calls"] = state.get("calls", 0) + 1
            state["args"] = body["params"]["arguments"]
            if state.get("rpc_error"):
                return _sse({"jsonrpc": "2.0", "id": 2, "error": {"code": -32603, "message": "boom"}})
            # come il server reale: text = JSON di una stringa JSON (doppia serializzazione)
            return _sse({"jsonrpc": "2.0", "id": 2, "result": {"content": [
                {"type": "text", "text": json.dumps(json.dumps(ROWS))}]}})
        return httpx.Response(400)

    return httpx.MockTransport(handler)


def _client(state: dict, **kw) -> ZaiWebSearchClient:
    http = httpx.AsyncClient(transport=_transport(state, **kw))
    return ZaiWebSearchClient(api_key="k", http=http)


async def test_search_parses_results_and_caps_to_max_results():
    state: dict = {}
    c = _client(state)
    out = await c.search("deep learning", 5)
    assert len(out) == 5
    assert out[0].url == "https://site0.org/x" and out[0].title == "Titolo 0"
    assert out[0].snippet == "snippet 0" and out[0].position == 0
    assert state["args"] == {"search_query": "deep learning", "location": "us",
                             "search_recency_filter": "noLimit", "content_size": "medium"}
    # seconda ricerca: sessione riusata, un solo handshake
    await c.search("reti neurali", 3)
    assert state["init"] == 1 and state["notif"] == 1 and state["calls"] == 2
    await c.aclose()


async def test_long_query_is_truncated_at_word_boundary():
    q = "miglior modo per studiare reti neurali e deep learning partendo da zero senza laurea"
    short = _truncate_query(q)
    assert len(short) <= 70 and q.startswith(short)
    assert q[len(short)] == " "  # taglio su confine di parola, mai a meta' parola
    assert short.endswith(" partendo da")  # "zero" non entra intero nei 70 caratteri
    state: dict = {}
    c = _client(state)
    await c.search(q, 5)
    assert state["args"]["search_query"] == short
    await c.aclose()


async def test_rpc_error_becomes_search_api_error():
    state: dict = {"rpc_error": True}
    c = _client(state)
    with pytest.raises(SearchApiError, match="-32603"):
        await c.search("q", 5)
    await c.aclose()


async def test_expired_session_triggers_one_rehandshake():
    state: dict = {}
    c = _client(state, expire_first=True)
    out = await c.search("q", 5)
    assert len(out) == 5 and state["init"] == 2  # handshake + re-handshake dopo 404
    await c.aclose()


def test_missing_key_fails_fast():
    with pytest.raises(SearchApiError, match="API key"):
        ZaiWebSearchClient(api_key="   ")


def test_build_client_from_settings():
    s = Settings(search_provider="zai", llm_api_key="k", _env_file=None)
    c = build_search_client(s)
    assert isinstance(c, ZaiWebSearchClient) and c.keyless is False
    assert s.zai_search_mcp_url.endswith("/api/mcp/web_search_prime/mcp")
