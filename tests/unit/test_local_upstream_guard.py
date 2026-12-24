# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_local_upstream_guard.py
   Description :   禁止本机/回环地址作为上游代理的测试（地址识别、网关选路、池过滤）
   Author :        JHao
   date：          2026/12/24
-------------------------------------------------
   Change Activity:
                   2026/12/24: 新增本机地址过滤测试
-------------------------------------------------
"""
__author__ = 'JHao'

from unittest.mock import MagicMock, patch

import pytest

from gateway.proxyGateway import ProxyGateway
from handler.proxyHandler import ProxyHandler
from helper.address import extractProxyHost, isLocalProxyAddress
from helper.proxy import Proxy


@pytest.mark.parametrize("address", [
    "127.0.0.1:21009",
    "127.0.0.2:8080",
    "127.255.255.254:80",
    "localhost:8080",
    "LOCALHOST:3128",
    "foo.localhost:8080",
    "[::1]:1080",
    "[::ffff:127.0.0.1]:8080",
    "0.0.0.0:80",
    "[::]:80",
    "user:pass@127.0.0.1:8080",
])
def test_local_addresses_detected(address):
    assert isLocalProxyAddress(address) is True


@pytest.mark.parametrize("address", [
    "8.8.8.8:8080",
    "1.1.1.1:443",
    "192.168.1.10:8080",  # 非回环私网地址不在此处误伤，由采集/校验层处理
    "[2001:4860:4860::8888]:443",
    "[::ffff:8.8.8.8]:443",
    "proxy.example.com:8080",
    "user:pass@8.8.8.8:8080",
    "",
    None,
])
def test_remote_addresses_not_treated_as_local(address):
    assert isLocalProxyAddress(address) is False


def test_extract_proxy_host():
    assert extractProxyHost("127.0.0.1:21009") == "127.0.0.1"
    assert extractProxyHost("user:pass@127.0.0.1:8080") == "127.0.0.1"
    assert extractProxyHost("[::1]:1080") == "::1"
    assert extractProxyHost("proxy.example.com:3128") == "proxy.example.com"


def _gateway(monkeypatch, allow="false"):
    monkeypatch.setenv("GATEWAY_ALLOW_LOCAL_UPSTREAM", allow)
    with patch("gateway.proxyGateway.ProxyHandler"):
        return ProxyGateway(
            host="127.0.0.1", port=0, strategy="random", auth="", retry=2,
            connect_timeout=1, header_timeout=1, monitor=False,
        )


def test_gateway_default_rejects_loopback_returned_by_handler(monkeypatch):
    gateway = _gateway(monkeypatch, allow="false")
    assert gateway.allow_local_upstream is False
    local = Proxy("127.0.0.1:21009", protocol="socks5", source="airport/节点A")
    remote = Proxy("8.8.8.8:8080")
    handler = MagicMock()
    handler.get.side_effect = [local, local, remote]
    gateway.proxy_handler = handler
    # 即使 handler 忽略 exclude_local 返回本机地址，也会丢弃并重新选择，最终选到远端代理
    assert gateway.selectProxy(False, "random", exclude=set()) is remote
    assert handler.get.call_count == 3
    assert all(call.kwargs["exclude_local"] is True for call in handler.get.call_args_list)


def test_gateway_returns_none_when_only_loopback_available(monkeypatch):
    gateway = _gateway(monkeypatch, allow="false")
    local = Proxy("127.0.0.1:21009", protocol="socks5", source="airport/节点A")
    handler = MagicMock()
    handler.get.return_value = local
    gateway.proxy_handler = handler
    # 宁可无代理可用，也不回退使用本机地址
    assert gateway.selectProxy(False, "random", exclude=set()) is None
    assert handler.get.call_count == 5
    # 多级链同样不会把本机地址放进任何一级
    handler.reset_mock()
    gateway.chain_enabled = True
    gateway.chain_max = 2
    gateway.chain_random = False
    gateway.chain_prefer_airport = True
    assert gateway.selectChain(https=False, strategy="random") == []
    assert handler.get.call_count > 0


def test_gateway_allows_loopback_only_when_explicitly_enabled(monkeypatch):
    gateway = _gateway(monkeypatch, allow="true")
    assert gateway.allow_local_upstream is True
    local = Proxy("127.0.0.1:21009", protocol="socks5", source="airport/节点A")
    handler = MagicMock()
    handler.get.return_value = local
    gateway.proxy_handler = handler
    assert gateway.selectProxy(False, "random", exclude=set()) is local
    assert handler.get.call_args.kwargs["exclude_local"] is False


def test_proxy_handler_get_exclude_local_filters_before_selection():
    with patch("handler.proxyHandler.DbClient"):
        handler = ProxyHandler()
    handler.db = MagicMock()
    handler.conf = MagicMock(defaultStrategy="random")
    local = Proxy("127.0.0.1:21009", protocol="socks5", source="airport/节点A")
    remote = Proxy("8.8.8.8:8080")
    handler.db.getAll.return_value = [local.to_json, remote.to_json]
    result = handler.get(https=False, strategy="round_robin", exclude_local=True)
    assert result.proxy == "8.8.8.8:8080"
    # exclude_local 强制走 getAll，不命中 DbClient.get 的随机快捷路径
    handler.db.get.assert_not_called()
    handler.db.getAll.assert_called_once_with(False)

    handler.db.getAll.return_value = [local.to_json]
    assert handler.get(https=False, strategy="round_robin", exclude_local=True) is None
