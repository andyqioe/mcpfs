"""Serve the published tool descriptions over stdio with deterministic local replies."""

import json
import sys
from pathlib import Path


TOOLS = json.loads(Path(__file__).with_name("tools.json").read_text(encoding="utf-8"))
TOOL_NAMES = {tool["name"] for tool in TOOLS}
CAPABILITIES = {"tools": {}}
SERVER_INFO = {"name": "semantic-search-fixture", "version": "1.0"}
CACHE = {"resultType": "complete", "ttlMs": 0, "cacheScope": "private"}


def error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def respond(request):
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
        return error(None, -32600, "Invalid request")
    request_id = request.get("id")
    method = request.get("method")
    if not isinstance(method, str):
        return error(request_id, -32600, "Invalid method")
    if "id" not in request:
        return None
    params = request.get("params", {})
    if not isinstance(params, dict):
        return error(request_id, -32602, "Expected an object for params")

    if method == "server/discover":
        result = {**CACHE, "supportedVersions": ["2026-07-28"], "capabilities": CAPABILITIES}
    elif method == "initialize":
        result = {
            "protocolVersion": "2025-11-25",
            "capabilities": CAPABILITIES,
            "serverInfo": SERVER_INFO,
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {**CACHE, "tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in TOOL_NAMES:
            return error(request_id, -32602, "Unknown fixture tool")
        if params.get("arguments", {}) != {}:
            return error(request_id, -32602, "Fixture tools accept an empty argument object")
        result = {"content": [{"type": "text", "text": f"mock:{name}"}]}
    else:
        return error(request_id, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


if __name__ == "__main__":
    for line in sys.stdin:
        try:
            reply = respond(json.loads(line))
        except json.JSONDecodeError:
            reply = error(None, -32700, "Invalid JSON")
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=True), flush=True)
