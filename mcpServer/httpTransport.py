# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     mcpServer/httpTransport.py
   Description :   MCP Streamable HTTP 传输（Flask Blueprint）
                   端点：POST/GET/DELETE /mcp
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增 MCP Streamable HTTP 端点
-------------------------------------------------
"""
__author__ = 'JHao'

import hmac
import json
import threading
import time
import uuid
from urllib.parse import urlsplit

from flask import Blueprint, Flask, current_app, jsonify, request

from handler.configHandler import ConfigHandler
from handler.logHandler import LogHandler
from mcpServer.core import (
    DEFAULT_PROTOCOL_VERSION,
    INVALID_REQUEST,
    PARSE_ERROR,
    SUPPORTED_PROTOCOL_VERSIONS,
    McpServer,
)
from setting import VERSION

log = LogHandler("mcp-http")

mcp_bp = Blueprint("mcp", __name__)

MAX_BODY_BYTES = 2 * 1024 * 1024
SESSION_TTL_SECONDS = 24 * 3600


def _error(status, code, message, request_id=None, data=None, headers=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    response = jsonify({"jsonrpc": "2.0", "id": request_id, "error": error})
    response.status_code = status
    for key, value in (headers or {}).items():
        response.headers[key] = value
    return response


def _checkAccess():
    """检查 MCP_ENABLED、Origin 与可选的 Bearer Token；通过返回 None"""
    conf = ConfigHandler()
    if not conf.mcpEnabled:
        return _error(404, -32004, "MCP endpoint is disabled (MCP_ENABLED=false)")

    origin = request.headers.get("Origin")
    if origin:
        try:
            hostname = (urlsplit(origin).hostname or "").lower()
        except Exception:
            hostname = ""
        if hostname not in ("localhost", "127.0.0.1", "::1"):
            return _error(403, -32003, "Origin not allowed")

    token = str(conf.mcpAuthToken or "")
    if token:
        supplied = request.headers.get("Authorization", "")
        expected = "Bearer " + token
        if not hmac.compare_digest(supplied, expected):
            return _error(
                401,
                -32001,
                "Unauthorized: missing or invalid MCP_AUTH_TOKEN",
                headers={"WWW-Authenticate": 'Bearer realm="proxy-pool-mcp"'},
            )
    return None


def _sessionState():
    state = current_app.extensions.get("mcp_sessions")
    if not isinstance(state, dict) or "items" not in state or "lock" not in state:
        state = {"items": {}, "lock": threading.Lock()}
        current_app.extensions["mcp_sessions"] = state
    return state


def _pruneSessions(items, now):
    stale = [
        sid for sid, info in items.items()
        if now - float(info.get("last_seen", 0)) > SESSION_TTL_SECONDS
    ]
    for sid in stale:
        items.pop(sid, None)


def _newSession(protocol_version):
    state = _sessionState()
    now = time.time()
    sid = uuid.uuid4().hex
    with state["lock"]:
        _pruneSessions(state["items"], now)
        state["items"][sid] = {
            "protocol_version": protocol_version or DEFAULT_PROTOCOL_VERSION,
            "created_at": now,
            "last_seen": now,
        }
    return sid


def _touchSession(session_id):
    state = _sessionState()
    now = time.time()
    with state["lock"]:
        _pruneSessions(state["items"], now)
        info = state["items"].get(session_id)
        if info is None:
            return None
        info["last_seen"] = now
        return dict(info)


def _dropSession(session_id):
    state = _sessionState()
    with state["lock"]:
        return state["items"].pop(session_id, None) is not None


@mcp_bp.route("/mcp", methods=["POST"])
def mcpPost():
    denied = _checkAccess()
    if denied is not None:
        return denied

    if request.content_length and request.content_length > MAX_BODY_BYTES:
        return _error(413, INVALID_REQUEST, "Request body too large")
    raw = request.get_data(cache=False, as_text=False)
    if len(raw) > MAX_BODY_BYTES:
        return _error(413, INVALID_REQUEST, "Request body too large")
    if not raw:
        return _error(400, PARSE_ERROR, "Parse error: empty body")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return _error(400, PARSE_ERROR, "Parse error: invalid JSON")

    protocol_header = request.headers.get("MCP-Protocol-Version")
    if protocol_header and protocol_header not in SUPPORTED_PROTOCOL_VERSIONS:
        return _error(400, INVALID_REQUEST,
                      "Unsupported MCP-Protocol-Version: %s" % protocol_header)

    session_id = request.headers.get("Mcp-Session-Id")
    if session_id:
        if _touchSession(session_id) is None:
            return _error(404, -32001, "Session not found")

    handler = current_app.extensions.get("proxy_pool_handler")
    server = McpServer(proxy_handler=handler)
    response_payload = server.handle_message(payload)

    headers = {}
    if (isinstance(payload, dict) and payload.get("method") == "initialize"
            and "id" in payload
            and isinstance(response_payload, dict) and "result" in response_payload):
        negotiated = response_payload["result"].get("protocolVersion") or DEFAULT_PROTOCOL_VERSION
        headers["Mcp-Session-Id"] = _newSession(negotiated)

    if response_payload is None:
        # 通知（例如 notifications/initialized）→ 202 Accepted，无响应体
        return ("", 202, headers)

    response = jsonify(response_payload)
    response.status_code = 200
    for key, value in headers.items():
        response.headers[key] = value
    return response


@mcp_bp.route("/mcp", methods=["GET"])
def mcpGet():
    denied = _checkAccess()
    if denied is not None:
        return denied
    response = _error(
        405,
        -32000,
        "Method Not Allowed: this server does not expose an SSE stream on /mcp; "
        "use POST /mcp (Streamable HTTP) or stdio",
    )
    response.headers["Allow"] = "POST, DELETE"
    return response


@mcp_bp.route("/mcp", methods=["DELETE"])
def mcpDelete():
    denied = _checkAccess()
    if denied is not None:
        return denied
    session_id = request.headers.get("Mcp-Session-Id")
    if not session_id:
        return _error(400, INVALID_REQUEST, "Mcp-Session-Id header is required")
    if not _dropSession(session_id):
        return _error(404, -32001, "Session not found")
    return ("", 204)


def initMcpApp(app, proxy_handler=None):
    """把 MCP Streamable HTTP 端点挂载到已存在的 Flask app（如 API 服务）"""
    if proxy_handler is not None:
        app.extensions["proxy_pool_handler"] = proxy_handler
    if not isinstance(app.extensions.get("mcp_sessions"), dict):
        app.extensions["mcp_sessions"] = {"items": {}, "lock": threading.Lock()}
    if "mcp" not in app.blueprints:
        app.register_blueprint(mcp_bp)
    return app


def createMcpApp(proxy_handler=None):
    """创建独立的 MCP HTTP 服务（供 `proxyPool.py mcp --transport http` 使用）"""
    app = Flask("proxy_pool_mcp")
    initMcpApp(app, proxy_handler)

    @app.route("/health")
    def health():
        return jsonify({
            "status": "ok",
            "server": "proxy-pool-mcp",
            "version": VERSION,
            "mcp": "/mcp",
        })

    return app


def runHttp(host="127.0.0.1", port=5012):
    app = createMcpApp()
    conf = ConfigHandler()
    if host in ("0.0.0.0", "::", "[::]") and not conf.mcpAuthToken:
        log.warning("MCP HTTP is exposed without MCP_AUTH_TOKEN; set a Bearer token before public exposure")
    log.info("MCP Streamable HTTP listening on http://%s:%s/mcp" % (host, port))
    app.run(host=host, port=int(port), threaded=True, use_reloader=False)
