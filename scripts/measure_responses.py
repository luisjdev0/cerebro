#!/usr/bin/env python3
"""Measure what a model receives from the cerebro MCP server, in characters.

Talks to a running deployment's /mcp over streamable HTTP and only calls read tools.
Run it against a test instance: an ambiguous memory search stays pending, and the next scoped
search with the same token resolves it, which teaches the Context Engine a preference.
Usage: CEREBRO_URL=http://host:8090 CEREBRO_TOKEN=... python scripts/measure_responses.py
Standard library only. Token counts are an estimate (characters / 4).
"""

from __future__ import annotations

import json
import os
import urllib.request

URL = os.environ["CEREBRO_URL"].rstrip("/") + "/mcp"
TOKEN = os.environ["CEREBRO_TOKEN"]
_session: dict[str, str] = {}


def rpc(method: str, params: dict | None = None, request_id: int | None = 1) -> tuple[dict, str]:
    body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if request_id is not None:
        body["id"] = request_id
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        **_session,
    }
    request = urllib.request.Request(URL, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        if session_id := response.headers.get("mcp-session-id"):
            _session["mcp-session-id"] = session_id
        raw = response.read().decode()
    if not raw.strip():
        return {}, raw
    if raw.lstrip().startswith("{"):
        return json.loads(raw)["result"], raw
    data = next(line[5:] for line in raw.splitlines() if line.startswith("data:"))
    return json.loads(data)["result"], raw


def call(name: str, arguments: dict) -> tuple[dict, int, int, int]:
    """Returns (payload, text characters, structuredContent characters, bytes on the wire)."""
    result, raw = rpc("tools/call", {"name": name, "arguments": arguments})
    text = "".join(c.get("text", "") for c in result["content"])
    structured = result.get("structuredContent")
    size = len(json.dumps(structured, ensure_ascii=False)) if structured is not None else 0
    return json.loads(text), len(text), size, len(raw.encode())


def heaviest_fields(payload: dict) -> str:
    """Share of each field across the items of the first list (or the single object) in a payload."""
    target = next((v for v in payload.values() if isinstance(v, (list, dict)) and v), None)
    items = target if isinstance(target, list) else [target]
    totals: dict[str, int] = {}
    for item in items:
        if isinstance(item, dict):
            for key, value in item.items():
                totals[key] = totals.get(key, 0) + len(json.dumps({key: value}, ensure_ascii=False))
    whole = sum(totals.values()) or 1
    top = sorted(totals.items(), key=lambda kv: -kv[1])[:3]
    return ", ".join(f"{k} {100 * v // whole}%" for k, v in top)


def main() -> None:
    rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "measure", "version": "1"}})
    rpc("notifications/initialized", request_id=None)

    tools = rpc("tools/list")[0]["tools"]
    total = len(json.dumps(tools, ensure_ascii=False))
    descriptions = sum(len(t.get("description", "")) for t in tools)
    outputs = sum(len(json.dumps(t.get("outputSchema", {}))) for t in tools if "outputSchema" in t)
    print(f"tools/list: {len(tools)} tools, {total} chars (~{total // 4} tokens); "
          f"descriptions {descriptions}, output schemas {outputs}")
    for tool in sorted(tools, key=lambda t: -len(json.dumps(t)))[:5]:
        print(f"  {tool['name']}: {len(json.dumps(tool, ensure_ascii=False))}")

    documents = call("docs_list", {"limit": 100})[0].get("documents", [])
    flows = call("flow_list", {"limit": 100})[0].get("flows", [])
    # A word that is certainly indexed: the longest one in the first document's title.
    word = max(documents[0]["title"].split(), key=len) if documents else "project"
    contexts = call("memory_contexts", {})[0].get("contexts", [])
    calls = [
        ("memory_contexts", {}),
        ("memory_search", {"query": "project decisions"}),
        ("memory_timeline", {}),
        ("memory_stats", {}),
        ("docs_categories", {}),
        ("docs_search", {"query": word, "limit": 20}),
        ("docs_list", {"limit": 20}),
        ("flow_categories", {}),
        ("flow_list", {"limit": 20}),
    ]
    if contexts:
        calls.insert(1, ("memory_search", {"query": "project decisions", "context": contexts[0]["slug"]}))
    if documents:
        calls.append(("docs_get", {"category": documents[0]["category"], "slug": documents[0]["slug"]}))
    if flows:
        calls.append(("flow_get", {"code": flows[0]["code"]}))

    print(f"\n{'call':<18}{'items':>6}{'text':>9}{'structured':>12}{'wire bytes':>12}  heaviest fields")
    for name, arguments in calls:
        payload, text, structured, wire = call(name, arguments)
        lists = [v for v in payload.values() if isinstance(v, list)]
        items = len(lists[0]) if lists else 1
        print(f"{name:<18}{items:>6}{text:>9}{structured:>12}{wire:>12}  {heaviest_fields(payload)}")


if __name__ == "__main__":
    main()
