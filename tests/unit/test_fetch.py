# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_fetch.py
   Description :   helper/fetch.py 单元测试（机场节点 + 插件代理源）
   Author :        JHao
   date：          2026/6/15
-------------------------------------------------
     Change Activity:
                     2026/06/15:
                     2026/12/11: 新增机场节点同步测试
-------------------------------------------------
"""
__author__ = 'JHao'

from unittest.mock import patch, MagicMock

import pytest

import helper.fetch as fetch_mod
from helper.fetch import Fetcher, _ThreadFetcher, _discover_fetchers, _normalizeYield
from helper.proxy import Proxy
from fetcher.baseFetcher import BaseFetcher


# --------------- 机场节点 ---------------

class TestFetcherAirport:
    """机场节点接入 Fetcher 测试（mock 掉 AirportManager）"""

    @staticmethod
    def _make_fetcher():
        return Fetcher()

    def test_airport_disabled_returns_empty(self):
        fetcher = self._make_fetcher()
        with patch.object(fetcher.conf, "airportEnabled", False):
            assert fetcher._airportProxies() == []

    @patch("airport.manager.getManager")
    def test_airport_sync_failure_returns_empty(self, mock_get_manager):
        fetcher = self._make_fetcher()
        mock_get_manager.return_value.sync.return_value = False
        with patch.object(fetcher.conf, "airportEnabled", True):
            assert fetcher._airportProxies() == []

    @patch("airport.manager.getManager")
    def test_airport_nodes_returned(self, mock_get_manager):
        fetcher = self._make_fetcher()
        manager = mock_get_manager.return_value
        manager.sync.return_value = True
        manager.getLocalProxies.return_value = [
            {"name": "hk-01", "proxy": "127.0.0.1:21001"},
            {"name": "us-02", "proxy": "127.0.0.1:21002"},
        ]
        with patch.object(fetcher.conf, "airportEnabled", True):
            result = fetcher._airportProxies()
        assert result == [("127.0.0.1:21001", "hk-01"), ("127.0.0.1:21002", "us-02")]

    @patch("airport.manager.getManager")
    def test_airport_manager_exception_returns_empty(self, mock_get_manager):
        fetcher = self._make_fetcher()
        mock_get_manager.side_effect = RuntimeError("boom")
        with patch.object(fetcher.conf, "airportEnabled", True):
            assert fetcher._airportProxies() == []

    @patch("helper.fetch._discover_fetchers", return_value=[])
    @patch("airport.manager.getManager")
    def test_run_includes_airport_nodes(self, mock_get_manager, mock_discover):
        fetcher = Fetcher()
        manager = mock_get_manager.return_value
        manager.sync.return_value = True
        manager.getLocalProxies.return_value = [{"name": "hk-01", "proxy": "127.0.0.1:21001"}]
        with patch.object(fetcher.conf, "airportEnabled", True):
            proxies = list(fetcher.run())
        assert len(proxies) == 1
        assert proxies[0].proxy == "127.0.0.1:21001"
        assert proxies[0].protocol == "socks5"
        assert proxies[0].source == "airport/hk-01"


# --------------- 采集结果归一化 ---------------

class TestNormalizeYield:

    def test_string_uses_class_protocol(self):
        class SocksFetcher(BaseFetcher):
            protocol = "socks5"

        assert _normalizeYield(SocksFetcher, "1.2.3.4:1080") == ("1.2.3.4:1080", "socks5")

    def test_string_defaults_http(self):
        assert _normalizeYield(BaseFetcher, "1.2.3.4:8080") == ("1.2.3.4:8080", "http")

    def test_tuple_protocol_override(self):
        assert _normalizeYield(BaseFetcher, ("1.2.3.4:1080", "socks5")) == (
            "1.2.3.4:1080", "socks5")

    def test_invalid_items(self):
        assert _normalizeYield(BaseFetcher, None) is None
        assert _normalizeYield(BaseFetcher, ()) is None
        assert _normalizeYield(BaseFetcher, ("", "socks5")) is None


# --------------- 插件源采集 ---------------

class TestThreadFetcher:

    @staticmethod
    def _fetcher_class(name, protocol, items):
        cls = MagicMock()
        cls.name = name
        cls.protocol = protocol
        cls.return_value.fetch.return_value = items
        return cls

    def test_collects_proxies(self):
        cls = self._fetcher_class("test_fetcher", "http", ["1.2.3.4:8080", "5.6.7.8:443"])
        proxy_dict = {}
        _ThreadFetcher(cls, proxy_dict).run()
        assert "1.2.3.4:8080" in proxy_dict
        assert isinstance(proxy_dict["1.2.3.4:8080"], Proxy)

    def test_collects_mixed_protocol_tuples(self):
        cls = self._fetcher_class("test_fetcher", "http", [
            "1.2.3.4:8080", ("5.6.7.8:1080", "socks5"), ("9.9.9.9:1080", "socks4"),
        ])
        proxy_dict = {}
        _ThreadFetcher(cls, proxy_dict).run()
        assert proxy_dict["1.2.3.4:8080"].protocol == "http"
        assert proxy_dict["5.6.7.8:1080"].protocol == "socks5"
        assert proxy_dict["9.9.9.9:1080"].protocol == "socks4"

    def test_uses_class_protocol_default(self):
        cls = self._fetcher_class("socks_fetcher", "socks5", ["1.2.3.4:1080"])
        proxy_dict = {}
        _ThreadFetcher(cls, proxy_dict).run()
        assert proxy_dict["1.2.3.4:1080"].protocol == "socks5"

    def test_merges_duplicate_sources(self):
        cls = self._fetcher_class("test_fetcher", "http", ["1.2.3.4:8080", "1.2.3.4:8080"])
        proxy_dict = {}
        _ThreadFetcher(cls, proxy_dict).run()
        assert proxy_dict["1.2.3.4:8080"].source == "test_fetcher"


class TestDiscoverFetchers:

    def test_returns_enabled_fetchers(self):
        """真实 sources 目录：返回 HTTPS/SOCKS5 源"""
        classes = _discover_fetchers([])
        names = [cls.name for cls in classes]
        assert "proxiflyhttps" in names
        assert "zloi" in names
        assert "proxifly" in names
        # 纯 HTTP 源已删除
        assert "kuaidaili" not in names
        assert "ip89" not in names

    def test_exclude_list(self):
        classes = _discover_fetchers(["ZloiFetcher"])
        names = [cls.name for cls in classes]
        assert "zloi" not in names

    def test_run_with_plugin_sources(self):
        """插件源 yield 的代理进入 run() 结果并带上协议"""
        class FakeFetcher(BaseFetcher):
            name = "fake_https"
            protocol = "https"
            enabled = True

            def fetch(self):
                yield "5.6.7.8:8443"

        fetcher = Fetcher()
        with patch.object(fetcher.conf, "airportEnabled", False), \
                patch("helper.fetch._discover_fetchers", return_value=[FakeFetcher]):
            proxies = list(fetcher.run())
        assert len(proxies) == 1
        assert proxies[0].proxy == "5.6.7.8:8443"
        assert proxies[0].protocol == "https"
        assert proxies[0].source == "fake_https"

    def test_module_cache_cleanup(self):
        fetch_mod._module_cache["fetcher.sources.deleted_module"] = (0, MagicMock())
        _discover_fetchers([])
        assert "fetcher.sources.deleted_module" not in fetch_mod._module_cache
