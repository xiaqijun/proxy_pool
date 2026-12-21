# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_waf_rules.py
   Description :   WAF 指纹规则模型、校验与运行时覆盖测试
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增 WAF 指纹添加/修改测试
-------------------------------------------------
"""
__author__ = 'JHao'

import pytest

from helper.waf import (
    BUILTIN_RULES,
    WafDetector,
    buildWafRules,
    effectiveWafRuleEntries,
    normalizeWafRule,
)


class TestNormalizeWafRule:

    def test_new_custom_rule_defaults(self):
        rule = normalizeWafRule({"name": "my_waf", "keywords": ["拦截页面"]})
        assert rule["name"] == "my_waf"
        assert rule["title"] == "my_waf"
        assert rule["enabled"] is True
        assert rule["headers"] == []
        assert rule["keywords"] == [{"value": "拦截页面", "score": 2}]
        assert rule["status_codes"] == []
        assert rule["threshold"] is None

    def test_full_rule_normalized(self):
        payload = {
            "name": "acme_waf",
            "title": "Acme WAF",
            "enabled": False,
            "headers": [
                {"name": "X-Acme-WAF", "value": "blocked", "score": 3},
                {"name": "x-acme-*", "value": None, "score": 1},
            ],
            "keywords": [{"value": "Access Denied", "score": 2}],
            "status_codes": [403, "429", 403],
            "threshold": 2,
        }
        rule = normalizeWafRule(payload)
        assert rule["title"] == "Acme WAF"
        assert rule["enabled"] is False
        assert rule["headers"] == [
            {"name": "x-acme-waf", "value": "blocked", "score": 3},
            {"name": "x-acme-*", "value": None, "score": 1},
        ]
        assert rule["keywords"] == [{"value": "Access Denied", "score": 2}]
        assert rule["status_codes"] == [403, 429]
        assert rule["threshold"] == 2

    def test_empty_values_and_defaults(self):
        rule = normalizeWafRule({
            "name": "empty_headers_ok",
            "headers": [{"name": "x-acme", "value": "", "score": None}],
            "status_codes": "403, 503",
            "threshold": "",
        })
        assert rule["headers"] == [{"name": "x-acme", "value": None, "score": 2}]
        assert rule["status_codes"] == [403, 503]
        assert rule["threshold"] is None

    def test_partial_update_uses_base(self):
        base = normalizeWafRule({
            "name": "acme",
            "headers": [{"name": "x-acme", "value": "blocked", "score": 3}],
            "keywords": ["blocked page"],
            "status_codes": [403],
            "threshold": 2,
        })
        updated = normalizeWafRule({"name": "acme", "enabled": False}, base=base)
        assert updated["enabled"] is False
        assert updated["headers"] == base["headers"]
        assert updated["keywords"] == base["keywords"]
        assert updated["status_codes"] == [403]
        assert updated["threshold"] == 2

        updated = normalizeWafRule({"name": "acme", "keywords": []}, base=updated)
        assert updated["keywords"] == []
        assert updated["enabled"] is False
        assert updated["headers"] == base["headers"]

    @pytest.mark.parametrize("payload, message", [
        ({"name": "", "keywords": ["x"]}, "规则名称必填"),
        ({"name": "bad name", "keywords": ["x"]}, "规则名称"),
        ({"name": "custom", "keywords": ["x"]}, "保留名称"),
        ({"name": "ok", "keywords": []}, "至少需要"),
        ({"name": "ok", "headers": [{"name": "", "score": 2}]}, "缺少 name"),
        ({"name": "ok", "headers": [{"name": "x-a", "score": 0}]}, "1~20"),
        ({"name": "ok", "headers": [{"name": "x-a", "score": 21}]}, "1~20"),
        ({"name": "ok", "headers": "not-a-list"}, "必须是数组"),
        ({"name": "ok", "keywords": [{"value": "", "score": 2}]}, "缺少 value"),
        ({"name": "ok", "keywords": [{"value": "x", "score": True}]}, "整数"),
        ({"name": "ok", "keywords": ["x"], "status_codes": [99]}, "100~599"),
        ({"name": "ok", "keywords": ["x"], "status_codes": [600]}, "100~599"),
        ({"name": "ok", "keywords": ["x"], "status_codes": ["abc"]}, "100~599"),
        ({"name": "ok", "keywords": ["x"], "threshold": 0}, "1~20"),
        ({"name": "ok", "keywords": ["x"], "threshold": 21}, "1~20"),
        ({"name": "ok", "keywords": ["x"], "threshold": "abc"}, "1~20"),
        ({"name": "ok", "keywords": ["x"], "enabled": "yes"}, "布尔值"),
    ])
    def test_invalid_values_raise(self, payload, message):
        with pytest.raises(ValueError) as error:
            normalizeWafRule(payload)
        assert message in str(error.value)

    def test_rename_existing_rejected(self):
        base = normalizeWafRule({"name": "acme", "keywords": ["x"]})
        with pytest.raises(ValueError) as error:
            normalizeWafRule({"name": "other", "keywords": ["x"]}, base=base)
        assert "不能修改已有规则的名称" in str(error.value)

    def test_limits(self):
        with pytest.raises(ValueError) as error:
            normalizeWafRule({"name": "many", "headers": [
                {"name": "x-%d" % i, "score": 1} for i in range(51)
            ]})
        assert "最多 50" in str(error.value)
        with pytest.raises(ValueError) as error:
            normalizeWafRule({"name": "many", "keywords": ["k%d" % i for i in range(101)]})
        assert "最多 100" in str(error.value)
        with pytest.raises(ValueError) as error:
            normalizeWafRule({"name": "many", "keywords": ["x"],
                              "status_codes": list(range(100, 131))})
        assert "最多 30" in str(error.value)


class TestEffectiveWafRules:

    def test_defaults_include_builtin_titles(self):
        entries = effectiveWafRuleEntries({})
        assert len(entries) == len(BUILTIN_RULES)
        assert all(item["builtin"] and not item["overridden"] for item in entries)
        assert all(item["source"] == "builtin" and item["enabled"] for item in entries)
        cloudflare = next(item for item in entries if item["name"] == "cloudflare")
        assert cloudflare["title"] == "Cloudflare"
        assert any(header["name"] == "cf-mitigated" for header in cloudflare["headers"])

    def test_builtin_override_and_custom_rule(self):
        override = {
            "builtin": {
                "cloudflare": {
                    "name": "cloudflare", "enabled": False, "threshold": 3,
                    "keywords": [{"value": "my challenge", "score": 2}],
                },
            },
            "custom": [{
                "name": "my_waf", "title": "我的 WAF",
                "headers": [{"name": "x-my-waf", "value": "blocked", "score": 2}],
                "keywords": [{"value": "我的拦截页", "score": 2}],
                "status_codes": [403], "threshold": 2,
            }],
        }
        entries = effectiveWafRuleEntries(override)
        by_name = {item["name"]: item for item in entries}

        cloudflare = by_name["cloudflare"]
        assert cloudflare["overridden"] is True
        assert cloudflare["source"] == "builtin_override"
        assert cloudflare["enabled"] is False
        assert cloudflare["threshold"] == 3
        # 未提交的 headers 由内置默认值补全；提交的 keywords 替换原定义
        assert any(header["name"] == "cf-mitigated" for header in cloudflare["headers"])
        assert cloudflare["keywords"] == [{"value": "my challenge", "score": 2}]

        my_waf = by_name["my_waf"]
        assert my_waf["builtin"] is False
        assert my_waf["overridden"] is False
        assert my_waf["source"] == "custom"
        assert my_waf["title"] == "我的 WAF"

    def test_invalid_stored_rules_ignored(self):
        override = {"custom": [
            {"name": "bad name", "keywords": ["x"]},
            {"name": "empty", "keywords": []},
            {"name": "custom", "keywords": ["x"]},
            {"name": "cloudflare", "keywords": ["x"]},
            "not-a-dict",
        ]}
        entries = effectiveWafRuleEntries(override)
        names = [item["name"] for item in entries]
        assert "bad name" not in names and "empty" not in names and "custom" not in names
        assert names.count("cloudflare") == 1
        assert len(entries) == len(BUILTIN_RULES)

    def test_build_waf_rules_with_custom_override(self):
        override = {"custom": [{
            "name": "my_waf",
            "keywords": [{"value": "我的拦截", "score": 2}],
            "threshold": 2,
        }]}
        rules = buildWafRules(override)
        detector = WafDetector(threshold=2, rules=rules)
        result = detector.detect(403, [], "我的拦截".encode("utf-8"))
        assert result.matched is True
        assert result.rule == "my_waf"
        assert result.score == 2

    def test_disabled_builtin_rule_is_skipped(self):
        override = {"builtin": {"cloudflare": {"name": "cloudflare", "enabled": False}}}
        detector = WafDetector(threshold=2, rules=buildWafRules(override))
        result = detector.detect(403, [("Server", "cloudflare")], b"just a moment")
        assert result.matched is False

    def test_override_changes_builtin_score_and_keywords(self):
        override = {"builtin": {"cloudflare": {
            "name": "cloudflare",
            "headers": [{"name": "x-custom-cf", "score": 3}],
            "keywords": [],
        }}}
        detector = WafDetector(threshold=2, rules=buildWafRules(override))
        assert detector.detect(200, [("X-Custom-CF", "1")], b"").rule == "cloudflare"
        # 默认的 Server: cloudflare + just a moment 指纹已被覆盖，不再命中
        assert detector.detect(403, [("Server", "cloudflare")], b"just a moment").matched is False

    def test_custom_single_signal_default_score_matches(self):
        rules = buildWafRules({"custom": [{"name": "acme", "headers": [{"name": "x-acme"}]}]})
        detector = WafDetector(threshold=2, rules=rules)
        result = detector.detect(200, [("X-Acme", "1")], b"")
        assert result.matched is True
        assert result.rule == "acme"
        assert result.score == 2

    def test_rule_threshold_and_additive_scores(self):
        override = {"custom": [{
            "name": "acme",
            "keywords": [{"value": "aaa", "score": 2}, {"value": "bbb", "score": 2}],
            "status_codes": [403],
            "threshold": 4,
        }]}
        detector = WafDetector(threshold=3, rules=buildWafRules(override))
        # 2 + 状态码 1 = 3，仍未达到规则阈值 4
        assert detector.detect(403, [], b"aaa").matched is False
        # 2 + 2 + 状态码 1 = 5 >= 4
        result = detector.detect(403, [], b"aaa bbb")
        assert result.matched is True
        assert result.score == 5

    def test_global_threshold_used_when_rule_threshold_empty(self):
        override = {"custom": [{
            "name": "acme",
            "keywords": [{"value": "aaa", "score": 2}],
            "status_codes": [403],
        }]}
        detector = WafDetector(threshold=3, rules=buildWafRules(override))
        assert detector.detect(200, [], b"aaa").matched is False
        assert detector.detect(403, [], b"aaa").matched is True
