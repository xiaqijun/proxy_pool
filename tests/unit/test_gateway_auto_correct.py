# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_gateway_auto_correct.py
   Description :   网关自动纠错：代理健康熔断、冷却退避与半开探测测试
   Author :        JHao
   date：          2026/12/24
-------------------------------------------------
   Change Activity:
                   2026/12/24: 新增自动纠错健康表与选路过滤测试
-------------------------------------------------
"""
__author__ = 'JHao'

import time
from unittest.mock import patch

from gateway.proxyGateway import ProxyGateway
from helper.proxy import Proxy


class _FakeHandler(object):
    """按 exclude / source 过滤并记录每次选路调用"""

    def __init__(self, proxies):
        self.proxies = list(proxies)
        self.calls = []

    def get(self, https=False, strategy=None, key=None, exclude=None, source=None, **kwargs):
        excluded = set(exclude or ())
        self.calls.append({"https": https, "exclude": excluded, "source": source, "strategy": strategy})
        for proxy in self.proxies:
            if proxy.proxy in excluded:
                continue
            if source and source.lower() not in str(getattr(proxy, "source", "") or "").lower():
                continue
            return proxy
        return None


def _make_gateway(monkeypatch, threshold="2", cooldown="0.2", max_cooldown="0.5", auto="true"):
    monkeypatch.setenv("GATEWAY_AUTO_CORRECT", auto)
    monkeypatch.setenv("GATEWAY_HEALTH_FAILURE_THRESHOLD", threshold)
    monkeypatch.setenv("GATEWAY_HEALTH_COOLDOWN", cooldown)
    monkeypatch.setenv("GATEWAY_HEALTH_MAX_COOLDOWN", max_cooldown)
    with patch("gateway.proxyGateway.ProxyHandler"):
        return ProxyGateway(
            host="127.0.0.1",
            port=0,
            strategy="random",
            auth="",
            retry=2,
            connect_timeout=1,
            header_timeout=1,
            monitor=False,
        )


def test_two_failures_quarantine_and_selection_skips_proxy(monkeypatch):
    gateway = _make_gateway(monkeypatch, threshold="2", cooldown="30")
    first = Proxy("1.1.1.1:80")
    second = Proxy("2.2.2.2:80")
    gateway._markProxyFailure(first, "connect timeout")
    assert gateway._quarantinedAddresses() == set()
    assert gateway._health["1.1.1.1:80"]["failures"] == 1

    gateway._markProxyFailure(first, "connect timeout")
    assert gateway._quarantinedAddresses() == {"1.1.1.1:80"}
    handler = _FakeHandler([first, second])
    gateway.proxy_handler = handler
    # 即使坏代理排在前面，也会被熔断过滤掉，选到第二个
    assert gateway.selectProxy(False, "random", exclude=set()) is second
    assert handler.calls[-1]["exclude"] == {"1.1.1.1:80"}


def test_all_quarantined_allows_half_open_probe(monkeypatch):
    gateway = _make_gateway(monkeypatch, threshold="1", cooldown="30")
    first = Proxy("1.1.1.1:80")
    second = Proxy("2.2.2.2:80")
    gateway._markProxyFailure(first, "error")
    gateway._markProxyFailure(second, "error")
    assert gateway._quarantinedAddresses() == {"1.1.1.1:80", "2.2.2.2:80"}
    handler = _FakeHandler([first, second])
    gateway.proxy_handler = handler
    # 全部熔断时不能直接返回无可用代理，忽略健康过滤做半开探测
    assert gateway.selectProxy(False, "random", exclude=set()) is first
    assert len(handler.calls) == 2
    assert handler.calls[0]["exclude"] == {"1.1.1.1:80", "2.2.2.2:80"}
    assert handler.calls[1]["exclude"] == set()


def test_cooldown_expiry_returns_proxy_to_selection(monkeypatch):
    gateway = _make_gateway(monkeypatch, threshold="1", cooldown="0.12")
    first = Proxy("1.1.1.1:80")
    second = Proxy("2.2.2.2:80")
    gateway._markProxyFailure(first, "error")
    assert gateway._quarantinedAddresses() == {"1.1.1.1:80"}
    gateway._health["1.1.1.1:80"]["cooldown_until"] = time.monotonic() - 0.001
    assert gateway._quarantinedAddresses() == set()
    handler = _FakeHandler([first, second])
    gateway.proxy_handler = handler
    assert gateway.selectProxy(False, "random", exclude=set()) is first
    assert handler.calls[-1]["exclude"] == set()


def test_success_resets_failures_and_backoff(monkeypatch):
    gateway = _make_gateway(monkeypatch, threshold="1", cooldown="30", max_cooldown="100")
    proxy = Proxy("1.1.1.1:80")
    gateway._markProxyFailure(proxy, "error")
    state = gateway._health["1.1.1.1:80"]
    assert state["failures"] == 1
    assert state["cooldown"] == 30.0
    assert state["cooldown_until"] > time.monotonic()

    gateway._markProxySuccess(proxy)
    assert state["failures"] == 0
    assert state["cooldown"] == 0.0
    assert state["cooldown_until"] == 0.0
    assert state["last_error"] == ""
    assert gateway._quarantinedAddresses() == set()

    # 恢复后再次失败：从头开始使用初始冷却，而不是继续翻倍
    gateway._markProxyFailure(proxy, "again")
    assert state["cooldown"] == 30.0
    assert state["failures"] == 1


def test_repeat_failure_after_cooldown_doubles_and_caps(monkeypatch):
    gateway = _make_gateway(monkeypatch, threshold="1", cooldown="10", max_cooldown="25")
    proxy = Proxy("1.1.1.1:80")
    gateway._markProxyFailure(proxy, "error")
    state = gateway._health["1.1.1.1:80"]
    assert state["cooldown"] == 10.0

    # 模拟冷却到期后仍失败：10 → 20
    state["cooldown_until"] = time.monotonic() - 0.001
    gateway._markProxyFailure(proxy, "still bad")
    assert state["failures"] == 2
    assert state["cooldown"] == 20.0
    assert state["cooldown_until"] > time.monotonic()

    # 再次到期仍失败：20 → min(40, 25) = 25
    state["cooldown_until"] = time.monotonic() - 0.001
    gateway._markProxyFailure(proxy, "still bad")
    assert state["failures"] == 3
    assert state["cooldown"] == 25.0


def test_auto_correct_disabled_preserves_old_behavior(monkeypatch):
    gateway = _make_gateway(monkeypatch, auto="false", threshold="1", cooldown="30")
    assert gateway.auto_correct_enabled is False
    first = Proxy("1.1.1.1:80")
    second = Proxy("2.2.2.2:80")
    gateway._markProxyFailure(first, "error")
    gateway._markProxyFailure(first, "error")
    assert gateway._health == {}
    assert gateway._quarantinedAddresses() == set()
    handler = _FakeHandler([first, second])
    gateway.proxy_handler = handler
    assert gateway.selectProxy(False, "random", exclude=set()) is first
    assert handler.calls[-1]["exclude"] == set()


def test_fallback_single_prefers_airport_and_respects_quarantine(monkeypatch):
    gateway = _make_gateway(monkeypatch, threshold="1", cooldown="30")
    bad_free = Proxy("3.3.3.3:80")
    airport = Proxy("1.1.1.1:80", source="airport/节点A")
    gateway._markProxyFailure(bad_free, "error")
    handler = _FakeHandler([bad_free, airport])
    gateway.proxy_handler = handler
    gateway.chain_prefer_airport = True
    chain = gateway._fallbackSingleChain(False, "random", exclude=set())
    assert chain == [airport]
    assert handler.calls[-1]["source"] == "airport"
