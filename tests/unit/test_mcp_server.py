# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_mcp_server.py
   Description :   MCP 服务端核心单元测试
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增 MCP 核心测试
-------------------------------------------------
"""
__author__ = 'JHao'

import io
import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from helper.proxy import Proxy
from mcpServer.core import (
    DEFAULT_PROTOCOL_VERSION,
    INVALID_PARAMS,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    RESOURCE_NOT_FOUND,
    McpServer,
    _maskUrl,
    _sanitizeConfig,
)


class FakeHandler(object):
    """内存代理池，实现 ProxyHandler 所需的最小接口"""

    def __init__(self):
        self.items = [
            Proxy("1.1.1.1:80", source="free", region="CN", https=False,
                  protocol="http", last_status=True, fail_count=0, check_count=3),
            Proxy("2.2.2.2:443", source="airport/nodeA", region="US", https=True,
                  protocol="socks5", last_status=True, fail_count=0, check_count=2),
            Proxy("3.3.3.3:1080", source="airport/nodeB", region="JP", https=False,
                  protocol="socks5", last_status=False, fail_count=2, check_count=4),
        ]
        self.get_calls = []
        self.deleted = []

    def getAll(self):
        return list(self.items)

    def get(self, https=False, strategy=None, key=None, exclude=None, protocol=None,
            source=None):
        self.get_calls.append({
            "https": https, "strategy": strategy, "key": key,
            "protocol": protocol, "source": source,
        })
        items = list(self.items)
        if https:
            items = [item for item in items if item.https]
        if protocol:
            items = [item for item in items if item.protocol == protocol]
        if source:
            items = [item for item in items if source.lower() in item.source.lower()]
        return items[0] if items else None

    def delete(self, proxy):
        self.deleted.append(proxy.proxy)
        before = len(self.items)
        self.items = [item for item in self.items if item.proxy != proxy.proxy]
        return len(self.items) < before


class FakeResponse(object):
    def __init__(self, body=b"hello world", status_code=200, headers=None, url="https://example.com/final"):
        self._body = body
        self.status_code = status_code
        self.headers = headers or {"Content-Type": "text/plain; charset=utf-8", "X-Test": "1"}
        self.encoding = "utf-8"
        self.url = url
        self.closed = False

    def iter_content(self, chunk_size=8192):
        for index in range(0, len(self._body), chunk_size):
            yield self._body[index:index + chunk_size]

    def close(self):
        self.closed = True


class FakeSocket(object):
    def close(self):
        pass


@pytest.fixture
def handler():
    return FakeHandler()


@pytest.fixture
def server(handler):
    return McpServer(proxy_handler=handler)


def _rpc(server, method, params=None, request_id=1):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return server.handle_message(message)


def _call(server, name, arguments=None, request_id=2):
    return _rpc(server, "tools/call", {"name": name, "arguments": arguments or {}},
                request_id=request_id)


def _payload(response):
    result = response["result"]
    assert result["isError"] is False, result
    assert result["content"][0]["type"] == "text"
    parsed = json.loads(result["content"][0]["text"])
    assert parsed == result["structuredContent"]
    return parsed


def _error_payload(response):
    result = response["result"]
    assert result["isError"] is True, result
    assert result["structuredContent"]["error"]
    return result["structuredContent"]


class TestMcpProtocol:

    def test_initialize_echoes_supported_protocol(self, server):
        response = _rpc(server, "initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        })
        result = response["result"]
        assert result["protocolVersion"] == "2025-03-26"
        assert result["serverInfo"]["name"] == "proxy-pool-mcp"
        assert result["serverInfo"]["version"]
        assert "instructions" in result
        assert set(result["capabilities"].keys()) == {"tools", "resources", "prompts"}

    def test_initialize_unknown_protocol_falls_back(self, server):
        result = _rpc(server, "initialize", {"protocolVersion": "1999-01-01"})["result"]
        assert result["protocolVersion"] == DEFAULT_PROTOCOL_VERSION

    def test_ping_and_notifications(self, server):
        assert _rpc(server, "ping")["result"] == {}
        assert server.handle_message({
            "jsonrpc": "2.0", "method": "notifications/initialized",
        }) is None
        assert server.handle_message({
            "jsonrpc": "2.0", "method": "notifications/whatever",
        }) is None

    def test_batch_mixed_requests_and_notifications(self, server):
        result = server.handle_message([
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        ])
        assert [item["id"] for item in result] == [1, 2]
        assert server.handle_message([])["error"]["code"] == INVALID_REQUEST

    def test_invalid_request_and_errors(self, server):
        assert server.handle_message("bad")["error"]["code"] == INVALID_REQUEST
        assert server.handle_message({"jsonrpc": "1.0", "id": 1, "method": "ping"})["error"]["code"] == INVALID_REQUEST
        assert server.handle_message({"jsonrpc": "2.0", "id": 1})["error"]["code"] == INVALID_REQUEST
        assert server.handle_message({
            "jsonrpc": "2.0", "id": 5, "method": "ping", "params": [1, 2],
        })["error"]["code"] == INVALID_PARAMS
        unknown = server.handle_message({"jsonrpc": "2.0", "id": 7, "method": "tools/nope"})
        assert unknown["error"]["code"] == METHOD_NOT_FOUND
        assert unknown["error"]["data"]["method"] == "tools/nope"

    def test_tools_list_contains_all_tools(self, server):
        tools = _rpc(server, "tools/list")["result"]["tools"]
        names = [tool["name"] for tool in tools]
        assert names == [
            "pool_status", "pool_count", "pool_list", "proxy_get", "proxy_delete",
            "strategy_get", "strategy_set", "config_get", "config_update",
            "config_reset", "chain_stats", "fetch_url",
            "waf_rules_list", "waf_rule_save", "waf_rule_delete",
        ]
        for tool in tools:
            assert tool["description"]
            assert tool["inputSchema"]["type"] == "object"
            assert isinstance(tool["annotations"], dict)


class TestMcpPoolTools:

    def test_pool_count(self, server):
        payload = _payload(_call(server, "pool_count"))
        assert payload["count"] == 3
        assert payload["protocol"] == {"http": 1, "socks5": 2}
        assert payload["https_support"] == {"http": 2, "https": 1}
        assert payload["sources"] == {"airport": 2, "free": 1}

    def test_pool_list_filters_and_pagination(self, server):
        payload = _payload(_call(server, "pool_list", {"protocol": "socks5"}))
        assert payload["total"] == 2
        assert [item["proxy"] for item in payload["items"]] == [
            "2.2.2.2:443", "3.3.3.3:1080",
        ]
        assert payload["items"][0]["proxy_url"] == "socks5h://2.2.2.2:443"

        payload = _payload(_call(server, "pool_list", {"source": "airport", "https": True}))
        assert [item["proxy"] for item in payload["items"]] == ["2.2.2.2:443"]

        payload = _payload(_call(server, "pool_list", {"healthy": False}))
        assert [item["proxy"] for item in payload["items"]] == ["3.3.3.3:1080"]

        payload = _payload(_call(server, "pool_list", {"last_status": False}))
        assert [item["proxy"] for item in payload["items"]] == ["3.3.3.3:1080"]

        payload = _payload(_call(server, "pool_list", {"limit": 1, "offset": 1}))
        assert payload["total"] == 3
        assert payload["returned"] == 1
        assert payload["items"][0]["proxy"] == "2.2.2.2:443"

    def test_pool_list_unknown_protocol_is_tool_error(self, server):
        error = _error_payload(_call(server, "pool_list", {"protocol": "ftp"}))
        assert "未知协议" in error["error"]

    def test_proxy_get_filters_and_strategy(self, server, handler):
        payload = _payload(_call(server, "proxy_get", {"protocol": "socks5", "https": True}))
        assert payload["found"] is True
        assert payload["proxy"]["proxy"] == "2.2.2.2:443"
        assert payload["proxy"]["proxy_url"] == "socks5h://2.2.2.2:443"
        assert payload["strategy"] == "random"
        last_call = handler.get_calls[-1]
        assert last_call["https"] is True
        assert last_call["protocol"] == "socks5"
        assert last_call["strategy"] == "random"
        assert last_call["key"] == "mcp:get:https"

        payload = _payload(_call(server, "proxy_get", {
            "protocol": "socks5", "source": "airport", "strategy": "weighted",
        }))
        assert payload["strategy"] == "weighted"
        assert handler.get_calls[-1]["strategy"] == "weighted"
        assert handler.get_calls[-1]["source"] == "airport"

    def test_proxy_get_not_found(self, server):
        payload = _payload(_call(server, "proxy_get", {"protocol": "socks4"}))
        assert payload["found"] is False

    def test_proxy_get_unknown_strategy_is_tool_error(self, server):
        error = _error_payload(_call(server, "proxy_get", {"strategy": "magic"}))
        assert "未知策略" in error["error"]

    def test_proxy_delete(self, server, handler):
        payload = _payload(_call(server, "proxy_delete", {"proxy": "1.1.1.1:80"}))
        assert payload == {"proxy": "1.1.1.1:80", "deleted": True}
        assert handler.deleted == ["1.1.1.1:80"]

        error = _error_payload(_call(server, "proxy_delete", {"proxy": "not-an-address"}))
        assert "host:port" in error["error"]
        error = _error_payload(_call(server, "proxy_delete", {}))
        assert "proxy" in error["error"]

    def test_pool_status(self, server, monkeypatch, tmp_path):
        monkeypatch.setenv("AIRPORT_SUBSCRIPTION_FILE", str(tmp_path / "missing-subscription.txt"))
        payload = _payload(_call(server, "pool_status"))
        assert payload["version"]
        assert payload["pool"]["total"] == 3
        assert payload["pool"]["protocols"] == {"http": 1, "socks5": 2}
        assert payload["pool"]["sources"] == {"airport": 2, "free": 1}
        assert payload["pool"]["airport_nodes"] == 2
        assert payload["airport"]["enabled"] is False
        assert payload["airport"]["nodes_in_pool"] == 2
        assert payload["airport"]["subscription_configured"] is False
        assert payload["strategy"]["effective"] == "random"
        assert "gateway" in payload and "chains" in payload
        assert payload["config"]["airport"]["subscription_url"] == ""

    def test_pool_status_invalid_hours(self, server):
        error = _error_payload(_call(server, "pool_status", {"hours": 0}))
        assert "hours" in error["error"]

    def test_chain_stats(self, server):
        payload = _payload(_call(server, "chain_stats", {"hours": 24, "top": 5}))
        assert payload["hours"] == 24
        assert payload["top"] == 5
        assert "requests" in payload["chains"]
        assert "depths" in payload["chains"]
        error = _error_payload(_call(server, "chain_stats", {"top": 99}))
        assert "top" in error["error"]


class TestMcpStrategyAndConfig:

    def test_strategy_get_and_set(self, server):
        payload = _payload(_call(server, "strategy_get"))
        assert payload["strategy"]["effective"] == "random"
        assert payload["strategy"]["supported"]

        payload = _payload(_call(server, "strategy_set", {"strategy": "weighted"}))
        assert payload["strategy"]["effective"] == "weighted"
        assert payload["strategy"]["override"] == "weighted"

        # 未显式指定策略的 proxy_get 使用运行时覆盖
        get_payload = _payload(_call(server, "proxy_get"))
        assert get_payload["strategy"] == "weighted"

        payload = _payload(_call(server, "strategy_set", {"strategy": "default"}))
        assert payload["strategy"]["effective"] == "random"
        assert payload["strategy"]["override"] is None

        error = _error_payload(_call(server, "strategy_set", {"strategy": "unknown"}))
        assert "未知策略" in error["error"]

    def test_config_get_update_reset(self, server):
        from monitor.monitorStore import MonitorStore

        payload = _payload(_call(server, "config_get"))
        assert payload["runtime_overrides"] == []
        assert payload["config"]["airport"]["subscription_url"] == ""
        assert payload["config"]["chain"]["enabled"] is False

        url = "https://airport.example/api/v1/client/subscribe?token=secret-token-123"
        response = _call(server, "config_update", {
            "airport": {"enabled": True, "subscription_url": url, "max_nodes": 8},
            "chain": {
                "enabled": True, "max": 3, "random": False, "prefer_airport": False,
                "hop_strategies": ["round_robin", "-"],
                "hop_sources": ["airport", ""],
            },
        })
        payload = _payload(response)
        config = payload["config"]
        assert config["airport"]["enabled"] is True
        assert config["airport"]["max_nodes"] == 8
        assert config["airport"]["subscription_url_configured"] is True
        assert "secret-token-123" not in config["airport"]["subscription_url"]
        assert config["airport"]["subscription_url"].endswith("?***")
        assert config["chain"]["enabled"] is True
        assert config["chain"]["max"] == 3
        assert config["chain"]["random"] is False
        assert config["chain"]["prefer_airport"] is False
        assert config["chain"]["hop_strategies"] == ["round_robin", None]
        assert config["chain"]["hop_sources"] == ["airport", None]
        assert "airportEnabled" in payload["updated"]
        assert "gatewayChainEnabled" in payload["updated"]

        # 完整订阅地址已存入运行时配置（输出中脱敏，不回显令牌）
        stored = MonitorStore().getRuntimeConfig()
        assert stored["airportEnabled"] is True
        assert stored["airportSubscriptionUrl"] == url
        assert stored["airportMaxNodes"] == 8
        assert stored["gatewayChainMax"] == 3
        assert stored["gatewayChainHopStrategies"] == ["round_robin", None]
        assert stored["gatewayChainHopSources"] == ["airport", None]

        # 只更新部分字段不影响其它覆盖
        payload = _payload(_call(server, "config_update", {"chain": {"max": 2}}))
        assert payload["config"]["chain"]["max"] == 2
        assert payload["config"]["airport"]["enabled"] is True

        # 非法值返回工具错误且不写入
        before = MonitorStore().getRuntimeConfig()
        error = _error_payload(_call(server, "config_update", {
            "airport": {"subscription_url": "ftp://bad"},
        }))
        assert "http" in error["error"]
        assert MonitorStore().getRuntimeConfig() == before

        # 空更新
        error = _error_payload(_call(server, "config_update", {}))
        assert "airport" in error["error"]

        payload = _payload(_call(server, "config_reset"))
        assert payload["cleared"] is True
        assert payload["runtime_overrides"] == []
        assert payload["config"]["airport"]["enabled"] is False
        assert payload["config"]["airport"]["subscription_url"] == ""
        assert payload["config"]["chain"]["enabled"] is False
        assert payload["config"]["chain"]["max"] == 2
        assert MonitorStore().getRuntimeConfig() == {}

    def test_config_reset_keeps_strategy_override(self, server):
        _payload(_call(server, "strategy_set", {"strategy": "round_robin"}))
        _payload(_call(server, "config_update", {"chain": {"enabled": True}}))
        payload = _payload(_call(server, "config_reset"))
        assert payload["config"]["chain"]["enabled"] is False
        strategy = _payload(_call(server, "strategy_get"))["strategy"]
        assert strategy["effective"] == "round_robin"


class TestMcpResourcesAndPrompts:

    def test_resources_and_prompt(self, server):
        resources = _rpc(server, "resources/list")["result"]["resources"]
        assert [item["uri"] for item in resources] == [
            "proxy-pool://status", "proxy-pool://config",
        ]
        assert _rpc(server, "resources/templates/list")["result"] == {"resourceTemplates": []}

        read = _rpc(server, "resources/read", {"uri": "proxy-pool://config"})["result"]
        assert read["contents"][0]["mimeType"] == "application/json"
        parsed = json.loads(read["contents"][0]["text"])
        assert "chain" in parsed["config"]

        read = _rpc(server, "resources/read", {"uri": "proxy-pool://status"})["result"]
        parsed = json.loads(read["contents"][0]["text"])
        assert parsed["pool"]["total"] == 3

        missing = _rpc(server, "resources/read", {"uri": "proxy-pool://nope"})
        assert missing["error"]["code"] == RESOURCE_NOT_FOUND

        prompts = _rpc(server, "prompts/list")["result"]["prompts"]
        assert [item["name"] for item in prompts] == ["proxy_pool_health_check"]
        prompt = _rpc(server, "prompts/get", {"name": "proxy_pool_health_check"})["result"]
        assert prompt["messages"][0]["role"] == "user"
        assert "pool_status" in prompt["messages"][0]["content"]["text"]
        bad = _rpc(server, "prompts/get", {"name": "missing"})
        assert bad["error"]["code"] == INVALID_PARAMS


class TestMcpWafTools:

    def test_waf_rules_list_defaults(self, server):
        payload = _payload(_call(server, "waf_rules_list"))
        assert payload["enabled"] is True
        assert payload["threshold"] == 2
        assert payload["counts"]["builtin"] >= 10
        assert payload["counts"]["custom"] == 0
        assert payload["counts"]["overridden"] == 0
        cloudflare = next(item for item in payload["rules"] if item["name"] == "cloudflare")
        assert cloudflare["builtin"] is True

    def test_waf_rule_save_modify_delete(self, server):
        payload = _payload(_call(server, "waf_rule_save", {
            "name": "acme_waf",
            "title": "Acme WAF",
            "headers": [{"name": "x-acme-waf", "value": "blocked", "score": 3}],
            "keywords": [{"value": "请求被拦截", "score": 2}],
            "status_codes": [403],
            "threshold": 2,
        }))
        assert payload["saved"] == "acme_waf"
        assert payload["counts"]["custom"] == 1
        rule = payload["rule"]
        assert rule["title"] == "Acme WAF"
        assert rule["builtin"] is False
        assert rule["headers"][0]["name"] == "x-acme-waf"
        assert rule["keywords"][0]["value"] == "请求被拦截"
        assert payload["rules"] and any(item["name"] == "acme_waf" for item in payload["rules"])

        # 部分更新
        payload = _payload(_call(server, "waf_rule_save", {
            "name": "acme_waf", "enabled": False,
        }))
        assert payload["rule"]["enabled"] is False
        assert payload["rule"]["headers"][0]["name"] == "x-acme-waf"
        assert payload["counts"]["custom"] == 1

        # 非法规则返回工具错误
        error = _error_payload(_call(server, "waf_rule_save", {
            "name": "empty_rule", "keywords": [],
        }))
        assert "至少需要" in error["error"]
        error = _error_payload(_call(server, "waf_rule_save", {
            "name": "bad name", "keywords": ["x"],
        }))
        assert "规则名称" in error["error"]

        # 修改内置规则
        payload = _payload(_call(server, "waf_rule_save", {
            "name": "cloudflare", "threshold": 4,
        }))
        assert payload["rule"]["overridden"] is True
        assert payload["rule"]["threshold"] == 4
        assert payload["counts"]["overridden"] == 1
        assert any(h["name"] == "cf-mitigated" for h in payload["rule"]["headers"])

        # 恢复内置默认
        payload = _payload(_call(server, "waf_rule_delete", {"name": "cloudflare"}))
        assert payload["restored"] is True
        assert payload["deleted"] is False
        assert payload["counts"]["overridden"] == 0
        cloudflare = next(item for item in payload["rules"] if item["name"] == "cloudflare")
        assert cloudflare["threshold"] is None and cloudflare["enabled"] is True
        error = _error_payload(_call(server, "waf_rule_delete", {"name": "cloudflare"}))
        assert "未被修改" in error["error"]

        # 删除自定义规则
        payload = _payload(_call(server, "waf_rule_delete", {"name": "acme_waf"}))
        assert payload["deleted"] is True
        assert payload["restored"] is False
        assert payload["counts"]["custom"] == 0
        error = _error_payload(_call(server, "waf_rule_delete", {"name": "acme_waf"}))
        assert "不存在" in error["error"]

    def test_waf_rule_save_requires_name(self, server):
        error = _error_payload(_call(server, "waf_rule_save", {"keywords": ["x"]}))
        assert "规则名称必填" in error["error"]


class TestMcpFetchUrl:

    def test_fetch_url_direct_proxy(self, server, handler):
        fake = FakeResponse()
        with patch("mcpServer.core.socket.create_connection", side_effect=OSError("no gateway")), \
             patch("mcpServer.core.requests.request", return_value=fake) as mock_request:
            payload = _payload(_call(server, "fetch_url", {
                "url": "https://example.com/page",
                "headers": {"X-Test": "yes"},
                "timeout": 12,
            }))
        assert payload["status"] == 200
        assert payload["via"] == "direct"
        assert payload["proxy"] == "2.2.2.2:443"
        assert payload["final_url"] == "https://example.com/final"
        assert payload["body"] == "hello world"
        assert payload["truncated"] is False
        assert payload["headers"]["X-Test"] == "1"
        assert fake.closed is True
        assert handler.get_calls[-1]["https"] is True

        kwargs = mock_request.call_args.kwargs
        assert mock_request.call_args.args[0] == "GET"
        assert mock_request.call_args.args[1] == "https://example.com/page"
        assert kwargs["headers"] == {"X-Test": "yes"}
        assert kwargs["proxies"] == {"http": "socks5h://2.2.2.2:443", "https": "socks5h://2.2.2.2:443"}
        assert kwargs["timeout"] == 12.0

    def test_fetch_url_truncation_and_direct_fallback_https(self, server, handler):
        handler.items = [Proxy("2.2.2.2:443", source="airport/nodeA", https=True, protocol="socks5")]
        fake = FakeResponse(body=b"x" * 1000)
        with patch("mcpServer.core.socket.create_connection", side_effect=OSError("no gateway")), \
             patch("mcpServer.core.requests.request", return_value=fake) as mock_request:
            payload = _payload(_call(server, "fetch_url", {
                "url": "https://example.com/big", "max_bytes": 256,
            }))
        assert payload["truncated"] is True
        assert len(payload["body"]) == 256
        kwargs = mock_request.call_args.kwargs
        assert kwargs["proxies"] == {"http": "socks5h://2.2.2.2:443", "https": "socks5h://2.2.2.2:443"}
        assert handler.get_calls[-1]["https"] is True

    def test_fetch_url_gateway_mode_and_auth(self, server, handler, monkeypatch):
        monkeypatch.setenv("GATEWAY_AUTH", "user:p@ss")
        fake = FakeResponse(headers={"Content-Type": "text/plain", "X-ProxyPool-WAF": "blocked"})
        with patch("mcpServer.core.socket.create_connection", return_value=FakeSocket()), \
             patch("mcpServer.core.requests.request", return_value=fake) as mock_request:
            payload = _payload(_call(server, "fetch_url", {"url": "http://example.com/"}))
        assert payload["via"] == "gateway"
        assert payload["proxy"] == "gateway 127.0.0.1:5011"
        assert payload["waf"] == "blocked"
        assert handler.get_calls == []
        proxies = mock_request.call_args.kwargs["proxies"]
        assert proxies["http"] == "http://user:p%40ss@127.0.0.1:5011"
        assert proxies["https"] == proxies["http"]
        headers = mock_request.call_args.kwargs["headers"]
        assert headers["X-ProxyPool-Timeout"] == "29.50"

    def test_fetch_url_gateway_504_becomes_timeout_tool_error(self, server, handler):
        fake = FakeResponse(
            body=b"Gateway Timeout", status_code=504,
            headers={"Content-Type": "text/plain", "X-ProxyPool-Error": "gateway-timeout"},
        )
        with patch("mcpServer.core.socket.create_connection", return_value=FakeSocket()), \
             patch("mcpServer.core.requests.request", return_value=fake) as mock_request:
            error = _error_payload(_call(server, "fetch_url", {
                "url": "http://example.com/", "timeout": 5,
            }))
        assert "请求超时" in error["error"]
        assert "timeout=5.0s" in error["error"]
        assert error["error_type"] == "timeout"
        assert error["retryable"] is True
        assert fake.closed is True
        headers = mock_request.call_args.kwargs["headers"]
        assert headers["X-ProxyPool-Timeout"] == "4.50"
        assert mock_request.call_args.kwargs["timeout"] == 5.0

    def test_fetch_url_gateway_strategy_override(self, server, handler):
        fake = FakeResponse()
        with patch("mcpServer.core.socket.create_connection", return_value=FakeSocket()), \
             patch("mcpServer.core.requests.request", return_value=fake) as mock_request:
            payload = _payload(_call(server, "fetch_url", {
                "url": "http://example.com/", "strategy": "weighted", "timeout": 8,
            }))
        assert payload["via"] == "gateway"
        proxies = mock_request.call_args.kwargs["proxies"]
        # 无网关认证时也可通过 Proxy-Authorization 用户名临时指定策略
        assert proxies["http"] == "http://weighted:x@127.0.0.1:5011"
        assert proxies["https"] == proxies["http"]
        assert mock_request.call_args.kwargs["headers"]["X-ProxyPool-Timeout"] == "7.50"

    def test_fetch_url_gateway_strategy_override_keeps_auth_password(self, server, handler, monkeypatch):
        monkeypatch.setenv("GATEWAY_AUTH", "user:p@ss")
        fake = FakeResponse()
        with patch("mcpServer.core.socket.create_connection", return_value=FakeSocket()), \
             patch("mcpServer.core.requests.request", return_value=fake) as mock_request:
            _payload(_call(server, "fetch_url", {
                "url": "https://example.com/", "strategy": "round_robin", "timeout": 5,
            }))
        proxies = mock_request.call_args.kwargs["proxies"]
        assert proxies["https"] == "http://round_robin:p%40ss@127.0.0.1:5011"

    def test_fetch_url_unknown_strategy_is_tool_error(self, server, handler):
        error = _error_payload(_call(server, "fetch_url", {
            "url": "http://example.com/", "strategy": "magic",
        }))
        assert "未知策略" in error["error"]

    def test_fetch_url_timeout_exception_has_clear_message(self, server, handler):
        with patch("mcpServer.core.socket.create_connection", return_value=FakeSocket()), \
             patch("mcpServer.core.requests.request",
                   side_effect=requests.exceptions.ReadTimeout("Read timed out")):
            error = _error_payload(_call(server, "fetch_url", {
                "url": "http://example.com/", "timeout": 5,
            }))
        assert "请求超时" in error["error"]
        assert "timeout=5.0s" in error["error"]
        assert "via=gateway" in error["error"]
        assert error["error_type"] == "timeout"
        assert error["retryable"] is True

    def test_fetch_url_strips_user_supplied_internal_timeout_header(self, server, handler):
        fake = FakeResponse()
        with patch("mcpServer.core.socket.create_connection", side_effect=OSError("no gateway")), \
             patch("mcpServer.core.requests.request", return_value=fake) as mock_request:
            _payload(_call(server, "fetch_url", {
                "url": "http://example.com/",
                "headers": {"X-ProxyPool-Timeout": "999", "X-Test": "yes"},
            }))
        headers = mock_request.call_args.kwargs["headers"]
        assert "X-ProxyPool-Timeout" not in headers
        assert headers == {"X-Test": "yes"}

    def test_fetch_url_validation_errors(self, server):
        assert "http" in _error_payload(_call(server, "fetch_url", {"url": "ftp://x"}))["error"]
        assert "url" in _error_payload(_call(server, "fetch_url", {}))["error"]
        assert "method" in _error_payload(_call(server, "fetch_url", {
            "url": "http://example.com", "method": "TRACE",
        }))["error"]

    def test_fetch_url_no_proxy(self, server, handler):
        handler.items = []
        with patch("mcpServer.core.socket.create_connection", side_effect=OSError("no gateway")):
            error = _error_payload(_call(server, "fetch_url", {"url": "http://example.com"}))
        assert "代理池" in error["error"]
        assert error["error_type"] == "no_proxy"
        assert error["retryable"] is True


class TestMcpHelpersAndStdio:

    def test_mask_url(self):
        assert _maskUrl("") == ""
        masked = _maskUrl("https://air.example/sub?token=abc&x=1")
        assert masked == "https://air.example/sub?***"
        assert "abc" not in masked
        assert _maskUrl("not a url without query").find("token") == -1

    def test_sanitize_config_does_not_mutate(self):
        original = {"airport": {"subscription_url": "https://a/b?token=xyz", "enabled": True}}
        sanitized = _sanitizeConfig(original)
        assert sanitized["airport"]["subscription_url"] == "https://a/b?***"
        assert sanitized["airport"]["subscription_url_configured"] is True
        assert original["airport"]["subscription_url"] == "https://a/b?token=xyz"

    def test_unknown_tool_returns_jsonrpc_error(self, server):
        response = _call(server, "no_such_tool")
        assert response["error"]["code"] == INVALID_PARAMS
        assert "no_such_tool" in response["error"]["message"]

    def test_stdio_transport_roundtrip(self):
        from mcpServer.stdioTransport import runStdio

        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "pytest", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        lines = "\n".join(json.dumps(item) for item in messages) + "\nnot-json\n"
        output = io.BytesIO()
        runStdio(io.BytesIO(lines.encode("utf-8")), output)
        responses = [json.loads(line) for line in output.getvalue().decode("utf-8").splitlines() if line.strip()]
        assert len(responses) == 3
        assert responses[0]["id"] == 1
        assert responses[0]["result"]["serverInfo"]["name"] == "proxy-pool-mcp"
        assert responses[1]["id"] == 2
        assert len(responses[1]["result"]["tools"]) == 15
        assert responses[2]["error"]["code"] == PARSE_ERROR
        # 通知不会产生输出，stdout 也没有横幅/日志污染
        raw_text = output.getvalue().decode("utf-8")
        assert "notifications/initialized" not in raw_text
        assert "***" not in raw_text
