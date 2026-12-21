# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_monitor_api.py
   Description :   监控工作台 API 测试
   Author :        JHao
   date：          2026/10/26
-------------------------------------------------
   Change Activity:
                   2026/10/26:
-------------------------------------------------
"""
__author__ = 'JHao'

from helper.proxy import Proxy


def _login(client, username="admin", password="test-password"):
    return client.post(
        "/dashboard/api/login",
        json={"username": username, "password": password},
    )


def _proxy_list():
    return [
        Proxy("1.1.1.1:80", source="srcA", region="CN", https=False,
              protocol="http", fail_count=0, check_count=10, last_time="2026-10-26 10:00:00"),
        Proxy("2.2.2.2:443", source="srcB/srcA", region="US", https=True,
              protocol="https", fail_count=2, check_count=20, last_time="2026-10-26 11:00:00"),
        Proxy("3.3.3.3:8080", source="srcB", region="CN", https=False,
              protocol="socks5", fail_count=1, check_count=5, last_time="2026-10-26 09:00:00"),
    ]


class TestMonitorAuth:

    def test_requires_login(self, client):
        resp = client.get("/dashboard/api/overview")
        assert resp.status_code == 401

    def test_wrong_login(self, client):
        resp = _login(client, password="wrong")
        assert resp.status_code == 401

    def test_non_ascii_password(self, client, monkeypatch):
        monkeypatch.setenv("MONITOR_AUTH_PASSWORD", "中文密码")
        resp = _login(client, password="中文密码")
        assert resp.status_code == 200

    def test_login_session_logout(self, client, mocks):
        mocks["getAll"].return_value = []

        resp = _login(client)
        assert resp.status_code == 200
        assert resp.get_json()["user"] == "admin"

        resp = client.get("/dashboard/api/session")
        assert resp.status_code == 200
        assert resp.get_json()["authenticated"] is True

        resp = client.post("/dashboard/api/logout")
        assert resp.status_code == 200

        resp = client.get("/dashboard/api/overview")
        assert resp.status_code == 401


class TestMonitorOverview:

    def test_overview(self, client, mocks):
        _login(client)
        mocks["getAll"].return_value = _proxy_list()

        resp = client.get("/dashboard/api/overview")
        assert resp.status_code == 200
        data = resp.get_json()

        assert data["pool"]["total"] == 3
        assert data["pool"]["http"] == 2
        assert data["pool"]["https"] == 1
        assert data["pool"]["https_supported"] == 1
        # 协议分布按代理实际 protocol 统计，而非 HTTPS 支持布尔值
        assert data["pool"]["protocols"] == {"http": 1, "https": 1, "socks5": 1}
        assert data["pool"]["healthy"] == 1
        assert data["pool"]["failing"] == 2
        assert data["pool"]["sources"]["srcA"] == 2
        assert data["gateway"]["requests"] == 0
        assert data["chains"]["requests"] == 0
        assert data["chains"]["depths"] == []
        assert data["chains"]["top"] == []
        assert data["waf"]["rules_24h"] == []
        assert data["strategy"]["effective"] == "random"
        assert data["config"]["version"]
        assert data["config"]["chain"]["enabled"] is False
        assert data["config"]["chain"]["hop_strategies"] == []


class TestMonitorProxies:

    def test_pagination_and_filters(self, client, mocks):
        _login(client)
        mocks["getAll"].return_value = _proxy_list()

        resp = client.get("/dashboard/api/proxies?page=1&page_size=2")
        data = resp.get_json()
        assert data["total"] == 3
        assert len(data["items"]) == 2
        assert data["sources"] == ["srcA", "srcB"]
        assert data["protocols"] == ["http", "https", "socks5"]

        resp = client.get("/dashboard/api/proxies?https=https")
        data = resp.get_json()
        assert data["total"] == 1
        assert data["items"][0]["proxy"] == "2.2.2.2:443"

        # 实际协议过滤：socks5 节点即使不支持 HTTPS 也归入 SOCKS5
        resp = client.get("/dashboard/api/proxies?protocol=socks5")
        data = resp.get_json()
        assert data["total"] == 1
        assert data["items"][0]["proxy"] == "3.3.3.3:8080"
        assert data["items"][0]["protocol"] == "socks5"

        resp = client.get("/dashboard/api/proxies?protocol=http")
        data = resp.get_json()
        assert data["total"] == 1
        assert data["items"][0]["proxy"] == "1.1.1.1:80"

        resp = client.get("/dashboard/api/proxies?q=3.3.3.3")
        data = resp.get_json()
        assert data["total"] == 1
        assert data["items"][0]["proxy"] == "3.3.3.3:8080"

        resp = client.get("/dashboard/api/proxies?source=srcB")
        data = resp.get_json()
        assert data["total"] == 2

        resp = client.get("/dashboard/api/proxies?status=failing")
        data = resp.get_json()
        assert data["total"] == 2

        resp = client.get("/dashboard/api/proxies?sort=fail_count&order=desc")
        data = resp.get_json()
        assert data["items"][0]["fail_count"] == 2

    def test_delete_proxy(self, client, mocks):
        _login(client)
        mocks["delete"].return_value = True

        resp = client.post(
            "/dashboard/api/proxies/delete",
            json={"proxy": "1.1.1.1:80"},
        )
        assert resp.status_code == 200
        assert resp.get_json()["src"] is True
        mocks["delete"].assert_called_once()
        assert mocks["delete"].call_args[0][0].proxy == "1.1.1.1:80"


class TestMonitorStrategy:

    def test_set_and_reset_strategy(self, client, mocks):
        _login(client)
        mocks["getAll"].return_value = _proxy_list()

        resp = client.post(
            "/dashboard/api/strategy",
            json={"strategy": "round_robin"},
        )
        assert resp.status_code == 200
        assert resp.get_json()["strategy"]["effective"] == "round_robin"

        # /get 应使用运行时覆盖策略
        proxy = Proxy("1.1.1.1:80", source="srcA")
        mocks["get"].return_value = proxy
        mocks["get"].reset_mock()
        resp = client.get("/get/")
        assert resp.status_code == 200
        mocks["get"].assert_called_once_with(
            False, strategy="round_robin", key="api:get:http"
        )

        resp = client.post(
            "/dashboard/api/strategy",
            json={"strategy": "not-exist"},
        )
        assert resp.status_code == 400

        resp = client.post(
            "/dashboard/api/strategy",
            json={"strategy": None},
        )
        assert resp.status_code == 200
        assert resp.get_json()["strategy"]["effective"] == "random"


class TestMonitorData:

    def test_trends_waf_config_health(self, client, mocks):
        _login(client)
        mocks["getAll"].return_value = _proxy_list()

        # overview 会写入快照
        assert client.get("/dashboard/api/overview").status_code == 200

        resp = client.get("/dashboard/api/trends?hours=24")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data["proxy"]) == 1
        assert data["proxy"][0]["total"] == 3

        resp = client.get("/dashboard/api/waf?hours=24")
        assert resp.status_code == 200
        assert resp.get_json()["rules"] == []

        resp = client.get("/dashboard/api/chains?hours=24")
        assert resp.status_code == 200
        chains = resp.get_json()["chains"]
        assert chains["requests"] == 0
        assert chains["depths"] == []
        assert chains["top"] == []
        assert chains["first_hops"] == []

        resp = client.get("/dashboard/api/config")
        assert resp.status_code == 200
        assert resp.get_json()["config"]["monitor"]["enabled"] is True

        resp = client.get("/dashboard/api/health")
        assert resp.status_code == 200
        assert resp.get_json()["store"]["ok"] is True

    def test_chains_endpoint_returns_aggregated_data(self, client, mocks):
        """代理链统计：单级 + 两级请求都能在接口中聚合"""
        _login(client)
        mocks["getAll"].return_value = _proxy_list()

        from monitor.monitorStore import MonitorStore
        store = MonitorStore()
        store.recordGatewayRequest(
            target="http://example.com/", proxy="1.1.1.1:80",
            status=200, success=True, retries=0, waf_hits=[], latency_ms=10,
        )
        store.recordGatewayRequest(
            target="http://example.com/", proxy="1.1.1.1:80 > 2.2.2.2:8080",
            status=200, success=True, retries=0, waf_hits=[], latency_ms=30,
        )
        store.flush()

        resp = client.get("/dashboard/api/chains?hours=24&top=10")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["code"] == 0
        chains = payload["chains"]
        assert chains["requests"] == 2
        assert chains["success_rate"] == 100.0
        assert chains["avg_depth"] == 1.5
        depths = {row["depth"]: row["requests"] for row in chains["depths"]}
        assert depths == {1: 1, 2: 1}
        top_proxies = {row["proxy"] for row in chains["top"]}
        assert "1.1.1.1:80 > 2.2.2.2:8080" in top_proxies
        first_hops = {row["first_hop"]: row["requests"] for row in chains["first_hops"]}
        assert first_hops["1.1.1.1:80"] == 2


class TestMonitorRuntimeConfig:
    """前端保存机场订阅 / 多级代理链运行时配置"""

    def test_requires_login(self, client):
        resp = client.post("/dashboard/api/config", json={"airport": {"enabled": True}})
        assert resp.status_code == 401

    def test_update_airport_and_chain_then_reset(self, client, mocks):
        _login(client)
        mocks["getAll"].return_value = _proxy_list()

        payload = {
            "airport": {
                "enabled": True,
                "subscription_url": "https://airport.example/sub?token=abc",
                "max_nodes": 8,
            },
            "chain": {
                "enabled": True,
                "max": 3,
                "random": False,
                "prefer_airport": False,
                "hop_strategies": ["round_robin", "random"],
                "hop_sources": ["airport", "-"],
            },
        }
        resp = client.post("/dashboard/api/config", json=payload)
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["code"] == 0
        cfg = data["config"]
        assert cfg["airport"]["enabled"] is True
        assert cfg["airport"]["subscription_url"] == "https://airport.example/sub?token=abc"
        assert cfg["airport"]["max_nodes"] == 8
        assert cfg["chain"]["enabled"] is True
        assert cfg["chain"]["max"] == 3
        assert cfg["chain"]["random"] is False
        assert cfg["chain"]["prefer_airport"] is False
        assert cfg["chain"]["hop_strategies"] == ["round_robin", "random"]
        assert cfg["chain"]["hop_sources"] == ["airport", None]
        assert "airportEnabled" in cfg["runtime_overrides"]
        assert "gatewayChainEnabled" in cfg["runtime_overrides"]

        # overview 与 config 接口都反映运行时配置
        overview = client.get("/dashboard/api/overview").get_json()
        assert overview["config"]["airport"]["enabled"] is True
        config_data = client.get("/dashboard/api/config").get_json()["config"]
        assert config_data["chain"]["enabled"] is True
        assert config_data["airport"]["max_nodes"] == 8

        # 部分更新：只改 chain.max，其它覆盖保留
        resp = client.post("/dashboard/api/config", json={"chain": {"max": 2}})
        assert resp.status_code == 200
        cfg2 = resp.get_json()["config"]
        assert cfg2["chain"]["max"] == 2
        assert cfg2["airport"]["enabled"] is True

        # 恢复默认
        resp = client.post("/dashboard/api/config/reset")
        assert resp.status_code == 200
        cfg3 = resp.get_json()["config"]
        assert cfg3["airport"]["enabled"] is False
        assert cfg3["airport"]["subscription_url"] == ""
        assert cfg3["chain"]["enabled"] is False
        assert cfg3["chain"]["max"] == 2
        assert cfg3["runtime_overrides"] == []

    def test_invalid_subscription_url(self, client):
        _login(client)
        resp = client.post(
            "/dashboard/api/config",
            json={"airport": {"subscription_url": "ftp://bad.example/sub"}},
        )
        assert resp.status_code == 400
        assert "http" in resp.get_json()["src"]

    def test_invalid_hop_strategy(self, client):
        _login(client)
        resp = client.post(
            "/dashboard/api/config",
            json={"chain": {"hop_strategies": ["not-a-strategy"]}},
        )
        assert resp.status_code == 400
        assert "未知策略" in resp.get_json()["src"]

    def test_invalid_values_do_not_save(self, client):
        _login(client)
        resp = client.post("/dashboard/api/config", json={"chain": {"max": 999}})
        assert resp.status_code == 400
        assert "最大级数" in resp.get_json()["src"]

        config_data = client.get("/dashboard/api/config").get_json()["config"]
        assert config_data["runtime_overrides"] == []


class TestMonitorStream:

    def test_stream_requires_login(self, client):
        resp = client.get("/dashboard/api/stream")
        assert resp.status_code == 401

    def test_stream_events(self, client, mocks):
        _login(client)
        mocks["getAll"].return_value = _proxy_list()

        resp = client.get("/dashboard/api/stream", buffered=False)
        assert resp.status_code == 200
        assert resp.mimetype == "text/event-stream"

        try:
            first = next(iter(resp.response)).decode("utf-8")
            assert "event: hello" in first or "event: pool" in first
            assert "data:" in first
        finally:
            resp.close()


class TestMonitorStatic:

    def test_index_served(self, client):
        resp = client.get("/dashboard/")
        assert resp.status_code == 200
        assert b"<div id=\"root\">" in resp.data

    def test_unknown_api_returns_404(self, client):
        resp = client.get("/dashboard/api/not-exist")
        assert resp.status_code == 404


class TestWafFingerprintRules:
    """WAF 指纹规则在线添加 / 修改 / 恢复默认"""

    def test_requires_login(self, client):
        assert client.get("/dashboard/api/waf/rules").status_code == 401
        assert client.post("/dashboard/api/waf/rules",
                           json={"name": "x", "keywords": ["x"]}).status_code == 401
        assert client.delete("/dashboard/api/waf/rules/x").status_code == 401
        assert client.post("/dashboard/api/waf/rules/reset").status_code == 401

    def test_list_default_rules(self, client):
        _login(client)
        resp = client.get("/dashboard/api/waf/rules")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["code"] == 0
        assert data["enabled"] is True
        assert data["threshold"] == 2
        rules = data["rules"]
        counts = data["counts"]
        assert counts["builtin"] == len(rules) >= 10
        assert counts["overridden"] == 0
        assert counts["custom"] == 0
        assert counts["total"] == len(rules)
        cloudflare = next(item for item in rules if item["name"] == "cloudflare")
        assert cloudflare["title"] == "Cloudflare"
        assert cloudflare["builtin"] is True
        assert cloudflare["overridden"] is False
        assert any(header["name"] == "cf-mitigated" for header in cloudflare["headers"])

    def test_add_modify_delete_custom_rule(self, client, mocks):
        _login(client)
        payload = {
            "name": "acme_waf",
            "title": "Acme WAF",
            "headers": [
                {"name": "X-Acme-WAF", "value": "blocked", "score": 3},
                {"name": "x-acme-*", "value": "", "score": 1},
            ],
            "keywords": [{"value": "请求被拦截", "score": 2}],
            "status_codes": [403],
            "threshold": 2,
        }
        resp = client.post("/dashboard/api/waf/rules", json=payload)
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["saved"] == "acme_waf"
        assert data["counts"]["custom"] == 1
        rule = data["rule"]
        assert rule["name"] == "acme_waf"
        assert rule["builtin"] is False
        assert rule["source"] == "custom"
        assert rule["enabled"] is True
        assert rule["threshold"] == 2
        assert rule["headers"] == [
            {"name": "x-acme-waf", "value": "blocked", "score": 3},
            {"name": "x-acme-*", "value": None, "score": 1},
        ]
        assert rule["keywords"] == [{"value": "请求被拦截", "score": 2}]

        # 工作台配置摘要同步反映指纹数量
        mocks["getAll"].return_value = []
        overview = client.get("/dashboard/api/overview").get_json()
        assert overview["config"]["waf"]["fingerprints"]["custom"] == 1

        # 部分修改：只提交 enabled，其余字段沿用已有规则
        resp = client.post("/dashboard/api/waf/rules", json={"name": "acme_waf", "enabled": False})
        assert resp.status_code == 200
        data = resp.get_json()
        rule = data["rule"]
        assert rule["enabled"] is False
        assert rule["headers"] == payload_headers_expected()
        assert data["counts"]["custom"] == 1

        # 修改关键词与状态码
        resp = client.post("/dashboard/api/waf/rules", json={
            "name": "acme_waf",
            "keywords": [{"value": "new block", "score": 5}],
            "status_codes": [],
        })
        assert resp.status_code == 200
        rule = resp.get_json()["rule"]
        assert rule["keywords"] == [{"value": "new block", "score": 5}]
        assert rule["status_codes"] == []
        assert rule["enabled"] is False
        assert rule["headers"] == payload_headers_expected()

        # 删除自定义规则
        resp = client.delete("/dashboard/api/waf/rules/acme_waf")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["deleted"] is True
        assert data["restored"] is False
        assert data["counts"]["custom"] == 0
        assert all(item["name"] != "acme_waf" for item in data["rules"])
        assert client.delete("/dashboard/api/waf/rules/acme_waf").status_code == 400

    def test_modify_builtin_and_restore_default(self, client):
        _login(client)
        baseline = next(
            item for item in client.get("/dashboard/api/waf/rules").get_json()["rules"]
            if item["name"] == "cloudflare"
        )

        resp = client.post("/dashboard/api/waf/rules",
                           json={"name": "cloudflare", "enabled": False})
        assert resp.status_code == 200
        data = resp.get_json()
        rule = data["rule"]
        assert rule["builtin"] is True
        assert rule["overridden"] is True
        assert rule["enabled"] is False
        assert data["counts"]["overridden"] == 1
        assert data["counts"]["builtin"] == len([r for r in data["rules"] if r["builtin"]])
        assert rule["headers"] == baseline["headers"]
        assert rule["keywords"] == baseline["keywords"]

        resp = client.post("/dashboard/api/waf/rules", json={
            "name": "cloudflare",
            "keywords": [{"value": "custom challenge", "score": 3}],
            "threshold": 4,
        })
        assert resp.status_code == 200
        rule = resp.get_json()["rule"]
        assert rule["overridden"] is True
        assert rule["enabled"] is False
        assert rule["threshold"] == 4
        assert rule["keywords"] == [{"value": "custom challenge", "score": 3}]
        assert rule["headers"] == baseline["headers"]

        # 恢复内置默认
        resp = client.delete("/dashboard/api/waf/rules/cloudflare")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["restored"] is True
        assert data["deleted"] is False
        assert data["counts"]["overridden"] == 0
        restored = next(item for item in data["rules"] if item["name"] == "cloudflare")
        assert restored["overridden"] is False
        assert restored["enabled"] is True
        assert restored["threshold"] is None
        assert restored["keywords"] == baseline["keywords"]
        assert client.delete("/dashboard/api/waf/rules/cloudflare").status_code == 400

    def test_reset_all_runtime_rules(self, client):
        _login(client)
        assert client.post("/dashboard/api/waf/rules", json={
            "name": "acme_waf", "headers": [{"name": "x-acme", "score": 2}],
        }).status_code == 200
        assert client.post("/dashboard/api/waf/rules", json={
            "name": "cloudflare", "enabled": False,
        }).status_code == 200

        resp = client.post("/dashboard/api/waf/rules/reset")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["counts"]["custom"] == 0
        assert data["counts"]["overridden"] == 0
        assert all(item["name"] != "acme_waf" for item in data["rules"])
        cloudflare = next(item for item in data["rules"] if item["name"] == "cloudflare")
        assert cloudflare["enabled"] is True
        assert cloudflare["overridden"] is False
        assert next(r for r in data["rules"] if r["name"] == "cloudflare")["title"] == "Cloudflare"

    def test_invalid_payloads_rejected(self, client):
        _login(client)
        cases = [
            ({"name": "acme", "keywords": []}, "至少需要"),
            ({"name": "bad name", "keywords": ["x"]}, "规则名称"),
            ({"name": "custom", "keywords": ["x"]}, "保留名称"),
            ({"name": "acme", "keywords": ["x"], "threshold": 99}, "1~20"),
            ({"name": "acme", "headers": [{"name": "x-a", "score": 0}]}, "1~20"),
            ({"name": "acme", "keywords": ["x"], "status_codes": [99]}, "100~599"),
            ({"name": "acme", "keywords": "not-a-list"}, "必须是数组"),
            ({}, "规则名称必填"),
            ("not-an-object", "规则格式错误"),
        ]
        for payload, fragment in cases:
            resp = client.post("/dashboard/api/waf/rules", json=payload)
            assert resp.status_code == 400, (payload, resp.get_json())
            assert fragment in resp.get_json()["src"], (payload, resp.get_json())

        data = client.get("/dashboard/api/waf/rules").get_json()
        assert data["counts"]["custom"] == 0
        assert data["counts"]["overridden"] == 0
        assert all(item["name"] != "acme" for item in data["rules"])


def payload_headers_expected():
    return [
        {"name": "x-acme-waf", "value": "blocked", "score": 3},
        {"name": "x-acme-*", "value": None, "score": 1},
    ]
