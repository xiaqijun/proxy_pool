# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_gateway_socks.py
   Description :   代理网关 SOCKS4/SOCKS5 上游转发测试（本地假 SOCKS/目标服务）
   Author :        JHao
   date：          2026/11/06
-------------------------------------------------
   Change Activity:
                    2026/11/06:
-------------------------------------------------
"""
__author__ = 'JHao'

import asyncio
import contextlib
import ipaddress
import socket
import struct
from unittest.mock import MagicMock, patch

from helper.proxy import Proxy
from gateway.proxyGateway import ProxyGateway

BUFFER_SIZE = 64 * 1024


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


def _closedPort():
    """获取一个当前没有监听的本地端口"""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
    finally:
        probe.close()


class FakeTargetServer(object):
    """假目标服务：echo 模式回显数据，http 模式返回固定响应"""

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


class FakeSocks5Server(object):
    """假 SOCKS5 服务：方法协商、RFC1929 认证、CONNECT 后双向转发"""

    def __init__(self, username=None, password=None, fallback=None):
        self.username = username
        self.password = password
        # 域名目标时连接的地址，模拟上游代理自己解析域名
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


class FakeSocks4Server(object):
    """假 SOCKS4/SOCKS4a 服务：CONNECT 后双向转发"""

    def __init__(self, fallback=None):
        self.fallback = fallback
        self.server = None
        self.port = None
        self.requests = []
        self.userids = []

    async def start(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def handle(self, reader, writer):
        target_writer = None
        try:
            version, cmd = await reader.readexactly(2)
            if version != 4:
                return
            port = struct.unpack("!H", await reader.readexactly(2))[0]
            raw_ip = await reader.readexactly(4)
            userid = (await self._readUntilNull(reader)).decode("iso-8859-1")
            self.userids.append(userid)

            host = ".".join(str(byte) for byte in raw_ip)
            if raw_ip[:3] == b"\x00\x00\x00" and raw_ip[3] != 0:
                # SOCKS4a：DSTIP 为 0.0.0.x，域名追加在 USERID 之后
                host = (await self._readUntilNull(reader)).decode("idna")
            self.requests.append((cmd, host, port))

            connect_host, connect_port = host, port
            if not _isIp(host):
                if self.fallback is None:
                    writer.write(b"\x00\x5b" + b"\x00" * 6)
                    await writer.drain()
                    return
                connect_host, connect_port = self.fallback

            try:
                target_reader, target_writer = await asyncio.wait_for(
                    asyncio.open_connection(connect_host, connect_port), timeout=2
                )
            except OSError:
                writer.write(b"\x00\x5b" + b"\x00" * 6)
                await writer.drain()
                return

            writer.write(b"\x00\x5a" + b"\x00" * 6)
            await writer.drain()
            await _relay(reader, writer, target_reader, target_writer)
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            pass
        finally:
            if target_writer is not None:
                target_writer.close()
            writer.close()

    @staticmethod
    async def _readUntilNull(reader):
        chunks = bytearray()
        while True:
            byte = await reader.readexactly(1)
            if byte == b"\x00":
                return bytes(chunks)
            chunks.extend(byte)

    async def close(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()


async def _start_gateway(proxies, retry=1, waf_enabled=False):
    """启动被测网关，proxies 为单个 Proxy 或 Proxy 列表"""
    with patch("gateway.proxyGateway.ProxyHandler"):
        gateway = ProxyGateway(
            host="127.0.0.1",
            port=0,
            strategy="random",
            auth="",
            retry=retry,
            connect_timeout=2,
            header_timeout=2,
            monitor=False,
        )
    gateway.waf_enabled = waf_enabled
    if not waf_enabled:
        gateway.waf_detector = None

    gateway.proxy_handler = MagicMock()
    if isinstance(proxies, list):
        gateway.proxy_handler.get.side_effect = list(proxies)
    else:
        gateway.proxy_handler.get.return_value = proxies

    server = await asyncio.start_server(gateway.handleClient, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return gateway, server, port


async def _close_gateway(server):
    server.close()
    await server.wait_closed()


async def _roundtrip(gateway_port, request):
    reader, writer = await asyncio.open_connection("127.0.0.1", gateway_port)
    try:
        writer.write(request)
        await writer.drain()
        return await asyncio.wait_for(reader.read(), timeout=3)
    finally:
        writer.close()


async def _test_socks5_connect_tunnel():
    target = await FakeTargetServer("echo").start()
    socks = await FakeSocks5Server().start()
    gateway, server, gateway_port = await _start_gateway(
        Proxy("127.0.0.1:%d" % socks.port, protocol="socks5")
    )
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", gateway_port)
        writer.write(
            b"CONNECT 127.0.0.1:" + str(target.port).encode()
            + b" HTTP/1.1\r\nHost: 127.0.0.1:" + str(target.port).encode() + b"\r\n\r\n"
        )
        await writer.drain()

        response_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=3)
        assert response_head == b"HTTP/1.1 200 Connection Established\r\n\r\n"
        assert socks.requests == [(1, "127.0.0.1", target.port)]

        writer.write(b"ping")
        await writer.drain()
        assert await asyncio.wait_for(reader.readexactly(4), timeout=3) == b"ping"
        writer.close()
    finally:
        await _close_gateway(server)
        await socks.close()
        await target.close()


async def _test_socks5_http_forward_origin_form():
    target = await FakeTargetServer("http").start()
    socks = await FakeSocks5Server(fallback=("127.0.0.1", target.port)).start()
    gateway, server, gateway_port = await _start_gateway(
        Proxy("127.0.0.1:%d" % socks.port, protocol="socks5"),
        waf_enabled=True,
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/hello?x=1 HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")
        # 域名目标走 SOCKS5 域名地址，由上游解析
        assert socks.requests == [(1, "example.com", 80)]
        request = target.received[0]
        assert request.startswith(b"GET /hello?x=1 HTTP/1.1")
        assert b"Host: example.com" in request
        assert b"Connection: close" in request
        assert b"GET http://example.com" not in request
    finally:
        await _close_gateway(server)
        await socks.close()
        await target.close()


async def _test_socks5_http_adds_host_header():
    target = await FakeTargetServer("http").start()
    socks = await FakeSocks5Server(fallback=("127.0.0.1", target.port)).start()
    gateway, server, gateway_port = await _start_gateway(
        Proxy("127.0.0.1:%d" % socks.port, protocol="socks5")
    )
    try:
        response = await _roundtrip(
            gateway_port, b"GET http://example.com:8080/path HTTP/1.1\r\n\r\n"
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert socks.requests == [(1, "example.com", 8080)]
        request = target.received[0]
        assert request.startswith(b"GET /path HTTP/1.1")
        assert b"Host: example.com:8080" in request
    finally:
        await _close_gateway(server)
        await socks.close()
        await target.close()


async def _test_socks4a_http_forward():
    target = await FakeTargetServer("http").start()
    socks = await FakeSocks4Server(fallback=("127.0.0.1", target.port)).start()
    gateway, server, gateway_port = await _start_gateway(
        Proxy("127.0.0.1:%d" % socks.port, protocol="socks4")
    )
    try:
        response = await _roundtrip(
            gateway_port,
            b"GET http://example.com/socks4 HTTP/1.1\r\nHost: example.com\r\n\r\n",
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")
        # SOCKS4a：域名目标 + 空 USERID
        assert socks.requests == [(1, "example.com", 80)]
        assert socks.userids == [""]
        request = target.received[0]
        assert request.startswith(b"GET /socks4 HTTP/1.1")
        assert b"Host: example.com" in request
    finally:
        await _close_gateway(server)
        await socks.close()
        await target.close()


async def _test_socks5_auth_success():
    target = await FakeTargetServer("http").start()
    socks = await FakeSocks5Server(
        username="upuser", password="uppass", fallback=("127.0.0.1", target.port)
    ).start()
    gateway, server, gateway_port = await _start_gateway(
        Proxy("upuser:uppass@127.0.0.1:%d" % socks.port, protocol="socks5")
    )
    try:
        response = await _roundtrip(
            gateway_port, b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n\r\n"
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")
        assert socks.auth_attempts == [("upuser", "uppass")]
        assert socks.methods[0] == [0, 2]
        assert target.received
    finally:
        await _close_gateway(server)
        await socks.close()
        await target.close()


async def _test_socks5_auth_failure():
    socks = await FakeSocks5Server(username="upuser", password="uppass").start()
    gateway, server, gateway_port = await _start_gateway(
        Proxy("upuser:wrong@127.0.0.1:%d" % socks.port, protocol="socks5")
    )
    try:
        response = await _roundtrip(
            gateway_port, b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n\r\n"
        )
        assert response.startswith(b"HTTP/1.1 502")
        assert b"Bad Gateway" in response
        assert socks.auth_attempts == [("upuser", "wrong")]
        assert socks.requests == []
    finally:
        await _close_gateway(server)
        await socks.close()


async def _test_socks_failure_retries_next_proxy():
    http_proxy = await FakeTargetServer("http").start()
    gateway, server, gateway_port = await _start_gateway(
        [
            Proxy("127.0.0.1:%d" % _closedPort(), protocol="socks5"),
            Proxy("127.0.0.1:%d" % http_proxy.port),
        ],
        retry=2,
    )
    try:
        response = await _roundtrip(
            gateway_port, b"GET http://example.com/retry HTTP/1.1\r\nHost: example.com\r\n\r\n"
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")
        # 第二个代理是 HTTP 上游，仍使用绝对 URI 转发
        assert http_proxy.received
        assert http_proxy.received[0].startswith(b"GET http://example.com/retry HTTP/1.1")
    finally:
        await _close_gateway(server)
        await http_proxy.close()


async def _test_http_protocol_unchanged():
    upstream = await FakeTargetServer("http").start()
    gateway, server, gateway_port = await _start_gateway(
        Proxy("127.0.0.1:%d" % upstream.port)
    )
    try:
        response = await _roundtrip(
            gateway_port, b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n\r\n"
        )
        assert response.startswith(b"HTTP/1.1 200 OK")
        assert response.endswith(b"ok")
        request = upstream.received[0]
        assert request.startswith(b"GET http://example.com/ HTTP/1.1")
        assert b"Host: example.com" in request
    finally:
        await _close_gateway(server)
        await upstream.close()


def test_socks5_connect_tunnel():
    asyncio.run(_test_socks5_connect_tunnel())


def test_socks5_http_forward_origin_form():
    asyncio.run(_test_socks5_http_forward_origin_form())


def test_socks5_http_adds_host_header():
    asyncio.run(_test_socks5_http_adds_host_header())


def test_socks4a_http_forward():
    asyncio.run(_test_socks4a_http_forward())


def test_socks5_auth_success():
    asyncio.run(_test_socks5_auth_success())


def test_socks5_auth_failure():
    asyncio.run(_test_socks5_auth_failure())


def test_socks_failure_retries_next_proxy():
    asyncio.run(_test_socks_failure_retries_next_proxy())


def test_http_protocol_unchanged():
    asyncio.run(_test_http_protocol_unchanged())
