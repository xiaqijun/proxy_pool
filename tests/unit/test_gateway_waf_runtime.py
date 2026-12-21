# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_gateway_waf_runtime.py
   Description :   网关 WAF 运行时指纹覆盖热加载测试
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增 WAF 规则热更新测试
-------------------------------------------------
"""
__author__ = 'JHao'

from unittest.mock import patch

from gateway.proxyGateway import ProxyGateway
from monitor.monitorStore import MonitorStore


def _make_gateway(store):
    with patch("gateway.proxyGateway.ProxyHandler"):
        gateway = ProxyGateway(
            host="127.0.0.1",
            port=0,
            strategy="random",
            auth="",
            retry=1,
            connect_timeout=2,
            header_timeout=2,
            monitor=store,
        )
    return gateway


class TestGatewayWafRuntimeRules:

    def test_custom_rule_reloads_and_disable_builtin(self):
        store = MonitorStore()
        gateway = _make_gateway(store)
        assert gateway.waf_detector is not None

        # 默认检测器不认识自定义指纹
        result = gateway.waf_detector.detect(200, [("X-Acme-WAF", "blocked")], b"")
        assert result.matched is False

        # 保存自定义规则后，调用热加载方法重建检测器
        store.setWafRulesOverride({"custom": [{
            "name": "acme_waf",
            "title": "Acme WAF",
            "headers": [{"name": "x-acme-waf", "value": "blocked", "score": 2}],
            "threshold": 2,
        }]})
        gateway._applyRuntimeWafConfig()
        result = gateway.waf_detector.detect(200, [("X-Acme-WAF", "blocked")], b"")
        assert result.matched is True
        assert result.rule == "acme_waf"
        assert result.score == 2

        # 修改内置规则：停用 Cloudflare
        override = store.getWafRulesOverride()
        override["builtin"] = {"cloudflare": {"name": "cloudflare", "enabled": False}}
        store.setWafRulesOverride(override)
        gateway._applyRuntimeWafConfig()
        result = gateway.waf_detector.detect(403, [("Server", "cloudflare")], b"just a moment")
        assert result.matched is False

        # 恢复自定义规则，确认 Cloudflare 与自定义规则按覆盖生效
        override = store.getWafRulesOverride()
        override["builtin"]["cloudflare"]["enabled"] = True
        store.setWafRulesOverride(override)
        gateway._applyRuntimeWafConfig()
        result = gateway.waf_detector.detect(403, [("Server", "cloudflare")], b"just a moment")
        assert result.rule == "cloudflare"

        # 清除全部覆盖：自定义规则消失，恢复内置默认
        store.clearWafRulesOverride()
        gateway._applyRuntimeWafConfig()
        assert gateway.waf_detector.detect(200, [("X-Acme-WAF", "blocked")], b"").matched is False
        result = gateway.waf_detector.detect(403, [("Server", "cloudflare")], b"just a moment")
        assert result.rule == "cloudflare"

    def test_no_rebuild_when_override_unchanged(self):
        store = MonitorStore()
        gateway = _make_gateway(store)
        original = gateway.waf_detector
        gateway._applyRuntimeWafConfig()
        assert gateway.waf_detector is original

        store.setWafRulesOverride({"custom": [{
            "name": "acme_waf", "keywords": [{"value": "blocked page", "score": 2}],
        }]})
        gateway._applyRuntimeWafConfig()
        rebuilt = gateway.waf_detector
        assert rebuilt is not original
        gateway._applyRuntimeWafConfig()
        assert gateway.waf_detector is rebuilt

    def test_rule_threshold_override_hot_applied(self):
        store = MonitorStore()
        gateway = _make_gateway(store)
        store.setWafRulesOverride({"custom": [{
            "name": "acme_waf",
            "keywords": [{"value": "blocked page", "score": 2}],
            "status_codes": [403],
            "threshold": 3,
        }]})
        gateway._applyRuntimeWafConfig()
        # 单信号 score=2，规则阈值 3 → 不命中
        assert gateway.waf_detector.detect(200, [], b"blocked page").matched is False
        # 有状态码 403 额外 +1 → 3 命中
        result = gateway.waf_detector.detect(403, [], b"blocked page")
        assert result.matched is True
        assert result.rule == "acme_waf"
        assert result.score == 3
