# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     testValidator.py
   Description :   formatValidator正则测试
   Author :        JHao
   date：          2026/5/28
-------------------------------------------------
   Change Activity:
                   2026/05/28:
-------------------------------------------------
"""
__author__ = 'JHao'

import re
import socket
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from unittest.mock import patch, MagicMock

import helper.validator as validator_mod

# 直接导入 IP_REGEX 和 formatValidator，不导入整个 validator 模块（避免模块级副作用）
from helper.proxy import Proxy
from helper.validator import (
    IP_REGEX,
    buildProxyDict,
    formatValidator,
    httpTimeOutValidator,
    httpsTimeOutValidator,
    customValidatorExample,
)


class TestIPRegex:

    @pytest.mark.parametrize("proxy", [
        "1.2.3.4:8080",
        "192.168.1.1:3128",
        "10.0.0.1:80",
        "255.255.255.255:65535",
        "0.0.0.0:1",
        "1.2.3.4:99999",   # regex 不校验端口范围
        "999.1.1.1:80",    # regex 不校验 IP 范围
        "user:pass@1.2.3.4:8080",
        "admin:secret@192.168.1.1:443",
    ])
    def test_valid_proxy_format(self, proxy):
        assert IP_REGEX.fullmatch(proxy) is not None, f"应匹配: {proxy}"

    @pytest.mark.parametrize("proxy", [
        "",
        "abc",
        "1.2.3.4",
        "1.2.3.4:",
        ":8080",
        "1.2.3.4:abc",
        "1.2.3.4:8080:extra",
        "host:8080",
    ])
    def test_invalid_proxy_format(self, proxy):
        assert IP_REGEX.fullmatch(proxy) is None, f"不应匹配: {proxy}"


class TestFormatValidator:

    @pytest.mark.parametrize("proxy", [
        "1.2.3.4:8080",
        "192.168.1.1:3128",
        "user:pass@10.0.0.1:80",
    ])
    def test_valid_returns_true(self, proxy):
        assert formatValidator(proxy) is True

    @pytest.mark.parametrize("proxy", [
        "",
        "abc",
        "1.2.3.4",
    ])
    def test_invalid_returns_false(self, proxy):
        assert formatValidator(proxy) is False


class TestHttpTimeOutValidator:
    """httpTimeOutValidator 测试"""

    @patch("helper.validator.head")
    def test_returns_true_on_200(self, mock_head):
        """status_code=200 -> True"""
        mock_head.return_value = MagicMock(status_code=200)
        assert httpTimeOutValidator("1.2.3.4:8080") is True

    @patch("helper.validator.head")
    def test_returns_false_on_non_200(self, mock_head):
        """status_code=502 -> False"""
        mock_head.return_value = MagicMock(status_code=502)
        assert httpTimeOutValidator("1.2.3.4:8080") is False

    @patch("helper.validator.head")
    def test_returns_false_on_exception(self, mock_head):
        """head() raise Timeout -> False"""
        mock_head.side_effect = TimeoutError("connection timed out")
        assert httpTimeOutValidator("1.2.3.4:8080") is False


class TestHttpsTimeOutValidator:
    """httpsTimeOutValidator 测试"""

    @patch("helper.validator.head")
    def test_returns_true_on_200(self, mock_head):
        """status_code=200 -> True"""
        mock_head.return_value = MagicMock(status_code=200)
        assert httpsTimeOutValidator("1.2.3.4:8080") is True
        # 验证 verify=False 被传递
        call_kwargs = mock_head.call_args
        assert call_kwargs[1]["verify"] is False

    @patch("helper.validator.head")
    def test_returns_false_on_non_200(self, mock_head):
        """status_code=502 -> False"""
        mock_head.return_value = MagicMock(status_code=502)
        assert httpsTimeOutValidator("1.2.3.4:8080") is False

    @patch("helper.validator.head")
    def test_returns_false_on_exception(self, mock_head):
        """head() raise Timeout -> False"""
        mock_head.side_effect = TimeoutError("connection timed out")
        assert httpsTimeOutValidator("1.2.3.4:8080") is False


class TestBuildProxyDict:
    """按代理协议构造 requests proxies 参数"""

    def test_http_keeps_legacy_behavior(self):
        assert buildProxyDict("1.2.3.4:8080") == {
            "http": "http://1.2.3.4:8080",
            "https": "https://1.2.3.4:8080",
        }
        assert buildProxyDict(Proxy("1.2.3.4:8080")) == {
            "http": "http://1.2.3.4:8080",
            "https": "https://1.2.3.4:8080",
        }

    def test_socks5_uses_socks5h(self):
        proxies = buildProxyDict(Proxy("1.2.3.4:1080", protocol="socks5"))
        assert proxies == {"http": "socks5h://1.2.3.4:1080",
                           "https": "socks5h://1.2.3.4:1080"}

    def test_socks4_uses_socks4a(self):
        proxies = buildProxyDict(Proxy("1.2.3.4:1080", protocol="socks4"))
        assert proxies == {"http": "socks4a://1.2.3.4:1080",
                           "https": "socks4a://1.2.3.4:1080"}

    def test_https_protocol_uses_https_scheme(self):
        proxies = buildProxyDict(Proxy("1.2.3.4:443", protocol="https"))
        assert proxies == {"http": "https://1.2.3.4:443",
                           "https": "https://1.2.3.4:443"}


class TestSocksValidator:
    """SOCKS 代理校验路径"""

    @patch("helper.validator.head")
    def test_http_validator_socks5(self, mock_head):
        mock_head.return_value = MagicMock(status_code=200)
        proxy = Proxy("1.2.3.4:1080", protocol="socks5")
        assert httpTimeOutValidator(proxy) is True
        assert mock_head.call_args[1]["proxies"]["http"] == "socks5h://1.2.3.4:1080"

    @patch("helper.validator.head")
    def test_https_validator_socks4(self, mock_head):
        mock_head.return_value = MagicMock(status_code=200)
        proxy = Proxy("1.2.3.4:1080", protocol="socks4")
        assert httpsTimeOutValidator(proxy) is True
        assert mock_head.call_args[1]["proxies"]["https"] == "socks4a://1.2.3.4:1080"

    @patch("helper.validator.head")
    def test_socks_validator_exception_returns_false(self, mock_head):
        mock_head.side_effect = Exception("Missing dependencies for SOCKS support")
        assert httpTimeOutValidator(Proxy("1.2.3.4:1080", protocol="socks5")) is False


class TestCustomValidatorExample:
    """customValidatorExample 测试"""

    def test_always_returns_true(self):
        """customValidatorExample 始终返回 True"""
        assert customValidatorExample("1.2.3.4:8080") is True


class _LocalHttpHandler(BaseHTTPRequestHandler):
    """本地 HTTP 目标：任何请求都返回 200"""

    protocol_version = "HTTP/1.1"

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()

    def do_GET(self):
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class _LocalSocks5Server(object):
    """极简本地 SOCKS5 服务（无认证 CONNECT），用于验证 SOCKS 校验链路"""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self._stop = False
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        while not self._stop:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    @staticmethod
    def _recvExact(conn, size):
        buf = b""
        while len(buf) < size:
            data = conn.recv(size - len(buf))
            if not data:
                raise ConnectionError("closed")
            buf += data
        return buf

    def _handle(self, conn):
        remote = None
        try:
            ver, method_count = self._recvExact(conn, 2)
            self._recvExact(conn, method_count)
            conn.sendall(b"\x05\x00")

            ver, cmd, rsv, atyp = self._recvExact(conn, 4)
            if atyp == 1:
                host = socket.inet_ntoa(self._recvExact(conn, 4))
            elif atyp == 3:
                host = self._recvExact(conn, self._recvExact(conn, 1)[0]).decode()
            else:
                raise ConnectionError("unsupported atyp")
            port = struct.unpack("!H", self._recvExact(conn, 2))[0]

            remote = socket.create_connection((host, port), timeout=5)
            conn.sendall(b"\x05\x00\x00\x01" + socket.inet_aton("0.0.0.0") + b"\x00\x00")

            def pipe(src, dst):
                try:
                    while True:
                        data = src.recv(65536)
                        if not data:
                            break
                        dst.sendall(data)
                except OSError:
                    pass
                finally:
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass

            thread = threading.Thread(target=pipe, args=(conn, remote), daemon=True)
            thread.start()
            pipe(remote, conn)
            thread.join(timeout=3)
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
            if remote is not None:
                try:
                    remote.close()
                except OSError:
                    pass

    def close(self):
        self._stop = True
        try:
            self.sock.close()
        except OSError:
            pass


class TestSocksValidatorForward:
    """真实链路：PySocks -> 本地 SOCKS5 -> 本地 HTTP 目标"""

    def test_socks5_proxy_passes_http_validator(self, monkeypatch):
        http_server = ThreadingHTTPServer(("127.0.0.1", 0), _LocalHttpHandler)
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        socks_server = _LocalSocks5Server()
        try:
            monkeypatch.setattr(validator_mod.conf, "httpUrl",
                                "http://127.0.0.1:%d" % http_server.server_address[1],
                                raising=False)
            monkeypatch.setattr(validator_mod.conf, "verifyTimeout", 5, raising=False)

            proxy = Proxy("127.0.0.1:%d" % socks_server.port, protocol="socks5")
            assert httpTimeOutValidator(proxy) is True
        finally:
            socks_server.close()
            http_server.shutdown()

    def test_socks5_dead_proxy_returns_false(self, monkeypatch):
        """上游 SOCKS 端口关闭 -> 校验失败"""
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        dead_port = probe.getsockname()[1]
        probe.close()

        monkeypatch.setattr(validator_mod.conf, "httpUrl", "http://127.0.0.1:1", raising=False)
        monkeypatch.setattr(validator_mod.conf, "verifyTimeout", 2, raising=False)

        proxy = Proxy("127.0.0.1:%d" % dead_port, protocol="socks5")
        assert httpTimeOutValidator(proxy) is False