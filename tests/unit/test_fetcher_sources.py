# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_fetcher_sources.py
   Description :   各代理源 fetcher 测试（HTTPS / SOCKS5）
   Author :        JHao
   date：          2026/5/31
-------------------------------------------------
   Change Activity:
                   2026/05/31:
                   2026/12/11: 仅保留 HTTPS/SOCKS5 代理源
-------------------------------------------------
"""
__author__ = 'JHao'

import re
from unittest.mock import patch, MagicMock

from lxml import etree

from fetcher.baseFetcher import BaseFetcher


# --------------- 辅助工具 ---------------

def _make_response(text="", tree=None, json_data=None):
    """构造 mock 的 WebRequest 返回对象"""
    resp = MagicMock()
    resp.text = text
    resp.tree = tree
    resp.json = json_data if json_data is not None else {}
    return resp


def _assert_valid_proxies(proxies):
    """验证所有 proxy 符合 ip:port 格式"""
    pattern = re.compile(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:\d{2,5}$')
    for p in proxies:
        assert pattern.match(p), "Invalid proxy format: %s" % p


# --------------- 接口约定测试 ---------------

class TestFetcherInterface(object):
    """所有 fetcher 的接口约定"""

    FETCHER_CLASSES = [
        ("fetcher.sources.proxifly", "ProxiFlyFetcher", "socks5"),
        ("fetcher.sources.proxiflyhttps", "ProxiFlyHttpsFetcher", "https"),
        ("fetcher.sources.proxyspace", "ProxyspaceFetcher", "http"),
        ("fetcher.sources.geonode", "GeonodeFetcher", "socks5"),
        ("fetcher.sources.freeproxyworld", "FreeProxyWorldFetcher", "http"),
        ("fetcher.sources.proxydb", "ProxydbFetcher", "http"),
        ("fetcher.sources.spys", "SpysFetcher", "http"),
        ("fetcher.sources.zloi", "ZloiFetcher", "socks5"),
    ]

    def _load(self):
        import importlib
        result = []
        for module_name, class_name, protocol in self.FETCHER_CLASSES:
            module = importlib.import_module(module_name)
            result.append((getattr(module, class_name), protocol))
        return result

    def test_all_fetchers_have_name_url_enabled(self):
        for cls, _ in self._load():
            assert cls.name
            assert cls.url
            assert hasattr(cls, "enabled")

    def test_all_fetchers_subclass_base(self):
        for cls, _ in self._load():
            assert issubclass(cls, BaseFetcher)
            assert cls is not BaseFetcher

    def test_protocol_declared(self):
        for cls, protocol in self._load():
            assert cls.protocol == protocol

    def test_fetch_is_generator_or_iterable(self):
        for cls, _ in self._load():
            assert callable(cls.fetch)


# --------------- 各代理源测试 ---------------

class TestProxiFlyFetcher(object):

    @patch("fetcher.sources.proxifly.WebRequest")
    def test_fetch_socks5(self, mock_wr):
        text = "\n".join([
            "socks5://1.2.3.4:1080",
            "socks5://5.6.7.8:4145",
            "http://9.9.9.9:8080",   # 非 socks5 行应被忽略
        ])
        mock_wr.return_value.get.return_value = _make_response(text=text)
        from fetcher.sources.proxifly import ProxiFlyFetcher
        proxies = list(ProxiFlyFetcher().fetch())
        assert proxies == ["1.2.3.4:1080", "5.6.7.8:4145"]
        _assert_valid_proxies(proxies)

    @patch("fetcher.sources.proxifly.WebRequest")
    def test_fetch_exception_returns_empty(self, mock_wr):
        mock_wr.return_value.get.side_effect = RuntimeError("network down")
        from fetcher.sources.proxifly import ProxiFlyFetcher
        assert list(ProxiFlyFetcher().fetch()) == []


class TestProxiFlyHttpsFetcher(object):

    @patch("fetcher.sources.proxiflyhttps.WebRequest")
    def test_fetch_https(self, mock_wr):
        text = "\n".join([
            "https://1.2.3.4:9002",
            "https://5.6.7.8:443",
            "socks5://9.9.9.9:1080",  # 忽略
        ])
        mock_wr.return_value.get.return_value = _make_response(text=text)
        from fetcher.sources.proxiflyhttps import ProxiFlyHttpsFetcher
        proxies = list(ProxiFlyHttpsFetcher().fetch())
        assert proxies == ["1.2.3.4:9002", "5.6.7.8:443"]
        _assert_valid_proxies(proxies)


class TestProxyspaceFetcher(object):

    @patch("fetcher.sources.proxyspace.WebRequest")
    def test_fetch_https_and_socks5(self, mock_wr):
        responses = [
            _make_response(text="1.1.1.1:8080\n2.2.2.2:3128"),
            _make_response(text="3.3.3.3:1080\n4.4.4.4:1080"),
        ]
        mock_wr.return_value.get.side_effect = responses
        from fetcher.sources.proxyspace import ProxyspaceFetcher
        result = list(ProxyspaceFetcher().fetch())
        assert result == [
            ("1.1.1.1:8080", "http"),
            ("2.2.2.2:3128", "http"),
            ("3.3.3.3:1080", "socks5"),
            ("4.4.4.4:1080", "socks5"),
        ]

    @patch("fetcher.sources.proxyspace.WebRequest")
    def test_one_list_failed_still_yields_other(self, mock_wr):
        def side_effect(url, **kwargs):
            if url.endswith("https.txt"):
                raise RuntimeError("boom")
            return _make_response(text="3.3.3.3:1080")

        mock_wr.return_value.get.side_effect = side_effect
        from fetcher.sources.proxyspace import ProxyspaceFetcher
        result = list(ProxyspaceFetcher().fetch())
        assert result == [("3.3.3.3:1080", "socks5")]


class TestGeonodeFetcher(object):

    @patch("fetcher.sources.geonode.WebRequest")
    def test_fetch_json(self, mock_wr):
        mock_wr.return_value.get.return_value = _make_response(
            json_data={"data": [
                {"ip": "1.2.3.4", "port": "1080"},
                {"ip": "5.6.7.8", "port": "1081"},
            ]})
        from fetcher.sources.geonode import GeonodeFetcher
        proxies = list(GeonodeFetcher().fetch())
        assert proxies == ["1.2.3.4:1080", "5.6.7.8:1081"]

    @patch("fetcher.sources.geonode.WebRequest")
    def test_fetch_text_fallback(self, mock_wr):
        mock_wr.return_value.get.return_value = _make_response(
            text="1.2.3.4:1080 5.6.7.8:1081")
        from fetcher.sources.geonode import GeonodeFetcher
        proxies = list(GeonodeFetcher().fetch())
        assert proxies == ["1.2.3.4:1080", "5.6.7.8:1081"]


class TestFreeProxyWorldFetcher(object):

    @staticmethod
    def _html(rows):
        html = "<table>"
        for ip, port in rows:
            html += "<tr><td>%s</td><td><a>%s</a></td></tr>" % (ip, port)
        html += "</table>"
        return etree.HTML(html)

    @patch("fetcher.sources.freeproxyworld.WebRequest")
    def test_fetch_https(self, mock_wr):
        rows = [("64.62.219.84", "16826"), ("206.188.207.91", "8443")]
        mock_wr.return_value.get.return_value = _make_response(
            text="ignored", tree=self._html(rows))
        from fetcher.sources.freeproxyworld import FreeProxyWorldFetcher
        proxies = list(FreeProxyWorldFetcher().fetch())
        assert proxies[0] == "64.62.219.84:16826"
        assert proxies[1] == "206.188.207.91:8443"
        _assert_valid_proxies(proxies)


class TestProxydbFetcher(object):

    @patch("fetcher.sources.proxydb.WebRequest")
    def test_fetch_table(self, mock_wr):
        html = etree.HTML(
            "<table><tbody>"
            "<tr><td><a href='/1.2.3.4/8080#https'>1.2.3.4</a></td>"
            "<td><div style='display:none'>12</div><a>8080</a></td><td>HTTPS</td></tr>"
            "<tr><td><a href='/5.6.7.8/999#https'>5.6.7.8</a></td>"
            "<td><div style='display:none'>12</div><a>999</a></td><td>HTTPS</td></tr>"
            "</tbody></table>")
        mock_wr.return_value.get.return_value = _make_response(text="", tree=html)
        from fetcher.sources.proxydb import ProxydbFetcher
        proxies = list(ProxydbFetcher().fetch())
        assert proxies == ["1.2.3.4:8080", "5.6.7.8:999"]

    @patch("fetcher.sources.proxydb.WebRequest")
    def test_fetch_text_fallback(self, mock_wr):
        mock_wr.return_value.get.return_value = _make_response(
            text="1.2.3.4:8080")
        from fetcher.sources.proxydb import ProxydbFetcher
        assert list(ProxydbFetcher().fetch()) == ["1.2.3.4:8080"]


class TestSpysFetcher(object):

    @patch("fetcher.sources.spys.WebRequest")
    def test_fetch_ssl_only(self, mock_wr):
        text = "\n".join([
            "Proxy list (#400) updated",
            "IP address:Port CountryCode-Anonymity(Noa/Anm/Hia)-SSL_support(S)-Google_passed(+)",
            "177.53.153.168:999 PE-N! - ",        # 无 SSL
            "45.175.237.141:999 MX-N-S! - ",      # 支持 SSL(HTTPS)
            "43.167.221.153:8080 JP-H-S + ",      # 支持 SSL(HTTPS)
            "1.1.1.1:8080 US-N! - ",              # 国家 US 里的 S 不算 SSL
        ])
        mock_wr.return_value.get.return_value = _make_response(text=text)
        from fetcher.sources.spys import SpysFetcher
        proxies = list(SpysFetcher().fetch())
        assert proxies == ["45.175.237.141:999", "43.167.221.153:8080"]


class TestZloiFetcher(object):

    @patch("fetcher.sources.zloi.WebRequest")
    def test_fetch(self, mock_wr):
        text = "1.2.3.4:1080:United States\n5.6.7.8:4145:Ukraine"
        mock_wr.return_value.get.return_value = _make_response(text=text)
        from fetcher.sources.zloi import ZloiFetcher
        proxies = list(ZloiFetcher().fetch())
        assert proxies == ["1.2.3.4:1080", "5.6.7.8:4145"]
        _assert_valid_proxies(proxies)
