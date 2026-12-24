# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_gateway_chain.py
   Description :   代理网关多级代理链与匿名化请求头测试
   Author :        JHao
   date：          2026/12/11
-------------------------------------------------
   Change Activity:
                   2026/12/11: 覆盖链式选链、逐级建链、链尾转发、换链重试、请求头剥离
                               及 protocol="https"（TLS 加密代理）上游
-------------------------------------------------
"""
__author__ = 'JHao'

import asyncio
import contextlib
import ipaddress
import os
import socket
import ssl
import struct
import tempfile
from unittest.mock import MagicMock, patch

from helper.proxy import Proxy
from gateway.proxyGateway import (
    CONNECT_ESTABLISHED_HEAD,
    ProxyGateway,
    buildHttpRequestHead,
    chainLabel,
    createProxySslContext,
    encodeBasicAuth,
)

BUFFER_SIZE = 64 * 1024

WAF_BODY = b"<html><title>Just a moment...</title></html>"

# 内置自签证书（CN=127.0.0.1，SAN 含 127.0.0.1/localhost），
# 仅用于本地 TLS 假代理测试；网关以 CERT_NONE 模式连接，不校验证书。
TLS_CERT_PEM = """-----BEGIN CERTIFICATE-----
MIICyDCCAbCgAwIBAgIIfQ5esR9YE2MwDQYJKoZIhvcNAQELBQAwFDESMBAGA1UE
AxMJMTI3LjAuMC4xMB4XDTI2MDEwMTAwMDAwMFoXDTQwMDEwMTAwMDAwMFowFDES
MBAGA1UEAxMJMTI3LjAuMC4xMIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKC
AQEAwQtiP0e274dnsDHkiv2PpZ0MxzXbLQEG8uv9LKao/K7AWx41V611lg6SmUOb
9G+bP0iwQWUEDrjKK8rVuSC4iBll0oYZo5P1fe3PL+h9dy7xJyBzZ65UKEf047y3
aRcD7f8+yvbzrGhhtyy8dy5A/qr4cl7LJl2v1ZmjF4n1IxGf1XGZLae+TMRLM7vo
UUPIc9hVsmqZRKb18ktkZLi8MfwaKh2bZcdYxSHBTmcAkl+DyMGeDhibhZBKkSqD
LzJYZN8XL3gFQYG+jYBpE17jCC4BrIU+hJeQlBCUIOC9YOsJB2SjJ47/hQJ4WCxE
vo8hJhwMXzfX2uIojyPLto7llQIDAQABox4wHDAaBgNVHREEEzARhwR/AAABggls
b2NhbGhvc3QwDQYJKoZIhvcNAQELBQADggEBAAG7PwLkKi4XCuNHu9QBR9CuwCLB
GBS9Db8SnIVqjNmRJqwniJIqJKNWQXKVGYga+pTJh+Tmqqz9vH68DBhYF8gQ1dg7
lclLOihuWQD7JR/qXG121ksfj91DzSEzH21hpUuYUPASK91vZDK8iFQ47y5nY02B
EPLK2Nc0tqYGfBUJbOfW5BQlVHHxDtwcdxLvBURDvD+jMJz9EaU7k/Wa9Q5RxEXm
Ttp0Idk/HoKZKz2iQmYrEDFDvegfAG3XJvfN7ChfGyjQN/6OIYqao5nOBY0J3d6h
7Y4Qcb+OG2vo8QupELseW9mOLG5p7ac+kfcuh1caoAi4RhDbnsqSaJ8SbsA=
-----END CERTIFICATE-----"""

TLS_KEY_PEM = """-----BEGIN PRIVATE KEY-----
MIIEvgIBADANBgkqhkiG9w0BAQEFAASCBKgwggSkAgEAAoIBAQDBC2I/R7bvh2ew
MeSK/Y+lnQzHNdstAQby6/0spqj8rsBbHjVXrXWWDpKZQ5v0b5s/SLBBZQQOuMor
ytW5ILiIGWXShhmjk/V97c8v6H13LvEnIHNnrlQoR/TjvLdpFwPt/z7K9vOsaGG3
LLx3LkD+qvhyXssmXa/VmaMXifUjEZ/VcZktp75MxEszu+hRQ8hz2FWyaplEpvXy
S2RkuLwx/BoqHZtlx1jFIcFOZwCSX4PIwZ4OGJuFkEqRKoMvMlhk3xcveAVBgb6N
gGkTXuMILgGshT6El5CUEJQg4L1g6wkHZKMnjv+FAnhYLES+jyEmHAxfN9fa4iiP
I8u2juWVAgMBAAECggEBAL3iRLGaCQdzWTqm2Pcekr2EzZzmDMEn0X4BQvc4t+BU
xEDcZfvoU1FW5Dx9lFnLrhmBll28z1Dr03FgAvomhVzaHp4F6hJM550G3lVxinhB
ZFPoR5wkjgNRRED+0Co+yU7BUzKx1t4vjm5vQrK4fJYD9n4JYCpM3Tht906gFNB4
PmKSh14gglf3Qilt3cTcqC54+Kq5zhLNOD7OJxUb2OYmfZlNZb+lgXmiTdurCkQW
FeFdm2PC4X5/ubDIeexz41TZj+5GWV8VbDbbaEceAMjgrKWhpbNI8kZpID/tBKlG
3nvRLKtgI7KnSDRuRxg3wb8+AUrB/d0JC4xuaYJwwcECgYEA86fKspHrwiyW4+Ao
XPPRzkNTI8inJhcVld/FO8IQ1tircAeYa6lLHCLUNTpcqwYTfxyI+y0YaBASN0Ks
UQPQp189MTuHb6uwhPC7PN331jpio5DdA3PQ9bi0bLEdkbq1SfUxoTWBEzzCNRPY
gbQSVhTL0/ZbD/MFmOTVXu3bjJcCgYEAytMrFjJa1NMhKfHaTHNC6AlgH4kcPjMd
Tv79+HWoigjwtI5dy7yx3A6/42Ou8Oe6iYEAKaPyQ9i8cEM85geeHkZkLrzjyFTi
hsOP/mL/tCOhWJ5dRdj+XtCTmPIHZL8CDt2nUH5s6wAXHBSFFg+jgz2JqGUJenSC
nnK7wKcMKLMCgYEAo3F43RRZa6VximbBbKj5oj0zNhvRVBHEHwc+TPm/Rf+N8NaH
fiDQC42pgBMoOmkXBvtjP+peJuAw9/S3lpjSjJOsfqwKC/TFskexsgDL0V7U8Beq
yjgUgeBm10pwJWNzXKsnoZY8gWUOeYBYiZj7e9bza7okF6zTol5OayFvVv0CgYAk
OyKYPXiCShDDiGOBgplyD7KvD3QPHFxg7yX5CzOHLN+qsT/KFDQFZlEa0oS+nfZx
d6zKw3GUcxP+TdSEFtpE+DgPLUjXUWqBvk9rls2spSy+QtPQlVmjIEktahauBXzd
oPSxaVQVipeWOYgoj7SazhRYE2xlBokKut4VJQIEBwKBgCzsc+EGRgB1lutxEF2b
Xt1/592cngAD7FEUN1xUk8s69ZfZIXj/B7mfa6cCltdSL8IiyOWc3ZFKKFf1cJT0
laf9KaCCmPTVgWpI2c6yxjJ7cONiSyaBQIRAn7OTQdlZMMbTOxmHcLkeeoB083Fq
XjVdoWXpWNT5chwOLqlB7rx0
-----END PRIVATE KEY-----"""


def _createServerSslContext():
    """用内置自签证书创建 TLS 服务端上下文，避免依赖外部证书文件"""
    cert_fd, cert_path = tempfile.mkstemp(suffix=".pem")
    key_fd, key_path = tempfile.mkstemp(suffix=".pem")
    try:
        with os.fdopen(cert_fd, "w", encoding="utf-8") as cert_file:
            cert_file.write(TLS_CERT_PEM)
        with os.fdopen(key_fd, "w", encoding="utf-8") as key_file:
            key_file.write(TLS_KEY_PEM)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert_path, key_path)
        return context
    finally:
        for path in (cert_path, key_path):
            with contextlib.suppress(OSError):
                os.unlink(path)


# -------------------------------------------------
# 通用异步工具
# -------------------------------------------------

async def _pipe(reader, writer):
    """单向转发数据，对端关闭后结束"""
    try:
        while True:
            data = await reader.read(BUFFER_SIZE)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        with contextlib.suppress(Exception):
            if writer.can_write_eof():
                writer.write_eof()


async def _relay(left_reader, left_writer, right_reader, right_writer):
    """双向转发，任意一端关闭即结束"""
    tasks = [
        asyncio.ensure_future(_pipe(left_reader, right_writer)),
        asyncio.ensure_future(_pipe(right_reader, left_writer)),
    ]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _isIp(host):
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _splitHostPort(target):
    """拆分 host:port，兼容 IPv6 方括号写法"""
    host, _, port = target.rpartition(":")
    return host.strip("[]"), int(port)


def _closedPort():
    """获取一个当前没有监听的本地端口"""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
    finally:
        probe.close()


def _proxy(port, protocol="http", auth=None, source=""):
    """构造指向本地假代理的 Proxy 对象"""
    address = "127.0.0.1:%d" % port
    if auth:
        address = "%s@%s" % (auth, address)
    return Proxy(address, protocol=protocol, source=source)


def _lower(head):
    return head.lower()


# -------------------------------------------------
# 本地假服务
# -------------------------------------------------

class FakeHttpProxy(object):
    """假 HTTP 代理：CONNECT 时真正建隧道转发，普通请求记录后返回固定响应

    tls=True 时以 TLS 方式监听，用于模拟 protocol="https" 的 TLS 加密上游代理。
    """

    def __init__(self, mode="canned", body=b"ok", tls=False):
        self.mode = mode
        self.body = body
        self.tls = tls
        self.server = None
        self.port = None
        self.received = []
        self.connects = []

    async def start(self):
        ssl_context = _createServerSslContext() if self.tls else None
        self.server = await asyncio.start_server(
            self.handle, "127.0.0.1", 0, ssl=ssl_context
        )
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def handle(self, reader, writer):
        target_writer = None
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            self.received.append(head)
            request_line = head.split(b"\r\n", 1)[0].decode("iso-8859-1")

            if request_line.startswith("CONNECT "):
                target = request_line.split(" ")[1]
                self.connects.append(target)
                host, port = _splitHostPort(target)
                try:
                    target_reader, target_writer = await asyncio.wait_for(
                        asyncio.open_connection(host, port), timeout=2
                    )
                except OSError:
                    writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                    await writer.drain()
                    return
                writer.write(CONNECT_ESTABLISHED_HEAD)
                await writer.drain()
                await _relay(reader, writer, target_reader, target_writer)
            elif self.mode == "waf":
                writer.write(
                    b"HTTP/1.1 403 Forbidden\r\n"
                    b"Server: cloudflare\r\n"
                    b"Content-Type: text/html; charset=utf-8\r\n"
                    b"Content-Length: " + str(len(WAF_BODY)).encode() + b"\r\n"
                    b"Connection: close\r\n\r\n" + WAF_BODY
                )
                await writer.drain()
            else:
                writer.write(
                    b"HTTP/1.1 200 OK\r\n"
                    b"Content-Length: " + str(len(self.body)).encode() + b"\r\n"
                    b"Connection: close\r\n\r\n" + self.body
                )
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError, asyncio.TimeoutError):
            pass
        finally:
            if target_writer is not None:
                target_writer.close()
            writer.close()

    async def close(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()


class FakeSocks5Proxy(object):
    """假 SOCKS5 代理：方法协商、RFC1929 认证、CONNECT 后双向转发"""

    def __init__(self, username=None, password=None, fallback=None):
        self.username = username
        self.password = password
        # 域名目标时的连接地址，模拟上游代理自己解析域名
        self.fallback = fallback
        self.server = None
        self.port = None
        self.methods = []
        self.auth_attempts = []
        self.requests = []

    async def start(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def handle(self, reader, writer):
        target_writer = None
        try:
            version, nmethods = await reader.readexactly(2)
            if version != 5:
                return
            methods = list(await reader.readexactly(nmethods))
            self.methods.append(methods)

            if self.username is not None:
                if 2 not in methods:
                    writer.write(b"\x05\xff")
                    await writer.drain()
                    return
                writer.write(b"\x05\x02")
                await writer.drain()

                _, ulen = await reader.readexactly(2)
                username = (await reader.readexactly(ulen)).decode("utf-8")
                plen = (await reader.readexactly(1))[0]
                password = (await reader.readexactly(plen)).decode("utf-8")
                self.auth_attempts.append((username, password))
                if username != self.username or password != self.password:
                    writer.write(b"\x01\x01")
                    await writer.drain()
                    return
                writer.write(b"\x01\x00")
                await writer.drain()
            else:
                if 0 not in methods:
                    writer.write(b"\x05\xff")
                    await writer.drain()
                    return
                writer.write(b"\x05\x00")
                await writer.drain()

            _, cmd, _, atyp = await reader.readexactly(4)
            host = await self._readAddress(reader, atyp)
            port = struct.unpack("!H", await reader.readexactly(2))[0]
            self.requests.append((cmd, host, port))

            connect_host, connect_port = host, port
            if not _isIp(host):
                if self.fallback is None:
                    writer.write(self._reply(4))
                    await writer.drain()
                    return
                connect_host, connect_port = self.fallback

            try:
                target_reader, target_writer = await asyncio.wait_for(
                    asyncio.open_connection(connect_host, connect_port), timeout=2
                )
            except OSError:
                writer.write(self._reply(5))
                await writer.drain()
                return

            writer.write(self._reply(0))
            await writer.drain()
            await _relay(reader, writer, target_reader, target_writer)
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            pass
        finally:
            if target_writer is not None:
                target_writer.close()
            writer.close()

    @staticmethod
    def _reply(code):
        return bytes((5, code, 0, 1)) + b"\x7f\x00\x00\x01" + struct.pack("!H", 0)

    @staticmethod
    async def _readAddress(reader, atyp):
        if atyp == 1:
            raw = await reader.readexactly(4)
            return ".".join(str(byte) for byte in raw)
        if atyp == 3:
            length = (await reader.readexactly(1))[0]
            return (await reader.readexactly(length)).decode("utf-8")
        if atyp == 4:
            raw = await reader.readexactly(16)
            return str(ipaddress.IPv6Address(raw))
        raise ValueError("invalid socks5 address type: %s" % atyp)

    async def close(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()


class FakeTargetServer(object):
    """假目标服务：echo 模式回显数据，http 模式记录请求并返回固定响应"""

    def __init__(self, mode="http", body=b"ok"):
        self.mode = mode
        self.body = body
        self.server = None
        self.port = None
        self.received = []

    async def start(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def handle(self, reader, writer):
        try:
            if self.mode == "echo":
                while True:
                    data = await reader.read(BUFFER_SIZE)
                    if not data:
                        break
                    writer.write(data)
                    await writer.drain()
            else:
                head = await reader.readuntil(b"\r\n\r\n")
                self.received.append(head)
                body = self.body
                writer.write(
                    b"HTTP/1.1 200 OK\r\n"
                    b"Content-Type: text/plain; charset=utf-8\r\n"
                    b"Content-Length: " + str(len(body)).encode() + b"\r\n"
                    b"Connection: close\r\n\r\n" + body
                )
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            writer.close()

    async def close(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()


# -------------------------------------------------
# 网关启动/请求辅助
# -------------------------------------------------

def _makeGateway(chain_enabled=True, chain_max=2, chain_random=False,
                 chain_prefer_airport=False, hop_strategies=None,
                 hop_sources=None):
    """构造用于选链逻辑测试的网关（proxy_handler 替换为 MagicMock）"""
    with patch("gateway.proxyGateway.ProxyHandler"):
        gateway = ProxyGateway(
            host="127.0.0.1",
            port=0,
            strategy="random",
            auth="",
            retry=1,
            connect_timeout=2,
            header_timeout=2,
            monitor=False,
        )
    gateway.chain_enabled = chain_enabled
    gateway.chain_max = chain_max
    gateway.chain_random = chain_random
    gateway.chain_prefer_airport = chain_prefer_airport
    gateway.chain_hop_strategies = list(hop_strategies or [])
    gateway.chain_hop_sources = list(hop_sources or [])
    gateway.waf_enabled = False
    gateway.waf_detector = None
    gateway.proxy_handler = MagicMock()
    return gateway


async def _startGateway(proxies, retry=1, chain_enabled=True, chain_max=2,
                        chain_random=False, chain_prefer_airport=False,
                        strip_headers=None, waf_enabled=False, monitor=False):
    """启动被测网关，proxies 为 Proxy 列表或单个 Proxy"""
    with patch("gateway.proxyGateway.ProxyHandler"):
        gateway = ProxyGateway(
            host="127.0.0.1",
            port=0,
            strategy="random",
            auth="",
            retry=retry,
            connect_timeout=2,
            header_timeout=2,
            monitor=monitor,
        )
    gateway.chain_enabled = chain_enabled
    gateway.chain_max = chain_max
    gateway.chain_random = chain_random
    gateway.chain_prefer_airport = chain_prefer_airport
    gateway.waf_enabled = waf_enabled
    if not waf_enabled:
        gateway.waf_detector = None
    if strip_headers is not None:
        gateway.strip_headers = strip_headers

    gateway.proxy_handler = MagicMock()
    if isinstance(proxies, list):
        gateway.proxy_handler.get.side_effect = list(proxies)
    else:
        gateway.proxy_handler.get.return_value = proxies

    server = await asyncio.start_server(gateway.handleClient, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return gateway, server, port


async def _closeGateway(server):
    server.close()
    await server.wait_closed()


async def _roundtrip(gateway_port, request):
    """向网关发送一个请求并读回完整响应"""
    reader, writer = await asyncio.open_connection("127.0.0.1", gateway_port)
    try:
        writer.write(request)
        await writer.drain()
        return await asyncio.wait_for(reader.read(), timeout=3)
    finally:
        writer.close()


# -------------------------------------------------
# selectChain 选链
# -------------------------------------------------

class TestSelectChain:
    """selectChain 级数选择与机场优先逻辑"""

    def test_disabled_returns_single_proxy(self):
        gateway = _makeGateway(chain_enabled=False)
        proxy = Proxy("1.2.3.4:8080")
        gateway.proxy_handler.get.return_value = proxy

        chain = gateway.selectChain(https=False, strategy="random", exclude=set())

        assert chain == [proxy]
        assert gateway.proxy_handler.get.call_count == 1

    def test_disabled_empty_pool(self):
        gateway = _makeGateway(chain_enabled=False)
        gateway.proxy_handler.get.return_value = None

        assert gateway.selectChain(https=False, strategy="random") == []

    def test_depth_equals_chain_max(self):
        gateway = _makeGateway(chain_max=3)
        proxies = [Proxy("1.1.1.1:80"), Proxy("2.2.2.2:80"), Proxy("3.3.3.3:80")]
        gateway.proxy_handler.get.side_effect = list(proxies)

        chain = gateway.selectChain(https=False, strategy="random", exclude=set())

        assert chain == proxies
        calls = gateway.proxy_handler.get.call_args_list
        assert len(calls) == 3
        assert calls[0].kwargs["exclude"] == set()
        assert calls[1].kwargs["exclude"] == {"1.1.1.1:80"}
        assert calls[2].kwargs["exclude"] == {"1.1.1.1:80", "2.2.2.2:80"}

    def test_random_depth_between_two_and_max(self):
        gateway = _makeGateway(chain_max=4, chain_random=True)
        gateway.proxy_handler.get.side_effect = [
            Proxy("1.1.1.1:80"), Proxy("2.2.2.2:80"),
        ]

        with patch("gateway.proxyGateway.random.randint", return_value=2) as randint:
            chain = gateway.selectChain(https=False, strategy="random")

        assert len(chain) == 2
        randint.assert_called_once_with(2, 4)

    def test_random_depth_ignored_when_max_one(self):
        gateway = _makeGateway(chain_max=1, chain_random=True)
        gateway.proxy_handler.get.return_value = Proxy("1.1.1.1:80")

        with patch("gateway.proxyGateway.random.randint") as randint:
            chain = gateway.selectChain(https=False, strategy="random")

        assert len(chain) == 1
        randint.assert_not_called()

    def test_skips_unavailable_hops(self):
        gateway = _makeGateway(chain_max=3)
        gateway.proxy_handler.get.side_effect = [
            Proxy("1.1.1.1:80"), None, Proxy("3.3.3.3:80"),
        ]

        chain = gateway.selectChain(https=False, strategy="random", exclude=set())

        assert [item.proxy for item in chain] == ["1.1.1.1:80", "3.3.3.3:80"]

    def test_empty_pool_returns_empty_list(self):
        gateway = _makeGateway(chain_max=2)
        gateway.proxy_handler.get.return_value = None

        assert gateway.selectChain(https=False, strategy="random") == []

    def test_prefer_airport_first_hop(self):
        gateway = _makeGateway(chain_max=2, chain_prefer_airport=True)
        airport = Proxy("10.0.0.1:1080", protocol="socks5",
                        source="airport/node1")
        normal = Proxy("2.2.2.2:8080")
        calls = []

        def fake_get(**kwargs):
            calls.append(kwargs)
            return airport if kwargs.get("source") == "airport" else normal

        gateway.proxy_handler.get.side_effect = fake_get

        chain = gateway.selectChain(https=False, strategy="random", exclude=set())

        assert chain == [airport, normal]
        assert calls[0]["source"] == "airport"
        assert calls[0]["exclude"] == set()
        assert calls[1]["source"] is None

    def test_airport_fallback_when_no_airport(self):
        gateway = _makeGateway(chain_max=2, chain_prefer_airport=True)
        normal = [Proxy("2.2.2.2:8080"), Proxy("3.3.3.3:8080")]
        calls = []

        def fake_get(**kwargs):
            calls.append(kwargs)
            if kwargs.get("source") == "airport":
                return None
            return normal.pop(0)

        gateway.proxy_handler.get.side_effect = fake_get

        chain = gateway.selectChain(https=False, strategy="random")

        assert [item.proxy for item in chain] == ["2.2.2.2:8080", "3.3.3.3:8080"]
        # 首级先按机场来源取，失败后回退普通选择
        assert calls[0]["source"] == "airport"
        assert calls[1]["source"] is None
        assert calls[0]["exclude"] == set()

    def test_prefer_airport_disabled(self):
        gateway = _makeGateway(chain_max=2, chain_prefer_airport=False)
        gateway.proxy_handler.get.side_effect = [
            Proxy("1.1.1.1:80"), Proxy("2.2.2.2:80"),
        ]

        gateway.selectChain(https=False, strategy="random", exclude=set())

        for call in gateway.proxy_handler.get.call_args_list:
            assert call.kwargs["source"] is None

    def test_airport_not_used_for_single_level(self):
        gateway = _makeGateway(chain_enabled=False, chain_max=2,
                               chain_prefer_airport=True)
        gateway.proxy_handler.get.return_value = Proxy("1.1.1.1:80")

        gateway.selectChain(https=False, strategy="random")

        assert gateway.proxy_handler.get.call_count == 1
        assert gateway.proxy_handler.get.call_args.kwargs["source"] is None

    def test_https_flag_forwarded_to_each_hop(self):
        gateway = _makeGateway(chain_max=2)
        gateway.proxy_handler.get.side_effect = [
            Proxy("1.1.1.1:443", https=True), Proxy("2.2.2.2:443", https=True),
        ]

        gateway.selectChain(https=True, strategy="random", exclude=set())

        for call in gateway.proxy_handler.get.call_args_list:
            assert call.kwargs["https"] is True
            assert call.kwargs["key"] == "gateway:https"


class TestSelectChainHops:
    """逐级切换：每一级可独立配置选择策略与来源"""

    def test_per_hop_strategies(self):
        gateway = _makeGateway(
            chain_max=3, hop_strategies=["round_robin", "weighted", "random"])
        proxies = [Proxy("1.1.1.1:80"), Proxy("2.2.2.2:80"), Proxy("3.3.3.3:80")]
        gateway.proxy_handler.get.side_effect = list(proxies)

        chain = gateway.selectChain(https=False, strategy="random", exclude=set())

        assert chain == proxies
        strategies = [call.kwargs["strategy"]
                      for call in gateway.proxy_handler.get.call_args_list]
        assert strategies == ["round_robin", "weighted", "random"]

    def test_hop_strategy_falls_back_to_request(self):
        gateway = _makeGateway(chain_max=3, hop_strategies=["round_robin"])
        gateway.proxy_handler.get.side_effect = [
            Proxy("1.1.1.1:80"), Proxy("2.2.2.2:80"), Proxy("3.3.3.3:80"),
        ]

        gateway.selectChain(https=False, strategy="weighted", exclude=set())

        strategies = [call.kwargs["strategy"]
                      for call in gateway.proxy_handler.get.call_args_list]
        assert strategies == ["round_robin", "weighted", "weighted"]

    def test_hop_strategy_placeholder_uses_request(self):
        gateway = _makeGateway(chain_max=2, hop_strategies=[None, "round_robin"])
        gateway.proxy_handler.get.side_effect = [
            Proxy("1.1.1.1:80"), Proxy("2.2.2.2:80"),
        ]

        gateway.selectChain(https=False, strategy="random", exclude=set())

        strategies = [call.kwargs["strategy"]
                      for call in gateway.proxy_handler.get.call_args_list]
        assert strategies == ["random", "round_robin"]

    def test_per_hop_sources(self):
        gateway = _makeGateway(chain_max=2, chain_prefer_airport=False,
                               hop_sources=["airport", None])
        airport = Proxy("10.0.0.1:1080", protocol="socks5",
                        source="airport/node1")
        normal = Proxy("2.2.2.2:8080")
        calls = []

        def fake_get(**kwargs):
            calls.append(kwargs)
            return airport if kwargs.get("source") == "airport" else normal

        gateway.proxy_handler.get.side_effect = fake_get

        chain = gateway.selectChain(https=False, strategy="random", exclude=set())

        assert chain == [airport, normal]
        assert [call["source"] for call in calls] == ["airport", None]

    def test_hop_source_overrides_prefer_airport(self):
        gateway = _makeGateway(chain_max=2, chain_prefer_airport=True,
                               hop_sources=["free", None])
        gateway.proxy_handler.get.return_value = Proxy("1.1.1.1:80")

        gateway.selectChain(https=False, strategy="random", exclude=set())

        calls = gateway.proxy_handler.get.call_args_list
        assert calls[0].kwargs["source"] == "free"
        assert calls[1].kwargs["source"] is None

    def test_each_hop_can_be_limited_to_source(self):
        gateway = _makeGateway(chain_max=2, chain_prefer_airport=False,
                               hop_sources=["airport", "free"])
        gateway.proxy_handler.get.return_value = Proxy("1.1.1.1:80")

        gateway.selectChain(https=False, strategy="random", exclude=set())

        sources = [call.kwargs["source"]
                   for call in gateway.proxy_handler.get.call_args_list]
        assert sources == ["airport", "free"]

    def test_single_level_ignores_hop_config(self):
        gateway = _makeGateway(chain_enabled=False,
                               hop_strategies=["round_robin"],
                               hop_sources=["airport"])
        gateway.proxy_handler.get.return_value = Proxy("1.1.1.1:80")

        chain = gateway.selectChain(https=False, strategy="random")

        assert len(chain) == 1
        kwargs = gateway.proxy_handler.get.call_args.kwargs
        assert kwargs["strategy"] == "random"
        assert kwargs["source"] is None

    def test_chain_hop_config_loaded_from_conf(self, monkeypatch):
        monkeypatch.setenv("GATEWAY_CHAIN_HOP_STRATEGIES", "round_robin,,weighted")
        monkeypatch.setenv("GATEWAY_CHAIN_HOP_SOURCES", "airport,-")
        with patch("gateway.proxyGateway.ProxyHandler"):
            gateway = ProxyGateway(host="127.0.0.1", port=0, monitor=False)

        assert gateway.chain_hop_strategies == ["round_robin", None, "weighted"]
        assert gateway.chain_hop_sources == ["airport", None]


class TestRuntimeChainConfig:
    """前端运行时配置热更新：每级策略/来源变化后网关自动生效并可恢复默认"""

    def test_override_applied_and_reverted(self):
        from monitor.monitorStore import MonitorStore
        gateway = _makeGateway(chain_enabled=False, chain_max=2,
                               chain_prefer_airport=False)
        store = MonitorStore()
        store.setRuntimeConfig({
            "gatewayChainEnabled": True,
            "gatewayChainMax": 3,
            "gatewayChainRandom": False,
            "gatewayChainPreferAirport": False,
            "gatewayChainHopStrategies": ["round_robin", "random"],
            "gatewayChainHopSources": ["airport", None],
        })

        gateway._applyRuntimeChainConfig()

        assert gateway.chain_enabled is True
        assert gateway.chain_max == 3
        assert gateway.chain_random is False
        assert gateway.chain_prefer_airport is False
        assert gateway.chain_hop_strategies == ["round_robin", "random"]
        assert gateway.chain_hop_sources == ["airport", None]

        store.clearRuntimeConfig()
        gateway._applyRuntimeChainConfig()

        # 清除覆盖后恢复 setting.py / 环境变量默认值
        assert gateway.chain_enabled is False
        assert gateway.chain_max == 2
        assert gateway.chain_random is True
        assert gateway.chain_prefer_airport is True
        assert gateway.chain_hop_strategies == []
        assert gateway.chain_hop_sources == []


class TestChainLabel:
    """链路日志标签"""

    def test_masks_auth_per_hop(self):
        chain = [Proxy("user:pass@1.1.1.1:80"), Proxy("2.2.2.2:80")]
        assert chainLabel(chain) == "***@1.1.1.1:80 > 2.2.2.2:80"


class TestBuildHttpRequestHead:
    """匿名化请求头剥离"""

    def test_default_strip_headers(self):
        head = buildHttpRequestHead(
            "GET", "http://example.com/", "HTTP/1.1",
            [("Host", "example.com"),
             ("X-Forwarded-For", "1.2.3.4"),
             ("x-real-ip", "5.6.7.8"),
             ("Via", "1.1 someone"),
             ("Forwarded", "for=1.2.3.4"),
             ("X-Custom", "keep-me")],
        )
        text = head.decode("iso-8859-1").lower()
        assert "x-forwarded-for" not in text
        assert "x-real-ip" not in text
        assert "via:" not in text
        assert "forwarded:" not in text
        assert "x-custom: keep-me" in text
        assert "host: example.com" in text

    def test_custom_strip_headers(self):
        head = buildHttpRequestHead(
            "GET", "http://example.com/", "HTTP/1.1",
            [("Host", "example.com"), ("X-Custom", "1"), ("Via", "2")],
            strip_headers=["x-custom"],
        )
        text = head.decode("iso-8859-1")
        assert "X-Custom" not in text
        assert "Via: 2" in text


class TestProxySslContext:
    """TLS 加密上游代理（protocol="https"）的 SSL 上下文"""

    def test_disables_certificate_verification(self):
        context = createProxySslContext()
        assert context.check_hostname is False
        assert context.verify_mode == ssl.CERT_NONE


# -------------------------------------------------
# 转发集成测试（本地假代理/假目标）
# -------------------------------------------------

async def _test_connect_chain_http_http():
    """http -> http 两级代理链的 CONNECT 隧道"""
    target = await FakeTargetServer("echo").start()
    hop1 = await FakeHttpProxy().start()
    hop2 = await FakeHttpProxy().start()
    gateway, server, gateway_port = await _startGateway(
        [_proxy(hop1.port, auth="leader:pwd"), _proxy(hop2.port)],
        retry=1, chain_max=2,
    )
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", gateway_port)
        try:
            connect_target = "127.0.0.1:%d" % target.port
            writer.write(
                ("CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (
                    connect_target, connect_target)).encode()
            )
            await writer.drain()

            response_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"),
                                                   timeout=3)
            assert response_head == CONNECT_ESTABLISHED_HEAD

            # 第一跳收到通往第二跳的 CONNECT，并携带第一跳认证
            assert hop1.connects == ["127.0.0.1:%d" % hop2.port]
            assert hop1.received[0].startswith(
                b"CONNECT 127.0.0.1:%d HTTP/1.1" % hop2.port)
            assert encodeBasicAuth("leader:pwd").encode("iso-8859-1") in hop1.received[0]
            # 链尾收到通往目标的 CONNECT
            assert hop2.connects == [connect_target]

            writer.write(b"ping")
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(4), timeout=3) == b"ping"
        finally:
            writer.close()
    finally:
        await _closeGateway(server)
        await hop1.close()
        await hop2.close()
        await target.close()


async def _test_http_chain_http_http_forward():
    """http -> http 链转发绝对 URI，链尾 HTTP hop 携带认证，指标记录完整链"""
    hop1 = await FakeHttpProxy().start()
    hop2 = await FakeHttpProxy().start()
    monitor = MagicMock()
    gateway, server, gateway_port = await _startGateway(
        [_proxy(hop1.port), _proxy(hop2.port, auth="hop2user:hop2pass")],
        retry=1, chain_max=2, monitor=monitor,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/chain HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")

        assert hop1.connects == ["127.0.0.1:%d" % hop2.port]
        assert hop2.received[0].startswith(b"GET http://example.com/chain HTTP/1.1")
        assert encodeBasicAuth("hop2user:hop2pass").encode("iso-8859-1") in hop2.received[0]

        # 指标中的链路标签形如 "hop1 > ***@hop2"，逐级隐藏认证信息
        assert monitor.recordGatewayRequest.called
        kwargs = monitor.recordGatewayRequest.call_args.kwargs
        assert kwargs["success"] is True
        assert kwargs["proxy"] == "127.0.0.1:%d > ***@127.0.0.1:%d" % (
            hop1.port, hop2.port)
    finally:
        await _closeGateway(server)
        await hop1.close()
        await hop2.close()


async def _test_http_chain_socks5_to_http():
    """socks5 -> http 链：链尾 HTTP hop 收绝对 URI"""
    hop1 = await FakeSocks5Proxy().start()
    hop2 = await FakeHttpProxy().start()
    gateway, server, gateway_port = await _startGateway(
        [_proxy(hop1.port, protocol="socks5"), _proxy(hop2.port)],
        retry=1, chain_max=2,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/socks5-http HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")

        assert hop1.requests == [(1, "127.0.0.1", hop2.port)]
        assert hop2.received[0].startswith(
            b"GET http://example.com/socks5-http HTTP/1.1")
    finally:
        await _closeGateway(server)
        await hop1.close()
        await hop2.close()


async def _test_http_chain_http_to_socks5():
    """http -> socks5 链：链尾 SOCKS5 hop 刷写 origin-form 并补全 Host"""
    target = await FakeTargetServer("http").start()
    hop1 = await FakeHttpProxy().start()
    hop2 = await FakeSocks5Proxy(fallback=("127.0.0.1", target.port)).start()
    gateway, server, gateway_port = await _startGateway(
        [_proxy(hop1.port), _proxy(hop2.port, protocol="socks5")],
        retry=1, chain_max=2,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/via-socks HTTP/1.1\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")

        assert hop1.connects == ["127.0.0.1:%d" % hop2.port]
        assert hop2.requests == [(1, "example.com", 80)]
        request = target.received[0]
        assert request.startswith(b"GET /via-socks HTTP/1.1")
        assert b"Host: example.com" in request
    finally:
        await _closeGateway(server)
        await hop1.close()
        await hop2.close()
        await target.close()


async def _test_http_chain_socks5_to_socks5():
    """socks5 -> socks5 链：两级 SOCKS5 认证与目标连接"""
    target = await FakeTargetServer("http").start()
    hop1 = await FakeSocks5Proxy(username="u1", password="p1").start()
    hop2 = await FakeSocks5Proxy(
        username="u2", password="p2", fallback=("127.0.0.1", target.port)
    ).start()
    gateway, server, gateway_port = await _startGateway(
        [_proxy(hop1.port, protocol="socks5", auth="u1:p1"),
         _proxy(hop2.port, protocol="socks5", auth="u2:p2")],
        retry=1, chain_max=2,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/double-socks HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")

        assert hop1.auth_attempts == [("u1", "p1")]
        assert hop1.requests == [(1, "127.0.0.1", hop2.port)]
        assert hop2.auth_attempts == [("u2", "p2")]
        assert hop2.requests == [(1, "example.com", 80)]
        request = target.received[0]
        assert request.startswith(b"GET /double-socks HTTP/1.1")
        assert b"Host: example.com" in request
    finally:
        await _closeGateway(server)
        await hop1.close()
        await hop2.close()
        await target.close()


async def _test_chain_failure_retries_next_chain():
    """链中第一级连接失败时，换一条链重试"""
    hop1 = await FakeHttpProxy().start()
    hop2 = await FakeHttpProxy().start()
    bad1 = "127.0.0.1:%d" % _closedPort()
    bad2 = "127.0.0.1:%d" % _closedPort()
    gateway, server, gateway_port = await _startGateway(
        [Proxy(bad1), Proxy(bad2), _proxy(hop1.port), _proxy(hop2.port)],
        retry=2, chain_max=2,
    )
    gateway.auto_correct_enabled = False
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/retry-chain HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")

        calls = gateway.proxy_handler.get.call_args_list
        assert len(calls) == 4
        # 第二次选链时整条失败链都已加入 exclude
        assert calls[2].kwargs["exclude"] == {bad1, bad2}
        assert hop2.received
    finally:
        await _closeGateway(server)
        await hop1.close()
        await hop2.close()


async def _test_chain_failure_falls_back_to_single_hop():
    """自动纠错：首条链连接失败后，下一次尝试降级为单跳而不是继续选两级链"""
    hop = await FakeHttpProxy().start()
    bad1 = "127.0.0.1:%d" % _closedPort()
    bad2 = "127.0.0.1:%d" % _closedPort()
    gateway, server, gateway_port = await _startGateway(
        [Proxy(bad1), Proxy(bad2), _proxy(hop.port)],
        retry=2, chain_max=2,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/fallback-single HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")
        calls = gateway.proxy_handler.get.call_args_list
        # 第一次选了两级链（bad1、bad2），失败后第二次只选一个代理（hop）
        assert len(calls) == 3
        assert calls[2].kwargs["exclude"] == {bad1, bad2}
        assert hop.received
        assert gateway._health[bad2]["failures"] == 1
        assert gateway._health[bad2]["cooldown_until"] == 0.0
    finally:
        await _closeGateway(server)
        await hop.close()


async def _test_chain_waf_retry_reselects_chain():
    """WAF 命中后重新整链选择，并把旧链全部地址加入 exclude"""
    hop1a = await FakeHttpProxy().start()
    waf_hop = await FakeHttpProxy(mode="waf").start()
    hop1b = await FakeHttpProxy().start()
    ok_hop = await FakeHttpProxy().start()
    gateway, server, gateway_port = await _startGateway(
        [_proxy(hop1a.port), _proxy(waf_hop.port),
         _proxy(hop1b.port), _proxy(ok_hop.port)],
        retry=3, chain_max=2, waf_enabled=True,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/waf-retry HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200")
        assert response.endswith(b"ok")
        assert b"X-ProxyPool-WAF" not in response

        assert waf_hop.received
        assert ok_hop.received
        calls = gateway.proxy_handler.get.call_args_list
        assert len(calls) == 4
        # 预选下一条链时，旧链两个 hop 都在 exclude 中
        assert calls[2].kwargs["exclude"] == {
            "127.0.0.1:%d" % hop1a.port,
            "127.0.0.1:%d" % waf_hop.port,
        }
    finally:
        await _closeGateway(server)
        await hop1a.close()
        await waf_hop.close()
        await hop1b.close()
        await ok_hop.close()


async def _test_single_level_forward_not_regressed():
    """chain 关闭时保持原有单级代理行为"""
    upstream = await FakeHttpProxy().start()
    gateway, server, gateway_port = await _startGateway(
        _proxy(upstream.port), retry=1, chain_enabled=False,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/single HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")
        assert upstream.received[0].startswith(b"GET http://example.com/single HTTP/1.1")
        # 单级模式只需要选择一个代理
        assert gateway.proxy_handler.get.call_count == 1
    finally:
        await _closeGateway(server)
        await upstream.close()


async def _test_single_level_connect_not_regressed():
    """chain 关闭时保持原有单级 CONNECT 隧道行为"""
    target = await FakeTargetServer("echo").start()
    upstream = await FakeHttpProxy().start()
    gateway, server, gateway_port = await _startGateway(
        _proxy(upstream.port, auth="up:pass"),
        retry=1, chain_enabled=False,
    )
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", gateway_port)
        try:
            connect_target = "127.0.0.1:%d" % target.port
            writer.write(
                ("CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (
                    connect_target, connect_target)).encode()
            )
            await writer.drain()
            response_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"),
                                                   timeout=3)
            assert b"200" in response_head
            assert upstream.connects == [connect_target]
            assert encodeBasicAuth("up:pass").encode("iso-8859-1") in upstream.received[0]

            writer.write(b"ping")
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(4), timeout=3) == b"ping"
        finally:
            writer.close()
    finally:
        await _closeGateway(server)
        await upstream.close()
        await target.close()


async def _test_single_level_strip_headers():
    """单级转发同样剥离匿名化请求头"""
    upstream = await FakeHttpProxy().start()
    gateway, server, gateway_port = await _startGateway(
        _proxy(upstream.port), retry=1, chain_enabled=False,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/strip HTTP/1.1\r\n"
            b"Host: example.com\r\n"
            b"X-Forwarded-For: 1.2.3.4\r\n"
            b"X-Real-IP: 5.6.7.8\r\n"
            b"Via: 1.1 someone\r\n"
            b"User-Agent: unit-test\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        request = _lower(upstream.received[0])
        assert b"x-forwarded-for" not in request
        assert b"x-real-ip" not in request
        assert b"via:" not in request
        assert b"user-agent: unit-test" in request
        assert b"host: example.com" in request
    finally:
        await _closeGateway(server)
        await upstream.close()


async def _test_chain_strip_headers():
    """链式转发的链尾请求同样剥离匿名化请求头"""
    hop1 = await FakeHttpProxy().start()
    hop2 = await FakeHttpProxy().start()
    gateway, server, gateway_port = await _startGateway(
        [_proxy(hop1.port), _proxy(hop2.port)],
        retry=1, chain_max=2,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/chain-strip HTTP/1.1\r\n"
            b"Host: example.com\r\n"
            b"x-forwarded-for: 1.2.3.4\r\n"
            b"Via: 1.1 someone\r\n"
            b"Forwarded: for=1.2.3.4\r\n"
            b"User-Agent: unit-test\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        request = _lower(hop2.received[0])
        assert b"x-forwarded-for" not in request
        assert b"via:" not in request
        assert b"forwarded:" not in request
        assert b"user-agent: unit-test" in request
    finally:
        await _closeGateway(server)
        await hop1.close()
        await hop2.close()


async def _test_chain_all_failed_returns_bad_gateway():
    """所有链都不可用时返回 502"""
    bad1 = "127.0.0.1:%d" % _closedPort()
    bad2 = "127.0.0.1:%d" % _closedPort()
    gateway, server, gateway_port = await _startGateway(
        [Proxy(bad1), Proxy(bad2)], retry=1, chain_max=2,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/fail HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 502")
        assert b"Bad Gateway" in response
        assert gateway.proxy_handler.get.call_count == 2
    finally:
        await _closeGateway(server)


async def _test_https_upstream_http_forward():
    """单级 protocol="https"（TLS 加密代理）转发普通 HTTP 请求"""
    upstream = await FakeHttpProxy(tls=True).start()
    gateway, server, gateway_port = await _startGateway(
        Proxy("127.0.0.1:%d" % upstream.port, protocol="https"),
        retry=1, chain_enabled=False,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/tls HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")
        assert upstream.received[0].startswith(b"GET http://example.com/tls HTTP/1.1")
        assert gateway.proxy_handler.get.call_count == 1
    finally:
        await _closeGateway(server)
        await upstream.close()


async def _test_https_upstream_connect_tunnel():
    """单级 protocol="https" 上游建立 CONNECT 隧道"""
    target = await FakeTargetServer("echo").start()
    upstream = await FakeHttpProxy(tls=True).start()
    gateway, server, gateway_port = await _startGateway(
        Proxy("127.0.0.1:%d" % upstream.port, protocol="https"),
        retry=1, chain_enabled=False,
    )
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", gateway_port)
        try:
            connect_target = "127.0.0.1:%d" % target.port
            writer.write(
                ("CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (
                    connect_target, connect_target)).encode()
            )
            await writer.drain()

            response_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"),
                                                   timeout=3)
            assert b"200" in response_head
            assert upstream.connects == [connect_target]

            writer.write(b"ping")
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(4), timeout=3) == b"ping"
        finally:
            writer.close()
    finally:
        await _closeGateway(server)
        await upstream.close()
        await target.close()


async def _test_chain_https_first_hop_tunnel():
    """多级链首跳为 protocol="https" 代理时仍能逐级建立隧道"""
    target = await FakeTargetServer("echo").start()
    hop1 = await FakeHttpProxy(tls=True).start()
    hop2 = await FakeHttpProxy().start()
    gateway, server, gateway_port = await _startGateway(
        [Proxy("127.0.0.1:%d" % hop1.port, protocol="https", https=True),
         _proxy(hop2.port)],
        retry=1, chain_max=2,
    )
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", gateway_port)
        try:
            connect_target = "127.0.0.1:%d" % target.port
            writer.write(
                ("CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (
                    connect_target, connect_target)).encode()
            )
            await writer.drain()

            response_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"),
                                                   timeout=3)
            assert response_head == CONNECT_ESTABLISHED_HEAD
            # TLS 首跳收到通往第二跳的 CONNECT，第二跳收到通往目标的 CONNECT
            assert hop1.connects == ["127.0.0.1:%d" % hop2.port]
            assert hop2.connects == [connect_target]

            writer.write(b"ping")
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(4), timeout=3) == b"ping"
        finally:
            writer.close()
    finally:
        await _closeGateway(server)
        await hop1.close()
        await hop2.close()
        await target.close()


# -------------------------------------------------
# 同步测试入口
# -------------------------------------------------

def test_connect_chain_http_http():
    asyncio.run(_test_connect_chain_http_http())


def test_http_chain_http_http_forward():
    asyncio.run(_test_http_chain_http_http_forward())


def test_http_chain_socks5_to_http():
    asyncio.run(_test_http_chain_socks5_to_http())


def test_http_chain_http_to_socks5():
    asyncio.run(_test_http_chain_http_to_socks5())


def test_http_chain_socks5_to_socks5():
    asyncio.run(_test_http_chain_socks5_to_socks5())


def test_chain_failure_retries_next_chain():
    asyncio.run(_test_chain_failure_retries_next_chain())


def test_chain_failure_falls_back_to_single_hop():
    asyncio.run(_test_chain_failure_falls_back_to_single_hop())


def test_chain_waf_retry_reselects_chain():
    asyncio.run(_test_chain_waf_retry_reselects_chain())


def test_single_level_forward_not_regressed():
    asyncio.run(_test_single_level_forward_not_regressed())


def test_single_level_connect_not_regressed():
    asyncio.run(_test_single_level_connect_not_regressed())


def test_single_level_strip_headers():
    asyncio.run(_test_single_level_strip_headers())


def test_chain_strip_headers():
    asyncio.run(_test_chain_strip_headers())


def test_chain_all_failed_returns_bad_gateway():
    asyncio.run(_test_chain_all_failed_returns_bad_gateway())


def test_https_upstream_http_forward():
    asyncio.run(_test_https_upstream_http_forward())


def test_https_upstream_connect_tunnel():
    asyncio.run(_test_https_upstream_connect_tunnel())


def test_chain_https_first_hop_tunnel():
    asyncio.run(_test_chain_https_first_hop_tunnel())
