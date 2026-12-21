# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_monitor_store.py
   Description :   监控指标 SQLite 存储测试
   Author :        JHao
   date：          2026/10/26
-------------------------------------------------
   Change Activity:
                   2026/10/26:
-------------------------------------------------
"""
__author__ = 'JHao'

from helper.proxy import Proxy
from monitor.monitorStore import MonitorStore
from util.singleton import Singleton


def _proxies():
    return [
        Proxy("1.1.1.1:80", source="srcA", region="CN", https=False, fail_count=0),
        Proxy("2.2.2.2:443", source="srcB/srcA", region="US", https=True, fail_count=2),
    ]


class TestProxySnapshot:

    def test_record_and_read_snapshot(self):
        store = MonitorStore()
        store.recordProxySnapshot(_proxies())

        points = store.getProxySnapshots(24)
        assert len(points) == 1
        point = points[0]
        assert point["total"] == 2
        assert point["http"] == 1
        assert point["https"] == 1
        assert point["sources"] == {"srcA": 2, "srcB": 1}
        assert point["regions"] == {"CN": 1, "US": 1}

    def test_same_minute_is_throttled(self):
        store = MonitorStore()
        store.recordProxySnapshot(_proxies())
        store.recordProxySnapshot([])

        points = store.getProxySnapshots(24)
        assert len(points) == 1
        assert points[0]["total"] == 2


class TestGatewayMetrics:

    def test_summary_and_series(self):
        store = MonitorStore()
        store.recordGatewayRequest(
            target="http://example.com/",
            proxy="1.1.1.1:80",
            status=200,
            success=True,
            retries=0,
            waf_hits=[],
            latency_ms=10,
        )
        store.recordGatewayRequest(
            target="http://example.com/",
            proxy="2.2.2.2:80",
            status=403,
            success=False,
            retries=1,
            waf_hits=[{
                "rule": "cloudflare",
                "score": 5,
                "target": "http://example.com/",
                "proxy": "2.2.2.2:80",
                "retried": False,
                "blocked": True,
            }],
            latency_ms=30,
            blocked=True,
        )
        store.flush()

        summary = store.getGatewaySummary(24)
        assert summary["requests"] == 2
        assert summary["success"] == 1
        assert summary["errors"] == 0
        assert summary["waf_detected"] == 1
        assert summary["waf_blocked"] == 1
        assert summary["retries"] == 1
        assert summary["success_rate"] == 50.0
        assert summary["avg_latency_ms"] == 20.0

        series = store.getGatewaySeries(24)
        assert len(series) == 1
        assert series[0]["requests"] == 2
        assert series[0]["ts"] % 60 == 0

        rules = store.getWafRuleCounts(24)
        assert rules == [{"rule": "cloudflare", "count": 1, "blocked": 1}]

        recent = store.getRecentWafEvents(10)
        assert len(recent) == 1
        assert recent[0]["rule"] == "cloudflare"
        assert recent[0]["blocked"] == 1
        store.stop()

    def test_retried_waf_counts(self):
        store = MonitorStore()
        store.recordGatewayRequest(
            target="http://example.com/",
            proxy="1.1.1.1:80",
            status=200,
            success=True,
            retries=1,
            waf_hits=[{
                "rule": "akamai",
                "score": 4,
                "target": "http://example.com/",
                "proxy": "1.1.1.1:80",
                "retried": True,
                "blocked": False,
            }],
            latency_ms=50,
        )
        store.flush()

        summary = store.getGatewaySummary(24)
        assert summary["requests"] == 1
        assert summary["success"] == 1
        assert summary["waf_detected"] == 1
        assert summary["waf_blocked"] == 0
        assert summary["retries"] == 1

        rules = store.getWafRuleCounts(24)
        assert rules == [{"rule": "akamai", "count": 1, "blocked": 0}]
        store.stop()


class TestRuntimeStrategy:

    def test_set_get_reset(self):
        store = MonitorStore()
        assert store.getRuntimeStrategy("random") == "random"

        assert store.setRuntimeStrategy("weighted") is True
        assert store.getRuntimeStrategy("random") == "weighted"

        assert store.setRuntimeStrategy(None) is True
        assert store.getRuntimeStrategy("random") == "random"

    def test_disabled_store(self, monkeypatch):
        Singleton._inst.clear()
        monkeypatch.setenv("MONITOR_ENABLED", "false")
        store = MonitorStore()

        assert store.enabled is False
        assert store.getProxySnapshots(24) == []
        assert store.getGatewaySummary(24)["requests"] == 0
        assert store.getRuntimeStrategy("random") == "random"
        assert store.health()["ok"] is False


class TestChainStats:
    """多级代理链统计"""

    def _record(self, store, proxy, success=True, blocked=False, latency=10):
        store.recordGatewayRequest(
            target="http://example.com/",
            proxy=proxy,
            status=200 if success else 403,
            success=success,
            retries=0,
            waf_hits=[],
            latency_ms=latency,
            blocked=blocked,
        )

    def test_chain_stats(self):
        store = MonitorStore()
        self._record(store, "1.1.1.1:80", latency=10)
        self._record(store, "1.1.1.1:80 > 2.2.2.2:8080", latency=20)
        self._record(store, "10.0.0.1:1080 > 2.2.2.2:8080 > 3.3.3.3:3128",
                     latency=60)
        self._record(store, "9.9.9.9:8080", success=False, blocked=True,
                     latency=30)
        store.flush()

        stats = store.getChainStats(24)
        assert stats["requests"] == 4
        assert stats["success"] == 3
        assert stats["blocked"] == 1
        assert stats["success_rate"] == 75.0
        assert stats["avg_depth"] == 1.75
        assert stats["avg_latency_ms"] == 30.0

        depths = {row["depth"]: row for row in stats["depths"]}
        assert depths[1]["requests"] == 2
        assert depths[1]["success_rate"] == 50.0
        assert depths[2]["requests"] == 1
        assert depths[3]["requests"] == 1

        assert {row["proxy"] for row in stats["top"]} == {
            "1.1.1.1:80", "1.1.1.1:80 > 2.2.2.2:8080",
            "10.0.0.1:1080 > 2.2.2.2:8080 > 3.3.3.3:3128", "9.9.9.9:8080",
        }
        top = {row["proxy"]: row for row in stats["top"]}
        assert top["1.1.1.1:80 > 2.2.2.2:8080"]["depth"] == 2
        assert top["1.1.1.1:80 > 2.2.2.2:8080"]["first_hop"] == "1.1.1.1:80"

        first_hops = {row["first_hop"]: row for row in stats["first_hops"]}
        assert first_hops["1.1.1.1:80"]["requests"] == 2
        assert first_hops["10.0.0.1:1080"]["requests"] == 1
        assert first_hops["9.9.9.9:8080"]["requests"] == 1
        store.stop()

    def test_chain_stats_ignores_empty_proxy(self):
        store = MonitorStore()
        store.recordGatewayRequest(
            target="http://example.com/", proxy="", status=502,
            success=False, retries=0, waf_hits=[], latency_ms=5,
        )
        store.flush()

        stats = store.getChainStats(24)
        assert stats["requests"] == 0
        assert stats["depths"] == []
        assert stats["top"] == []
        store.stop()

    def test_chain_stats_empty_store(self):
        store = MonitorStore()
        stats = store.getChainStats(24)
        assert stats["requests"] == 0
        assert stats["success_rate"] == 0.0
        assert stats["avg_depth"] == 0.0
        assert stats["depths"] == []
        store.stop()


class TestRuntimeConfig:

    def test_set_get_clear(self):
        store = MonitorStore()
        assert store.getRuntimeConfig() == {}

        overrides = {
            "airportEnabled": True,
            "airportSubscriptionUrl": "https://air.example/sub",
            "gatewayChainEnabled": True,
        }
        assert store.setRuntimeConfig(overrides) is True
        assert store.getRuntimeConfig() == overrides

        assert store.clearRuntimeConfig() is True
        assert store.getRuntimeConfig() == {}
        store.stop()

    def test_persisted_across_store_reload(self):
        store = MonitorStore()
        store.setRuntimeConfig({"airportEnabled": True})
        store.stop()
        # 新进程/新实例从 SQLite 重新读取
        Singleton._inst.pop(MonitorStore, None)
        fresh = MonitorStore()
        assert fresh.getRuntimeConfig() == {"airportEnabled": True}
        fresh.stop()


class TestWafRulesOverride:

    def test_set_get_clear(self):
        store = MonitorStore()
        assert store.getWafRulesOverride() == {}

        override = {
            "builtin": {"cloudflare": {"name": "cloudflare", "enabled": False}},
            "custom": [{"name": "acme", "keywords": [{"value": "blocked", "score": 2}]}],
        }
        assert store.setWafRulesOverride(override) is True
        assert store.getWafRulesOverride() == override

        # 返回值是深拷贝，外部修改不影响缓存/存储
        cached = store.getWafRulesOverride()
        cached["custom"][0]["name"] = "changed"
        assert store.getWafRulesOverride() == override

        assert store.clearWafRulesOverride() is True
        assert store.getWafRulesOverride() == {}
        store.stop()

    def test_persisted_across_store_reload(self):
        store = MonitorStore()
        store.setWafRulesOverride({"custom": [{"name": "acme", "keywords": ["x"]}]})
        store.stop()
        Singleton._inst.pop(MonitorStore, None)
        fresh = MonitorStore()
        payload = fresh.getWafRulesOverride()
        assert payload["custom"][0]["name"] == "acme"
        fresh.clearWafRulesOverride()
        fresh.stop()


class TestMonitorHealth:

    def test_health_ok(self):
        store = MonitorStore()
        health = store.health()
        assert health["ok"] is True
        assert health["enabled"] is True
        assert health["size"] >= 0
