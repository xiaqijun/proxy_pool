# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_mcp_api.py
   Description :   MCP Streamable HTTP 端点与工具测试
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增 MCP HTTP 测试
-------------------------------------------------
"""
__author__ = 'JHao'

import json

import pytest

from helper.proxy import Proxy


def _mcp(client, payload, session=None, headers=None):
    merged = dict(headers or {})
    if session:
        merged["Mcp-Session-Id"] = session
    return client.post("/mcp", json=payload, headers=merged)


def _init(client, protocol="2025-06-18", headers=None):
    response = _mcp(client, {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {
            "protocolVersion": protocol,
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
    }, headers=headers)
    return response, response.headers.get("Mcp-Session-Id")


def _call(client, session, name, arguments=None, request_id=2):
    return _mcp(client, {
        "jsonrpc": "2.0", "id": request_id, "method": "tools/call",
        "params": {"name": name, "arguments": arguments or {}},
    }, session=session)


def _payload(response):
    data = response.get_json()
    assert data["result"]["isError"] is False, data
    parsed = json.loads(data["result"]["content"][0]["text"])
    assert parsed == data["result"]["structuredContent"]
    return parsed


def _error_payload(response):
    data = response.get_json()
    assert data["result"]["isError"] is True, data
    return data["result"]["structuredContent"]


def _proxy_list():
    return [
        Proxy("1.1.1.1:80", source="free", region="CN", https=False,
              protocol="http", fail_count=0, check_count=4, last_status=True),
        Proxy("2.2.2.2:443", source="airport/nodeA", region="US", https=True,
              protocol="https", fail_count=0, check_count=2, last_status=True),
        Proxy("3.3.3.3:1080", source="airport/nodeB", region="JP", https=False,
              protocol="socks5", fail_count=1, check_count=5, last_status=True),
    ]


class TestMcpHttpProtocol:

    def test_initialize_and_notifications(self, client):
        response, sid = _init(client)
        assert response.status_code == 200
        assert sid
        assert response.headers["Content-Type"].startswith("application/json")
        data = response.get_json()
        assert data["jsonrpc"] == "2.0"
        assert data["id"] == 1
        result = data["result"]
        assert result["protocolVersion"] == "2025-06-18"
        assert result["serverInfo"]["name"] == "proxy-pool-mcp"
        assert result["serverInfo"]["version"]
        assert set(result["capabilities"].keys()) == {"tools", "resources", "prompts"}

        notification = _mcp(client, {
            "jsonrpc": "2.0", "method": "notifications/initialized",
        }, session=sid)
        assert notification.status_code == 202
        assert notification.data == b""

    def test_initialize_unknown_version_falls_back(self, client):
        response, sid = _init(client, protocol="1999-01-01")
        assert response.status_code == 200
        assert response.get_json()["result"]["protocolVersion"] == "2025-06-18"
        assert sid

    def test_tools_list(self, client):
        _, sid = _init(client)
        response = _mcp(client, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, session=sid)
        assert response.status_code == 200
        tools = response.get_json()["result"]["tools"]
        assert len(tools) == 15
        assert tools[0]["name"] == "pool_status"
        assert all(tool["inputSchema"]["type"] == "object" for tool in tools)

    def test_ping_batch(self, client):
        response = _mcp(client, [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        ])
        assert response.status_code == 200
        data = response.get_json()
        assert isinstance(data, list) and len(data) == 1
        assert data[0]["id"] == 1 and data[0]["result"] == {}

    def test_protocol_errors(self, client):
        bad_json = client.post("/mcp", data="{bad", content_type="application/json")
        assert bad_json.status_code == 400
        assert bad_json.get_json()["error"]["code"] == -32700

        empty = client.post("/mcp", data="", content_type="application/json")
        assert empty.status_code == 400

        unknown = _mcp(client, {"jsonrpc": "2.0", "id": 9, "method": "nope"})
        assert unknown.status_code == 200
        assert unknown.get_json()["error"]["code"] == -32601

        invalid = _mcp(client, {"jsonrpc": "2.0", "id": 10})
        assert invalid.status_code == 200
        assert invalid.get_json()["error"]["code"] == -32600

        bad_params = _mcp(client, {
            "jsonrpc": "2.0", "id": 11, "method": "ping", "params": [1, 2],
        })
        assert bad_params.get_json()["error"]["code"] == -32602

    def test_bad_protocol_header(self, client):
        response = _mcp(client, {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                        headers={"MCP-Protocol-Version": "1999-01-01"})
        assert response.status_code == 400
        assert "Unsupported MCP-Protocol-Version" in response.get_json()["error"]["message"]

    def test_get_not_allowed(self, client):
        response = client.get("/mcp")
        assert response.status_code == 405
        assert "POST" in response.headers.get("Allow", "")
        assert response.get_json()["error"]["code"] == -32000

    def test_session_lifecycle(self, client):
        _, sid = _init(client)
        deleted = client.delete("/mcp", headers={"Mcp-Session-Id": sid})
        assert deleted.status_code == 204
        assert deleted.data == b""

        reused = _mcp(client, {"jsonrpc": "2.0", "id": 2, "method": "ping"}, session=sid)
        assert reused.status_code == 404

        gone = client.delete("/mcp", headers={"Mcp-Session-Id": sid})
        assert gone.status_code == 404

        missing = client.delete("/mcp")
        assert missing.status_code == 400

        unknown_session = _mcp(client, {"jsonrpc": "2.0", "id": 3, "method": "ping"},
                               session="not-a-session")
        assert unknown_session.status_code == 404

    def test_origin_validation(self, client):
        blocked = _mcp(client, {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                       headers={"Origin": "https://evil.example"})
        assert blocked.status_code == 403
        allowed = _mcp(client, {"jsonrpc": "2.0", "id": 2, "method": "ping"},
                       headers={"Origin": "http://127.0.0.1:52770"})
        assert allowed.status_code == 200
        assert allowed.get_json()["result"] == {}

    def test_bearer_token_required_when_configured(self, client, monkeypatch):
        monkeypatch.setenv("MCP_AUTH_TOKEN", "mcp-secret")
        denied = _mcp(client, {"jsonrpc": "2.0", "id": 1, "method": "ping"})
        assert denied.status_code == 401
        assert denied.headers.get("WWW-Authenticate", "").startswith("Bearer")

        wrong = _mcp(client, {"jsonrpc": "2.0", "id": 2, "method": "ping"},
                     headers={"Authorization": "Bearer wrong"})
        assert wrong.status_code == 401

        allowed = _mcp(client, {"jsonrpc": "2.0", "id": 3, "method": "ping"},
                       headers={"Authorization": "Bearer mcp-secret"})
        assert allowed.status_code == 200

    def test_disabled_endpoint(self, client, monkeypatch):
        monkeypatch.setenv("MCP_ENABLED", "false")
        response = _mcp(client, {"jsonrpc": "2.0", "id": 1, "method": "ping"})
        assert response.status_code == 404
        assert "MCP_ENABLED" in response.get_json()["error"]["message"]

    def test_root_index_lists_mcp(self, client):
        data = client.get("/").get_json()
        assert data["dashboard"] == "/dashboard/"
        assert data["mcp"] == "/mcp"
        assert any(item["url"] == "/mcp" for item in data["url"])

    def test_standalone_mcp_app(self, app):
        from mcpServer.httpTransport import createMcpApp

        standalone = createMcpApp(proxy_handler=app.extensions["proxy_pool_handler"])
        test_client = standalone.test_client()
        health = test_client.get("/health")
        assert health.status_code == 200
        assert health.get_json()["status"] == "ok"
        response = test_client.post("/mcp", json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                       "clientInfo": {"name": "pytest", "version": "1"}},
        })
        assert response.status_code == 200
        assert response.headers.get("Mcp-Session-Id")
        assert response.get_json()["result"]["protocolVersion"] == "2025-03-26"


class TestMcpHttpTools:

    def test_pool_tools(self, client, mocks):
        _, sid = _init(client)
        mocks["getAll"].return_value = _proxy_list()

        payload = _payload(_call(client, sid, "pool_count"))
        assert payload["count"] == 3
        assert payload["protocol"] == {"http": 1, "https": 1, "socks5": 1}
        assert payload["https_support"] == {"https": 1, "http": 2}
        assert payload["sources"] == {"airport": 2, "free": 1}

        payload = _payload(_call(client, sid, "pool_list", {"protocol": "socks5"}))
        assert payload["total"] == 1
        assert payload["items"][0]["proxy"] == "3.3.3.3:1080"
        assert payload["items"][0]["proxy_url"] == "socks5h://3.3.3.3:1080"

        payload = _payload(_call(client, sid, "pool_status"))
        assert payload["pool"]["total"] == 3
        assert payload["pool"]["airport_nodes"] == 2
        assert payload["airport"]["nodes_in_pool"] == 2
        assert "gateway" in payload and "chains" in payload and "config" in payload
        assert payload["strategy"]["effective"] == "random"

        error = _error_payload(_call(client, sid, "pool_list", {"protocol": "ftp"}))
        assert "未知协议" in error["error"]

    def test_proxy_get_and_delete(self, client, mocks):
        _, sid = _init(client)
        mocks["get"].return_value = Proxy("2.2.2.2:1080", source="airport/nodeA",
                                          protocol="socks5", https=True)
        payload = _payload(_call(client, sid, "proxy_get", {
            "protocol": "socks5", "https": True, "strategy": "weighted",
        }))
        assert payload["found"] is True
        assert payload["strategy"] == "weighted"
        assert payload["proxy"]["proxy"] == "2.2.2.2:1080"
        assert payload["proxy"]["proxy_url"] == "socks5h://2.2.2.2:1080"
        call = mocks["get"].call_args
        assert call.args[0] is True
        assert call.kwargs["strategy"] == "weighted"
        assert call.kwargs["protocol"] == "socks5"
        assert call.kwargs["key"] == "mcp:get:https"

        mocks["delete"].return_value = True
        payload = _payload(_call(client, sid, "proxy_delete", {"proxy": "1.1.1.1:80"}))
        assert payload == {"proxy": "1.1.1.1:80", "deleted": True}
        assert mocks["delete"].call_args.args[0].proxy == "1.1.1.1:80"

        error = _error_payload(_call(client, sid, "proxy_delete", {"proxy": "bad"}))
        assert "host:port" in error["error"]

    def test_unknown_tool_is_jsonrpc_error(self, client):
        _, sid = _init(client)
        response = _call(client, sid, "no_such_tool")
        assert response.status_code == 200
        assert response.get_json()["error"]["code"] == -32602
        assert "no_such_tool" in response.get_json()["error"]["message"]

    def test_strategy_tools(self, client):
        _, sid = _init(client)
        payload = _payload(_call(client, sid, "strategy_get"))
        assert payload["strategy"]["effective"] == "random"

        payload = _payload(_call(client, sid, "strategy_set", {"strategy": "weighted"}))
        assert payload["strategy"]["effective"] == "weighted"
        assert payload["strategy"]["override"] == "weighted"

        payload = _payload(_call(client, sid, "strategy_get"))
        assert payload["strategy"]["effective"] == "weighted"

        payload = _payload(_call(client, sid, "strategy_set", {"strategy": "default"}))
        assert payload["strategy"]["effective"] == "random"
        assert payload["strategy"]["override"] is None

        error = _error_payload(_call(client, sid, "strategy_set", {"strategy": "bad"}))
        assert "未知策略" in error["error"]

    def test_config_tools_and_dashboard_visibility(self, client, mocks):
        login = client.post("/dashboard/api/login", json={
            "username": "admin", "password": "test-password",
        })
        assert login.status_code == 200
        _, sid = _init(client)

        payload = _payload(_call(client, sid, "config_get"))
        assert payload["runtime_overrides"] == []
        assert payload["config"]["airport"]["subscription_url"] == ""

        url = "https://airport.example/sub?token=secret-token-xyz"
        response = _call(client, sid, "config_update", {
            "airport": {"enabled": True, "subscription_url": url, "max_nodes": 9},
            "chain": {
                "enabled": True, "max": 2, "random": False, "prefer_airport": False,
                "hop_strategies": ["round_robin", "-"],
                "hop_sources": ["airport", ""],
            },
        })
        payload = _payload(response)
        assert "secret-token-xyz" not in json.dumps(payload, ensure_ascii=False)
        assert payload["config"]["airport"]["subscription_url_configured"] is True
        assert payload["config"]["airport"]["subscription_url"].endswith("?***")
        assert payload["config"]["chain"]["enabled"] is True
        assert payload["config"]["chain"]["hop_sources"] == ["airport", None]

        # 工作台接口（同源共享 SQLite）能看到 MCP 写入的配置
        dashboard = client.get("/dashboard/api/config")
        assert dashboard.status_code == 200
        config = dashboard.get_json()["config"]
        assert config["airport"]["enabled"] is True
        assert config["airport"]["subscription_url"] == url
        assert config["chain"]["enabled"] is True
        assert config["chain"]["max"] == 2
        assert "airportEnabled" in config["runtime_overrides"]
        assert config["runtime_overrides"]

        error = _error_payload(_call(client, sid, "config_update", {
            "airport": {"max_nodes": 999},
        }))
        assert "最大节点数" in error["error"]

        payload = _payload(_call(client, sid, "config_reset"))
        assert payload["cleared"] is True
        assert payload["runtime_overrides"] == []
        assert payload["config"]["airport"]["enabled"] is False
        assert payload["config"]["chain"]["enabled"] is False
        config = client.get("/dashboard/api/config").get_json()["config"]
        assert config["runtime_overrides"] == []
        assert config["chain"]["enabled"] is False

    def test_chain_stats_and_resources(self, client, mocks):
        _, sid = _init(client)
        mocks["getAll"].return_value = _proxy_list()

        payload = _payload(_call(client, sid, "chain_stats", {"hours": 24, "top": 5}))
        assert payload["hours"] == 24
        assert "requests" in payload["chains"]

        resources = _mcp(client, {"jsonrpc": "2.0", "id": 5, "method": "resources/list"},
                         session=sid).get_json()["result"]["resources"]
        assert [item["uri"] for item in resources] == [
            "proxy-pool://status", "proxy-pool://config",
        ]
        read = _mcp(client, {"jsonrpc": "2.0", "id": 6, "method": "resources/read",
                             "params": {"uri": "proxy-pool://status"}}, session=sid)
        contents = read.get_json()["result"]["contents"][0]
        parsed = json.loads(contents["text"])
        assert parsed["pool"]["total"] == 3

        prompts = _mcp(client, {"jsonrpc": "2.0", "id": 7, "method": "prompts/list"},
                       session=sid).get_json()["result"]["prompts"]
        assert prompts[0]["name"] == "proxy_pool_health_check"
        prompt = _mcp(client, {"jsonrpc": "2.0", "id": 8, "method": "prompts/get",
                               "params": {"name": "proxy_pool_health_check"}}, session=sid)
        assert "pool_status" in prompt.get_json()["result"]["messages"][0]["content"]["text"]

        missing = _mcp(client, {"jsonrpc": "2.0", "id": 9, "method": "resources/read",
                                "params": {"uri": "proxy-pool://nope"}}, session=sid)
        assert missing.get_json()["error"]["code"] == -32002

    def test_waf_fingerprint_tools(self, client):
        _, sid = _init(client)

        payload = _payload(_call(client, sid, "waf_rules_list"))
        assert payload["enabled"] is True
        assert payload["counts"]["builtin"] >= 10
        assert payload["counts"]["custom"] == 0
        assert payload["counts"]["overridden"] == 0

        payload = _payload(_call(client, sid, "waf_rule_save", {
            "name": "acme_waf",
            "title": "Acme WAF",
            "headers": [{"name": "X-Acme-WAF", "value": "blocked", "score": 3}],
            "keywords": [{"value": "请求被拦截", "score": 2}],
            "status_codes": [403],
            "threshold": 2,
        }))
        assert payload["saved"] == "acme_waf"
        assert payload["counts"]["custom"] == 1
        assert payload["rule"]["builtin"] is False
        assert payload["rule"]["headers"][0]["name"] == "x-acme-waf"

        # 工作台接口（同源共享 SQLite）可见新指纹
        login = client.post("/dashboard/api/login", json={
            "username": "admin", "password": "test-password",
        })
        assert login.status_code == 200
        dashboard = client.get("/dashboard/api/waf/rules").get_json()
        assert dashboard["counts"]["custom"] == 1
        assert any(item["name"] == "acme_waf" for item in dashboard["rules"])

        # 部分修改
        payload = _payload(_call(client, sid, "waf_rule_save", {
            "name": "acme_waf", "enabled": False,
        }))
        assert payload["rule"]["enabled"] is False
        assert payload["rule"]["headers"][0]["name"] == "x-acme-waf"

        # 修改内置指纹并恢复
        payload = _payload(_call(client, sid, "waf_rule_save", {
            "name": "cloudflare", "threshold": 4,
        }))
        assert payload["rule"]["overridden"] is True
        assert payload["rule"]["threshold"] == 4
        assert payload["counts"]["overridden"] == 1
        payload = _payload(_call(client, sid, "waf_rule_delete", {"name": "cloudflare"}))
        assert payload["restored"] is True
        assert payload["counts"]["overridden"] == 0

        # 删除自定义指纹
        payload = _payload(_call(client, sid, "waf_rule_delete", {"name": "acme_waf"}))
        assert payload["deleted"] is True
        assert payload["counts"]["custom"] == 0

        # 非法指纹返回工具错误（isError=true）且不写入
        error = _error_payload(_call(client, sid, "waf_rule_save", {
            "name": "empty_rule", "keywords": [],
        }))
        assert "至少需要" in error["error"]
        error = _error_payload(_call(client, sid, "waf_rule_delete", {"name": "acme_waf"}))
        assert "不存在" in error["error"]
