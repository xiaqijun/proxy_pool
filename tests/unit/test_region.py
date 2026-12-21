# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_region.py
   Description :   IP 地区解析器测试（缓存 / 熔断 / 私有地址跳过）
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增地区解析器测试
-------------------------------------------------
"""
__author__ = 'JHao'

import time
from unittest.mock import MagicMock, patch

import requests

from helper.region import RegionResolver


def _response(payload, status_code=200):
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload
    return response


def _make_resolver(monkeypatch, cooldown="0.15"):
    monkeypatch.setenv("REGION_API_URL", "https://region.test/{ip}")
    monkeypatch.setenv("REGION_LOOKUP_TIMEOUT", "0.3")
    monkeypatch.setenv("REGION_LOOKUP_COOLDOWN", cooldown)
    return RegionResolver()


class TestRegionResolver:

    def test_success_cache_and_formats(self, monkeypatch):
        resolver = _make_resolver(monkeypatch)
        ok = _response({"success": True, "countryCode": "US"})
        with patch("helper.region.requests.get", return_value=ok) as get:
            assert resolver.resolve("8.8.8.8") == "US"
            # 命中缓存，不再请求
            assert resolver.resolve("8.8.8.8") == "US"
            assert get.call_count == 1
            args = get.call_args
            assert args.args[0] == "https://region.test/8.8.8.8"
            assert args.kwargs["timeout"] == 0.3
            headers = args.kwargs["headers"]
            assert headers["Accept"] == "application/json"

        # 兼容 country_code 字段并统一大写
        ok2 = _response({"country_code": "jp"})
        with patch("helper.region.requests.get", return_value=ok2) as get:
            assert resolver.resolve("1.1.1.1") == "JP"
            assert get.call_count == 1

    def test_private_and_invalid_ips_skip_network(self, monkeypatch):
        resolver = _make_resolver(monkeypatch)
        with patch("helper.region.requests.get") as get:
            for ip in ("127.0.0.1", "10.0.0.1", "192.168.1.5", "172.16.0.1",
                       "169.254.1.1", "::1", "not-an-ip", ""):
                assert resolver.resolve(ip) == ""
            assert get.call_count == 0

    def test_circuit_breaker_after_consecutive_failures(self, monkeypatch):
        resolver = _make_resolver(monkeypatch, cooldown="0.2")
        with patch("helper.region.requests.get",
                   side_effect=requests.exceptions.ReadTimeout("read timed out")) as get:
            # 连续 3 次失败：每次都真实请求，然后熔断打开
            assert resolver.resolve("8.8.8.8") == ""
            assert resolver.resolve("1.1.1.1") == ""
            assert resolver.resolve("9.9.9.9") == ""
            assert get.call_count == 3
            assert "ReadTimeout" in resolver.last_error

            # 冷却期内直接跳过，不发请求、不刷超时日志
            assert resolver.resolve("4.2.2.2") == ""
            assert resolver.resolve("8.8.8.8") == ""
            assert get.call_count == 3

            # 冷却结束后恢复
            time.sleep(0.25)
            get.side_effect = None
            get.return_value = _response({"countryCode": "DE"})
            assert resolver.resolve("4.2.2.2") == "DE"
            assert get.call_count == 4

    def test_http_error_and_api_failure_count_toward_circuit(self, monkeypatch):
        resolver = _make_resolver(monkeypatch, cooldown="30")
        with patch("helper.region.requests.get", return_value=_response({}, 429)):
            assert resolver.resolve("8.8.8.8") == ""
            assert "HTTP 429" in resolver.last_error
            assert resolver.resolve("1.1.1.1") == ""
        with patch("helper.region.requests.get",
                   return_value=_response({"status": "fail", "message": "quota"})):
            assert resolver.resolve("9.9.9.9") == ""
            assert "reported failure" in resolver.last_error
        # 已连续 3 次失败 → 熔断
        with patch("helper.region.requests.get") as get:
            assert resolver.resolve("4.2.2.2") == ""
            assert get.call_count == 0

    def test_missing_or_invalid_country_code_is_failure(self, monkeypatch):
        resolver = _make_resolver(monkeypatch, cooldown="30")
        with patch("helper.region.requests.get",
                   return_value=_response({"countryCode": "invalid code!"})):
            assert resolver.resolve("8.8.8.8") == ""
            assert "missing country code" in resolver.last_error
        with patch("helper.region.requests.get", return_value=_response(["not", "object"])):
            assert resolver.resolve("1.1.1.1") == ""
        # 非法响应不会进入缓存
        with patch("helper.region.requests.get") as get:
            assert resolver.resolve("8.8.8.8") == ""
            assert get.call_count == 1

    def test_success_resets_failure_counter(self, monkeypatch):
        resolver = _make_resolver(monkeypatch, cooldown="30")
        with patch("helper.region.requests.get",
                   side_effect=requests.exceptions.ReadTimeout("timeout")):
            assert resolver.resolve("8.8.8.8") == ""
            assert resolver.resolve("1.1.1.1") == ""
        with patch("helper.region.requests.get", return_value=_response({"countryCode": "SG"})):
            assert resolver.resolve("4.2.2.2") == "SG"
        # 成功后计数清零：再失败两次不会触发熔断
        with patch("helper.region.requests.get",
                   side_effect=requests.exceptions.ReadTimeout("timeout")) as get:
            assert resolver.resolve("5.5.5.5") == ""
            assert resolver.resolve("6.6.6.6") == ""
            assert get.call_count == 2
            # 仍可继续尝试（尚未熔断）
            get.side_effect = None
            get.return_value = _response({"countryCode": "FR"})
            assert resolver.resolve("7.7.7.7") == "FR"
            assert get.call_count == 3
