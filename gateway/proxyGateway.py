# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     proxyGateway.py
   Description :   稳定代理池网关，按策略自动更换上游代理
   Author :        JHao
   date：          2026/10/26
-------------------------------------------------
   Change Activity:
                   2026/10/26: 支持 HTTP 转发、HTTPS CONNECT 隧道及多种代理更换方式
                    2026/11/06: 支持 SOCKS4/SOCKS5 上游代理（含 SOCKS5 用户名密码认证）
                    2026/12/11: 支持多级代理链、匿名化请求头剥离及 TLS 加密的 HTTPS 上游代理
-------------------------------------------------
"""
__author__ = 'JHao'

import asyncio
import base64
import contextlib
import ipaddress
import json
import random
import ssl
import struct
import threading
import time
from contextvars import ContextVar
from urllib.parse import urlsplit

from handler.configHandler import ConfigHandler
from handler.logHandler import LogHandler
from handler.proxyHandler import ProxyHandler
from monitor.monitorStore import MonitorStore
from helper.address import isLocalProxyAddress
from helper.strategy import (
    STRATEGY_ALIASES,
    UnknownStrategyError,
    normalizeStrategy,
)
from helper.waf import NO_WAF, WafDetector, buildWafRules

CRLF = "\r\n"
BUFFER_SIZE = 64 * 1024
MAX_HEADER_SIZE = 64 * 1024

# 单次请求的总时限（由 X-ProxyPool-Timeout 请求头触发；只作用于本次连接）
_REQUEST_DEADLINE = ContextVar("proxy_gateway_deadline", default=None)
_REQUEST_BUDGET = ContextVar("proxy_gateway_budget", default=None)
_REQUEST_STATE = ContextVar("proxy_gateway_state", default=None)
INTERNAL_TIMEOUT_HEADER = "x-proxypool-timeout"
# 上游代理自身返回的这些状态通常表示代理异常，换一条线路重试而不是直接透传给客户端
UPSTREAM_BAD_STATUSES = frozenset((407, 502, 503, 504))

CONNECT_ESTABLISHED_HEAD = b"HTTP/1.1 200 Connection Established\r\n\r\n"

SOCKS_VERSION_4 = 4
SOCKS_VERSION_5 = 5

SOCKS4_CMD_CONNECT = 0x01
SOCKS4_REPLY_GRANTED = 0x5A

SOCKS5_CMD_CONNECT = 0x01
SOCKS5_ATYP_IPV4 = 0x01
SOCKS5_ATYP_DOMAIN = 0x03
SOCKS5_ATYP_IPV6 = 0x04
SOCKS5_METHOD_NO_AUTH = 0x00
SOCKS5_METHOD_USER_PASSWORD = 0x02
SOCKS5_METHOD_NO_ACCEPTABLE = 0xFF
SOCKS5_AUTH_VERSION = 0x01
SOCKS5_AUTH_SUCCESS = 0x00

# 上游代理协议别名，helper.proxy 会归一化为 socks4/socks5，这里同时兼容原始写法
SOCKS4_PROTOCOLS = ("socks4", "socks4a")
SOCKS5_PROTOCOLS = ("socks5", "socks5h")

# 机场节点来源标记（代理池中机场节点 source 形如 airport/<节点名>）
AIRPORT_SOURCE = "airport"

HTTP_REASONS = {
    200: "OK",
    400: "Bad Request",
    407: "Proxy Authentication Required",
    408: "Request Timeout",
    502: "Bad Gateway",
    504: "Gateway Timeout",
}


class RequestBodyError(Exception):
    """客户端请求体读取失败，无法安全重试"""
    pass


class SocksHandshakeError(Exception):
    """SOCKS 上游握手/连接目标失败"""
    pass


class ProxyChainError(Exception):
    """多级代理链建链失败"""
    pass


def parseProxyAddress(proxy):
    """
    将上游代理地址拆分为 (host, port, auth)

    Args:
        proxy: [username:password@]host:port
    Returns:
        (host, port, auth)
    """
    if not proxy or not str(proxy).strip():
        raise ValueError("empty proxy address")

    proxy = str(proxy).strip()
    auth = None
    host_port = proxy

    if "@" in proxy:
        auth, host_port = proxy.rsplit("@", 1)
        auth = auth or None
        if not host_port:
            raise ValueError("invalid proxy address: %s" % proxy)

    if host_port.startswith("["):
        end = host_port.find("]")
        if end == -1:
            raise ValueError("invalid proxy address: %s" % proxy)
        host = host_port[1:end]
        rest = host_port[end + 1:]
        if not rest.startswith(":"):
            raise ValueError("invalid proxy address: %s" % proxy)
        port_text = rest[1:]
    else:
        host, sep, port_text = host_port.rpartition(":")
        if not sep or not host:
            raise ValueError("invalid proxy address: %s" % proxy)

    if not host:
        raise ValueError("invalid proxy address: %s" % proxy)

    try:
        port = int(port_text)
    except (TypeError, ValueError):
        raise ValueError("invalid proxy port: %s" % proxy)

    if not 0 < port < 65536:
        raise ValueError("invalid proxy port: %s" % proxy)

    return host, port, auth


def splitHeader(raw):
    """
    解析 HTTP 请求/响应头

    Args:
        raw: 包含结束空行的原始头部字节
    Returns:
        (start_line, headers)，headers 为 (name, value) 列表
    """
    text = raw.decode("iso-8859-1", errors="replace")
    head, _, _ = text.partition("\r\n\r\n")
    lines = head.split("\r\n")
    if not lines or not lines[0]:
        raise ValueError("empty http header")

    start_line = lines[0]
    headers = []
    for line in lines[1:]:
        if not line:
            continue
        name, sep, value = line.partition(":")
        if not sep:
            continue
        headers.append((name.strip(), value.strip()))
    return start_line, headers


def getHeader(headers, name):
    """读取头部，大小写不敏感"""
    lower_name = name.lower()
    for key, value in headers:
        if key.lower() == lower_name:
            return value
    return None


def removeHeader(headers, name):
    """删除头部，返回新列表"""
    lower_name = name.lower()
    return [(key, value) for key, value in headers if key.lower() != lower_name]


def setHeader(headers, name, value):
    """设置头部，覆盖同名头"""
    headers = removeHeader(headers, name)
    headers.append((name, value))
    return headers


def maskProxy(proxy):
    """隐藏上游代理认证信息，避免日志泄漏账号密码"""
    if proxy and "@" in str(proxy):
        return "***@" + str(proxy).rsplit("@", 1)[1]
    return str(proxy)


def chainLabel(chain):
    """生成多级代理链的日志/指标标签，如 a:1 > b:2，并隐藏认证信息"""
    return " > ".join(maskProxy(hop.proxy) for hop in (chain or []))


def proxyProtocol(proxy):
    """读取上游代理协议，缺省按 http 处理"""
    protocol = getattr(proxy, "protocol", None)
    if not protocol:
        return "http"
    return str(protocol).strip().lower()


def socksVersion(proxy):
    """返回 SOCKS 版本号，非 SOCKS 上游返回 0"""
    protocol = proxyProtocol(proxy)
    if protocol in SOCKS4_PROTOCOLS:
        return SOCKS_VERSION_4
    if protocol in SOCKS5_PROTOCOLS:
        return SOCKS_VERSION_5
    return 0


def splitSocksAuth(auth):
    """
    将上游代理认证信息拆为 SOCKS5 用户名/密码字节串

    Returns:
        (username, password) bytes 二元组；无认证返回 None
    """
    if not auth:
        return None
    username, _, password = str(auth).partition(":")
    if not username:
        return None
    username_bytes = username.encode("utf-8")
    password_bytes = password.encode("utf-8")
    if len(username_bytes) > 255 or len(password_bytes) > 255:
        raise SocksHandshakeError("socks5 credentials too long")
    return username_bytes, password_bytes


def encodeHostBytes(host):
    """将目标域名编码为字节串，IDNA 失败时回退 UTF-8"""
    try:
        return host.encode("idna")
    except UnicodeError:
        return host.encode("utf-8")


def encodeSocks5Address(host):
    """构造 SOCKS5 目标地址字段（ATYP + ADDR），域名由上游解析"""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if ip.version == 4:
            return bytes((SOCKS5_ATYP_IPV4,)) + ip.packed
        return bytes((SOCKS5_ATYP_IPV6,)) + ip.packed

    host_bytes = encodeHostBytes(host)
    if not host_bytes or len(host_bytes) > 255:
        raise SocksHandshakeError("invalid socks5 target host: %s" % host)
    return bytes((SOCKS5_ATYP_DOMAIN, len(host_bytes))) + host_bytes


def encodeSocks4Target(host):
    """
    构造 SOCKS4/SOCKS4a 目标地址字段

    Returns:
        (dstip, hostname)：IP 目标时 hostname 为空，域名目标走 SOCKS4a 追加
    """
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if ip.version != 4:
            raise SocksHandshakeError("socks4 does not support IPv6 target: %s" % host)
        return ip.packed, b""

    host_bytes = encodeHostBytes(host)
    if not host_bytes or len(host_bytes) > 255:
        raise SocksHandshakeError("invalid socks4 target host: %s" % host)
    # SOCKS4a: DSTIP 取 0.0.0.x (x != 0)，域名追加在 USERID 之后
    return b"\x00\x00\x00\x01", host_bytes


async def socks5Handshake(reader, writer, host, port, auth=None):
    """
    与 SOCKS5 上游完成方法协商 + 可选 RFC1929 认证 + CONNECT 目标

    Args:
        reader/writer: 已连接上游代理的读写流
        host/port: 目标地址
        auth: [username:password]
    """
    credentials = splitSocksAuth(auth)

    methods = [SOCKS5_METHOD_NO_AUTH]
    if credentials is not None:
        methods.append(SOCKS5_METHOD_USER_PASSWORD)

    writer.write(bytes((SOCKS_VERSION_5, len(methods))) + bytes(methods))
    await writer.drain()

    reply = await reader.readexactly(2)
    if reply[0] != SOCKS_VERSION_5:
        raise SocksHandshakeError("invalid socks5 version: %s" % reply[0])

    method = reply[1]
    if method == SOCKS5_METHOD_NO_ACCEPTABLE:
        raise SocksHandshakeError("socks5 proxy rejected all auth methods")
    if method == SOCKS5_METHOD_USER_PASSWORD:
        if credentials is None:
            raise SocksHandshakeError("socks5 proxy requires username/password")
        username, password = credentials
        writer.write(
            bytes((SOCKS5_AUTH_VERSION, len(username))) + username
            + bytes((len(password),)) + password
        )
        await writer.drain()
        reply = await reader.readexactly(2)
        if reply[0] != SOCKS5_AUTH_VERSION or reply[1] != SOCKS5_AUTH_SUCCESS:
            raise SocksHandshakeError("socks5 authentication failed")
    elif method != SOCKS5_METHOD_NO_AUTH:
        raise SocksHandshakeError("unsupported socks5 auth method: %s" % method)

    writer.write(
        bytes((SOCKS_VERSION_5, SOCKS5_CMD_CONNECT, 0x00))
        + encodeSocks5Address(host)
        + struct.pack("!H", port)
    )
    await writer.drain()

    reply = await reader.readexactly(4)
    if reply[0] != SOCKS_VERSION_5:
        raise SocksHandshakeError("invalid socks5 reply version: %s" % reply[0])
    if reply[1] != 0x00:
        raise SocksHandshakeError("socks5 connect failed, reply=%s" % reply[1])

    atyp = reply[3]
    if atyp == SOCKS5_ATYP_IPV4:
        await reader.readexactly(4)
    elif atyp == SOCKS5_ATYP_IPV6:
        await reader.readexactly(16)
    elif atyp == SOCKS5_ATYP_DOMAIN:
        length = (await reader.readexactly(1))[0]
        await reader.readexactly(length)
    else:
        raise SocksHandshakeError("invalid socks5 address type: %s" % atyp)
    await reader.readexactly(2)


async def socks4Handshake(reader, writer, host, port):
    """与 SOCKS4/SOCKS4a 上游完成 CONNECT 握手，userid 留空"""
    dstip, hostname = encodeSocks4Target(host)
    writer.write(
        bytes((SOCKS_VERSION_4, SOCKS4_CMD_CONNECT))
        + struct.pack("!H", port)
        + dstip
        + b"\x00"          # USERID 为空
        + hostname
        + (b"\x00" if hostname else b"")
    )
    await writer.drain()

    reply = await reader.readexactly(8)
    if reply[0] not in (0x00, SOCKS_VERSION_4):
        raise SocksHandshakeError("invalid socks4 reply version: %s" % reply[0])
    if reply[1] != SOCKS4_REPLY_GRANTED:
        raise SocksHandshakeError("socks4 connect failed, reply=%s" % reply[1])


def parseTargetAddress(target, default_port=443):
    """解析 CONNECT 目标 host:port，返回 (host, port)"""
    target = str(target or "").strip()
    if not target:
        raise ValueError("empty target address")

    if target.startswith("["):
        end = target.find("]")
        if end == -1:
            raise ValueError("invalid target address: %s" % target)
        host = target[1:end]
        rest = target[end + 1:]
        if not rest:
            port = default_port
        elif rest.startswith(":"):
            try:
                port = int(rest[1:])
            except (TypeError, ValueError):
                raise ValueError("invalid target address: %s" % target)
        else:
            raise ValueError("invalid target address: %s" % target)
    else:
        host, sep, port_text = target.rpartition(":")
        if not sep:
            host, port = target, default_port
        else:
            try:
                port = int(port_text)
            except (TypeError, ValueError):
                raise ValueError("invalid target address: %s" % target)

    if not host or not 0 < port < 65536:
        raise ValueError("invalid target address: %s" % target)
    return host, port


def parseHttpTarget(target):
    """
    解析普通 HTTP 请求的绝对 URI 目标

    Returns:
        (host, port, origin_form, default_port)
    """
    parts = urlsplit(str(target or ""))
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError("unsupported target scheme: %s" % target)

    host = parts.hostname
    if not host:
        raise ValueError("missing target host: %s" % target)

    try:
        port = parts.port
    except ValueError:
        raise ValueError("invalid target port: %s" % target)

    default_port = 443 if scheme == "https" else 80
    if port is None:
        port = default_port
    if not 0 < port < 65536:
        raise ValueError("invalid target port: %s" % target)

    origin_form = parts.path or "/"
    if parts.query:
        origin_form += "?" + parts.query
    return host, port, origin_form, default_port


def formatHostHeader(host, port, default_port=80):
    """按 host/port 生成 Host 头，IPv6 加方括号，缺省端口省略"""
    if ":" in host:
        host = "[%s]" % host
    if port == default_port:
        return host
    return "%s:%d" % (host, port)


def formatConnectTarget(host, port):
    """拼接 CONNECT/SOCKS 目标地址 host:port，IPv6 加方括号"""
    if ":" in host:
        host = "[%s]" % host
    return "%s:%d" % (host, port)


def createProxySslContext():
    """
    为 TLS 加密的 HTTP 代理（protocol="https"）创建 SSL 上下文

    免费代理通常是自签证书，因此关闭主机名校验与证书校验。
    """
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def encodeBasicAuth(auth):
    """username:password -> Basic xxx"""
    token = base64.b64encode(str(auth).encode("utf-8")).decode("ascii")
    return "Basic " + token


def parseBasicAuth(value):
    """Basic xxx -> (username, password)"""
    if not value:
        return None
    scheme, sep, token = value.partition(" ")
    if not sep or scheme.lower() != "basic":
        return None
    try:
        decoded = base64.b64decode(token.strip()).decode("utf-8")
    except Exception:
        return None
    username, sep, password = decoded.partition(":")
    if not sep:
        return None
    return username, password


def resolveStrategyFromHeaders(headers, default):
    """
    从 Proxy-Authorization 用户名中解析策略，便于同一个网关地址切换更换方式。

    例如：
        http://round_robin:password@127.0.0.1:5011
        http://weighted:password@127.0.0.1:5011
    """
    auth = parseBasicAuth(getHeader(headers, "Proxy-Authorization"))
    if auth:
        username = auth[0].strip().lower()
        if username in STRATEGY_ALIASES:
            try:
                return normalizeStrategy(username)
            except UnknownStrategyError:
                pass
    return default


def defaultStripHeaders():
    """读取配置中需要剥离的匿名化请求头列表"""
    return list(ConfigHandler().gatewayStripHeaders or [])


def buildHttpRequestHead(method, target, version, headers, auth=None, strip_headers=None):
    """
    构造转发给上游代理的 HTTP 请求头

    Args:
        auth: 上游代理认证信息，None 表示不认证
        strip_headers: 需要剥离的匿名化请求头；None 时读取 GATEWAY_STRIP_HEADERS
    """
    headers = removeHeader(headers, "Proxy-Authorization")
    headers = removeHeader(headers, "Proxy-Connection")
    # 匿名化：剥离可能暴露客户端真实地址的请求头（大小写不敏感）
    if strip_headers is None:
        strip_headers = defaultStripHeaders()
    for name in strip_headers or []:
        name = str(name or "").strip()
        if name:
            headers = removeHeader(headers, name)
    headers = setHeader(headers, "Connection", "close")
    if auth:
        headers = setHeader(headers, "Proxy-Authorization", encodeBasicAuth(auth))

    lines = ["%s %s %s" % (method, target, version)]
    lines.extend("%s: %s" % (key, value) for key, value in headers)
    lines.append("")
    lines.append("")
    return CRLF.join(lines).encode("iso-8859-1", errors="replace")


def buildConnectHead(target, auth=None):
    """构造 CONNECT 请求头"""
    headers = [("Host", target), ("Proxy-Connection", "keep-alive")]
    if auth:
        headers.append(("Proxy-Authorization", encodeBasicAuth(auth)))

    lines = ["CONNECT %s HTTP/1.1" % target]
    lines.extend("%s: %s" % (key, value) for key, value in headers)
    lines.append("")
    lines.append("")
    return CRLF.join(lines).encode("iso-8859-1", errors="replace")


class RequestHead(object):
    """客户端请求头"""

    def __init__(self, raw):
        start_line, headers = splitHeader(raw)
        parts = start_line.split(" ", 2)
        if len(parts) != 3:
            raise ValueError("invalid request line: %s" % start_line)

        self.method, self.target, self.version = parts
        if not self.method or not self.target or not self.version.upper().startswith("HTTP/"):
            raise ValueError("invalid request line: %s" % start_line)
        self.headers = headers
        self.raw = raw

    def getHeader(self, name):
        return getHeader(self.headers, name)


def parseStatusLine(status_line):
    """解析 HTTP 状态行，返回状态码"""
    parts = status_line.split(" ", 2)
    if len(parts) < 2 or not parts[1].isdigit():
        raise ValueError("invalid status line: %s" % status_line)
    return int(parts[1])


def addWafHeaders(response_head, waf_result):
    """在 WAF 响应头中追加检测结果，便于调用方识别"""
    start_line, headers = splitHeader(response_head)
    headers = removeHeader(headers, "X-ProxyPool-WAF")
    headers = removeHeader(headers, "X-ProxyPool-WAF-Score")
    headers.append(("X-ProxyPool-WAF", waf_result.rule))
    headers.append(("X-ProxyPool-WAF-Score", str(waf_result.score)))

    lines = [start_line]
    lines.extend("%s: %s" % (key, value) for key, value in headers)
    lines.append("")
    lines.append("")
    return CRLF.join(lines).encode("iso-8859-1", errors="replace")


class ProxyGateway(object):
    """
    稳定代理池网关

    客户端将 host:port 配置为 HTTP 代理，网关为每个请求按策略选择上游代理：
        - 普通 HTTP 请求：转发绝对 URI 到上游代理；
        - HTTPS 请求：通过 CONNECT 建立隧道；
        - 上游协议支持 http/https（TLS 加密代理）/socks4/socks5；
        - 开启 GATEWAY_CHAIN_ENABLED 后可串联多级代理。
    """

    def __init__(self, host=None, port=None, strategy=None, auth=None, retry=None,
                 connect_timeout=None, header_timeout=None, monitor=None):
        self.conf = ConfigHandler()
        self.host = host if host is not None else self.conf.gatewayHost
        self.port = int(port if port is not None else self.conf.gatewayPort)
        self.strategy = normalizeStrategy(strategy or self.conf.gatewayStrategy)
        self.auth = auth if auth is not None else self.conf.gatewayAuth
        self.retry = max(int(retry if retry is not None else self.conf.gatewayRetry), 1)
        self.connect_timeout = float(
            connect_timeout if connect_timeout is not None else self.conf.gatewayConnectTimeout
        )
        self.header_timeout = float(
            header_timeout if header_timeout is not None else self.conf.gatewayHeaderTimeout
        )
        # 自动纠错：运行时代理健康表（连续失败 → 熔断冷却 → 到期探测恢复）
        self.auto_correct_enabled = bool(self.conf.gatewayAutoCorrect)
        self.health_failure_threshold = max(int(self.conf.gatewayHealthFailureThreshold), 1)
        self.health_cooldown = max(float(self.conf.gatewayHealthCooldown), 0.0)
        self.health_max_cooldown = max(
            float(self.conf.gatewayHealthMaxCooldown), self.health_cooldown
        )
        # 默认禁止把本机/回环地址（127.0.0.1、::1、localhost）当作上游代理
        self.allow_local_upstream = bool(self.conf.gatewayAllowLocalUpstream)
        self._health = {}
        self._health_lock = threading.Lock()

        # 多级代理链配置：关闭时等价于单级代理
        self.chain_enabled = bool(self.conf.gatewayChainEnabled)
        self.chain_max = max(int(self.conf.gatewayChainMax), 1)
        self.chain_random = bool(self.conf.gatewayChainRandom)
        self.chain_prefer_airport = bool(self.conf.gatewayChainPreferAirport)
        # 逐级切换：每一级可单独指定策略/来源（按级序号，None 表示跟随默认）
        self.chain_hop_strategies = list(self.conf.gatewayChainHopStrategies or [])
        self.chain_hop_sources = list(self.conf.gatewayChainHopSources or [])
        # 前端运行时配置：记录当前生效的覆盖签名，变化时在请求入口热更新
        self._runtime_chain_signature = self._runtimeChainSignature()
        # 转发时剥离的匿名化请求头，构造时快照一次，避免每请求重复读配置
        self.strip_headers = list(self.conf.gatewayStripHeaders or [])

        self.waf_enabled = bool(self.conf.wafDetectEnabled)
        self.waf_body_prefix_size = max(int(self.conf.wafBodyPrefixSize), 0)
        self.waf_body_read_timeout = max(float(self.conf.wafBodyReadTimeout), 0.1)
        self.waf_max_replay_body = max(int(self.conf.wafMaxReplayBody), 0)
        self.waf_detector = None
        self._waf_rules_signature = None

        if monitor is False:
            self.monitor = None
        elif monitor is None:
            try:
                self.monitor = MonitorStore()
            except Exception:
                self.monitor = None
        else:
            self.monitor = monitor

        self.proxy_handler = ProxyHandler()
        self.log = LogHandler("gateway")
        self._server = None
        if self.waf_enabled:
            self._waf_rules_signature = self._runtimeWafRulesSignature()
            self.waf_detector = self._buildWafDetector()

    RUNTIME_CHAIN_KEYS = (
        "gatewayChainEnabled", "gatewayChainMax", "gatewayChainRandom",
        "gatewayChainPreferAirport", "gatewayChainHopStrategies",
        "gatewayChainHopSources",
    )

    def _runtimeChainSignature(self):
        """返回前端运行时覆盖中与链路相关部分的签名（供热更新判断变化）"""
        try:
            from monitor.monitorStore import MonitorStore
            store = MonitorStore()
            if not store.enabled:
                return ()
            overrides = store.getRuntimeConfig()
        except Exception:
            return ()
        if not isinstance(overrides, dict):
            return ()
        return tuple((key, overrides[key]) for key in self.RUNTIME_CHAIN_KEYS
                     if key in overrides)

    def _applyRuntimeChainConfig(self):
        """前端保存的链路配置变化后，热更新当前网关实例的多级代理设置"""
        try:
            signature = self._runtimeChainSignature()
        except Exception:
            return
        if signature == self._runtime_chain_signature:
            return
        self._runtime_chain_signature = signature
        try:
            self.chain_enabled = bool(self.conf.gatewayChainEnabled)
            self.chain_max = max(int(self.conf.gatewayChainMax), 1)
            self.chain_random = bool(self.conf.gatewayChainRandom)
            self.chain_prefer_airport = bool(self.conf.gatewayChainPreferAirport)
            self.chain_hop_strategies = list(self.conf.gatewayChainHopStrategies or [])
            self.chain_hop_sources = list(self.conf.gatewayChainHopSources or [])
            self.log.info(
                "Chain config reloaded (enabled=%s max=%s random=%s prefer_airport=%s)" % (
                    self.chain_enabled, self.chain_max, self.chain_random,
                    self.chain_prefer_airport))
        except Exception as error:
            self.log.warning("Apply runtime chain config failed: %s" % error)

    def _runtimeWafOverride(self):
        """读取运行时 WAF 指纹覆盖（Monitor 未启用/不可用时回退空覆盖）"""
        store = getattr(self, "monitor", None)
        if store is None:
            return {}
        try:
            if not store.enabled:
                return {}
            override = store.getWafRulesOverride()
            return override if isinstance(override, dict) else {}
        except Exception:
            return {}

    def _runtimeWafRulesSignature(self):
        override = self._runtimeWafOverride()
        if not override or (not override.get("builtin") and not override.get("custom")):
            return None
        try:
            return json.dumps(override, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            return None

    def _buildWafDetector(self):
        override = self._runtimeWafOverride()
        rules = buildWafRules(override)
        return WafDetector(
            threshold=self.conf.wafScoreThreshold,
            custom_headers=self.conf.wafCustomHeaders,
            custom_keywords=self.conf.wafCustomKeywords,
            custom_status=self.conf.wafCustomStatus,
            rules=rules,
        )

    def _applyRuntimeWafConfig(self):
        """前端/MCP 修改 WAF 指纹规则后，在请求入口热更新检测器"""
        if not getattr(self, "waf_enabled", False):
            return
        try:
            signature = self._runtimeWafRulesSignature()
        except Exception:
            return
        if signature == self._waf_rules_signature:
            return
        try:
            detector = self._buildWafDetector()
            self.waf_detector = detector
            self._waf_rules_signature = signature
            self.log.info("WAF rules reloaded (%d rules)" % len(detector.rules))
        except Exception as error:
            self.log.warning("Apply runtime WAF rules failed: %s" % error)

    async def start(self):
        self._server = await asyncio.start_server(
            self.handleClient, self.host, self.port, limit=MAX_HEADER_SIZE
        )
        addresses = ", ".join(str(sock.getsockname()) for sock in (self._server.sockets or []))
        self.log.info("Proxy gateway listening on %s (strategy=%s)" % (addresses, self.strategy))
        if self.waf_enabled:
            self.log.info("WAF detection enabled (threshold=%s)" % self.conf.wafScoreThreshold)
        if not self.auth and self.host in ("0.0.0.0", "::", ""):
            self.log.warning("Proxy gateway is open to the network; set GATEWAY_AUTH to enable authentication")
        async with self._server:
            await self._server.serve_forever()

    def run(self):
        """阻塞运行网关，供 CLI / 后台线程调用"""
        try:
            asyncio.run(self.start())
        except KeyboardInterrupt:
            self.log.info("Proxy gateway stopped")
        except Exception as error:
            self.log.error("Proxy gateway error: %s" % error, exc_info=True)
            raise

    @staticmethod
    def _extractRequestBudget(request_head):
        """
        读取内部请求头 X-ProxyPool-Timeout（秒）作为本次请求的总时限，
        并从待转发请求头中移除，避免泄露给上游/目标站。无该头时返回 None。
        """
        raw = request_head.getHeader("X-ProxyPool-Timeout")
        if raw is not None:
            request_head.headers = [
                (name, value) for name, value in request_head.headers
                if str(name).strip().lower() != INTERNAL_TIMEOUT_HEADER
            ]
        if raw is None:
            return None
        try:
            budget = float(str(raw).split(",")[0].strip())
        except (TypeError, ValueError):
            return None
        if budget != budget or budget <= 0:
            return None
        return min(max(budget, 0.2), 300.0)

    @staticmethod
    def _markResponded():
        """标记本次请求已开始向客户端写响应（超时后不能再写 504）"""
        state = _REQUEST_STATE.get()
        if isinstance(state, dict):
            state["responded"] = True

    def _connectTimeout(self):
        value = float(self.connect_timeout)
        deadline = _REQUEST_DEADLINE.get()
        if deadline is not None:
            remaining = deadline - time.monotonic()
            value = min(value, max(remaining, 0.05))
        return max(value, 0.05)

    def _headerTimeout(self):
        """读取响应头/上游握手的单次超时：带总时限时按重试次数分摊，避免死代理耗尽全部预算"""
        value = float(self.header_timeout)
        budget = _REQUEST_BUDGET.get()
        if budget is not None:
            share = max(2.0, float(budget) * 0.9 / max(int(self.retry), 1))
            value = min(value, share)
        deadline = _REQUEST_DEADLINE.get()
        if deadline is not None:
            remaining = deadline - time.monotonic()
            value = min(value, max(remaining, 0.05))
        return max(value, 0.05)

    # ############# auto correction: runtime proxy health #############
    def _markProxyFailure(self, proxy, error=""):
        """记录一次出口代理失败；达到阈值后熔断，冷却到期后允许再次探测"""
        if not getattr(self, "auto_correct_enabled", False):
            return
        key = str(getattr(proxy, "proxy", proxy) or "").strip()
        if not key:
            return
        now = time.monotonic()
        message = None
        with self._health_lock:
            state = self._health.get(key)
            if state is None:
                state = {"failures": 0, "cooldown_until": 0.0, "cooldown": 0.0, "last_error": ""}
                self._health[key] = state
            state["failures"] += 1
            state["last_error"] = str(error or "")[:200]
            if (self.health_cooldown > 0
                    and state["failures"] >= self.health_failure_threshold
                    and now >= state["cooldown_until"]):
                previous = float(state["cooldown"])
                cooldown = (min(previous * 2.0, self.health_max_cooldown)
                            if previous > 0 else self.health_cooldown)
                state["cooldown"] = cooldown
                state["cooldown_until"] = now + cooldown
                message = (
                    "Auto-correct: quarantine %s for %.0fs "
                    "(consecutive failures=%d, last error=%s)" % (
                        maskProxy(key), cooldown, state["failures"], state["last_error"])
                )
            if len(self._health) > 4096:
                self._health = {
                    name: item for name, item in self._health.items()
                    if item["cooldown_until"] > now or item["failures"] > 0
                }
        if message:
            self.log.warning(message)

    def _markProxySuccess(self, proxy):
        """出口代理成功：清零连续失败并解除熔断/回退冷却"""
        if not getattr(self, "auto_correct_enabled", False):
            return
        key = str(getattr(proxy, "proxy", proxy) or "").strip()
        if not key:
            return
        recovered = False
        with self._health_lock:
            state = self._health.get(key)
            if state is not None and (state["failures"] > 0 or state["cooldown_until"] > 0):
                recovered = True
                state["failures"] = 0
                state["cooldown_until"] = 0.0
                state["cooldown"] = 0.0
                state["last_error"] = ""
        if recovered:
            self.log.info("Auto-correct: %s recovered" % maskProxy(key))

    def _quarantinedAddresses(self):
        """当前处于熔断冷却期的出口代理地址集合"""
        if not getattr(self, "auto_correct_enabled", False):
            return set()
        now = time.monotonic()
        with self._health_lock:
            return {
                key for key, state in self._health.items()
                if state["cooldown_until"] > now
            }

    async def handleClient(self, reader, writer):
        peer = writer.get_extra_info("peername")
        # 每个请求入口检查前端保存的运行时链路配置（2 秒缓存，开销极小）
        self._applyRuntimeChainConfig()
        self._applyRuntimeWafConfig()
        try:
            try:
                raw_head = await asyncio.wait_for(
                    reader.readuntil(b"\r\n\r\n"), timeout=self.header_timeout
                )
            except (asyncio.IncompleteReadError, asyncio.LimitOverrunError,
                    asyncio.TimeoutError, ConnectionError):
                await self.sendError(writer, 400, "Bad Request")
                return

            if len(raw_head) > MAX_HEADER_SIZE:
                await self.sendError(writer, 400, "Request Header Too Large")
                return

            try:
                request_head = RequestHead(raw_head)
            except ValueError as error:
                self.log.warning("Invalid request from %s: %s" % (peer, error))
                await self.sendError(writer, 400, "Bad Request")
                return

            if not self.checkAuth(request_head):
                await self.sendError(
                    writer,
                    407,
                    "Proxy Authentication Required",
                    extra_headers={"Proxy-Authenticate": 'Basic realm="ProxyPool"'},
                )
                return

            budget = self._extractRequestBudget(request_head)
            state = {"responded": False}
            state_token = _REQUEST_STATE.set(state)
            budget_token = _REQUEST_BUDGET.set(budget) if budget is not None else None
            deadline_token = (_REQUEST_DEADLINE.set(time.monotonic() + budget)
                              if budget is not None else None)
            request_started = time.monotonic()
            try:
                if request_head.method.upper() == "CONNECT":
                    handler_coro = self.handleConnect(request_head, reader, writer, peer)
                else:
                    handler_coro = self.handleHttp(request_head, reader, writer, peer)
                try:
                    if budget is not None:
                        await asyncio.wait_for(handler_coro, timeout=budget)
                    else:
                        await handler_coro
                except asyncio.TimeoutError:
                    # 已开始向客户端写响应时不能追加 504，直接关闭连接
                    self.log.warning("Gateway request timeout after %ss from %s: %s %s" % (
                        budget, peer, request_head.method, request_head.target))
                    if not state["responded"]:
                        self.recordGateway(
                            request_head.target, "", 504, False, 0, [],
                            int((time.monotonic() - request_started) * 1000), False,
                        )
                        with contextlib.suppress(Exception):
                            await self.sendError(
                                writer, 504, "Gateway Timeout",
                                extra_headers={"X-ProxyPool-Error": "gateway-timeout"},
                            )
            finally:
                _REQUEST_STATE.reset(state_token)
                if budget_token is not None:
                    _REQUEST_BUDGET.reset(budget_token)
                if deadline_token is not None:
                    _REQUEST_DEADLINE.reset(deadline_token)
        except Exception as error:
            self.log.error("Gateway request error from %s: %s" % (peer, error), exc_info=True)
            with contextlib.suppress(Exception):
                await self.sendError(writer, 502, "Bad Gateway")
        finally:
            self.closeWriter(writer)

    async def handleHttp(self, request_head, client_reader, client_writer, peer):
        """转发普通 HTTP 请求，并在响应命中 WAF 时切换代理重试"""
        started_at = time.monotonic()
        target = request_head.target
        if not target.lower().startswith("http://"):
            if target.lower().startswith("https://"):
                await self.sendError(client_writer, 400, "Use CONNECT for HTTPS")
                return
            host = request_head.getHeader("Host")
            if not host:
                await self.sendError(client_writer, 400, "Missing Host Header")
                return
            if not target.startswith("/"):
                target = "/" + target
            target = "http://%s%s" % (host, target)

        # 解析绝对 URI：SOCKS 上游需要目标 host/port，并把请求行改为 origin-form
        try:
            http_host, http_port, origin_target, default_http_port = parseHttpTarget(target)
        except ValueError:
            http_host, http_port, origin_target, default_http_port = None, None, target, 80

        strategy = self.resolveStrategy(request_head)

        try:
            replay_body = await self.readReplayBody(request_head, client_reader)
        except asyncio.TimeoutError:
            await self.sendError(client_writer, 408, "Request Timeout")
            return
        except RequestBodyError as error:
            self.log.warning("Read request body from %s failed: %s" % (peer, error))
            await self.sendError(client_writer, 400, "Invalid Request Body")
            return

        excluded = set()
        last_error = None
        client_responded = False
        pending_chain = None
        last_proxy = ""
        waf_hits = []
        waf_retry_count = 0
        auto_retry_count = 0
        fallback_single = False

        for attempt in range(self.retry):
            if pending_chain is not None:
                chain = pending_chain
                pending_chain = None
            elif fallback_single:
                chain = self._fallbackSingleChain(False, strategy, excluded)
            else:
                chain = self.selectChain(https=False, strategy=strategy, exclude=excluded)
            if not chain:
                break
            for hop in chain:
                excluded.add(hop.proxy)
            chain_label = chainLabel(chain)
            last_proxy = chain_label
            exit_proxy = chain[-1]

            upstream_reader = None
            upstream_writer = None
            if len(chain) > 1:
                # 多级代理链：先逐级建链，再由链尾 hop 决定请求形式
                try:
                    if http_host is None:
                        raise SocksHandshakeError("invalid http target: %s" % target)
                    upstream_reader, upstream_writer, last_hop = await self.connectChain(chain)
                    if socksVersion(last_hop):
                        # 链尾是 SOCKS 上游：握手连接目标，请求行改为 origin-form
                        await self.connectFinalHop(
                            upstream_reader, upstream_writer, last_hop, http_host, http_port
                        )
                        auth = None
                        forward_target = origin_target
                        forward_headers = request_head.headers
                        if getHeader(forward_headers, "Host") is None:
                            forward_headers = setHeader(
                                forward_headers, "Host",
                                formatHostHeader(http_host, http_port, default_http_port),
                            )
                    else:
                        # 链尾是 HTTP 上游：发送绝对 URI 请求，并携带该 hop 认证
                        auth = parseProxyAddress(last_hop.proxy)[2]
                        forward_target = target
                        forward_headers = request_head.headers
                except Exception as error:
                    last_error = error
                    if upstream_writer is not None:
                        self.closeWriter(upstream_writer)
                    self.log.warning("Connect chain %s failed: %s" % (chain_label, error))
                    self._markProxyFailure(exit_proxy, error)
                    if self.auto_correct_enabled and not fallback_single:
                        fallback_single = True
                        self.log.warning(
                            "Auto-correct: chain %s failed, fallback to single hop" % chain_label
                        )
                    continue
            else:
                proxy = chain[0]
                socks_version = socksVersion(proxy)
                try:
                    if socks_version:
                        if http_host is None:
                            raise SocksHandshakeError("invalid http target: %s" % target)
                        upstream_reader, upstream_writer = await self.openSocksUpstream(
                            proxy, http_host, http_port
                        )
                        auth = None
                        forward_target = origin_target
                        forward_headers = request_head.headers
                        if getHeader(forward_headers, "Host") is None:
                            forward_headers = setHeader(
                                forward_headers, "Host",
                                formatHostHeader(http_host, http_port, default_http_port),
                            )
                    else:
                        upstream_reader, upstream_writer, auth = await self.openUpstream(proxy)
                        forward_target = target
                        forward_headers = request_head.headers
                except Exception as error:
                    last_error = error
                    self.log.warning("Connect upstream %s failed: %s" % (chain_label, error))
                    self._markProxyFailure(exit_proxy, error)
                    continue

            body_task = None
            body_started = False
            response_started = False

            try:
                head = buildHttpRequestHead(
                    request_head.method, forward_target, request_head.version,
                    forward_headers, auth=auth, strip_headers=self.strip_headers,
                )
                upstream_writer.write(head)

                if replay_body is not None:
                    if replay_body:
                        upstream_writer.write(replay_body)
                    await upstream_writer.drain()
                else:
                    await upstream_writer.drain()
                    body_task = asyncio.ensure_future(
                        self.pipeRequestBody(client_reader, upstream_writer)
                    )
                    body_started = True

                response_head, response_headers, status = await self.readFinalResponseHead(
                    upstream_reader, client_writer
                )

                waf_result = NO_WAF
                prefix = b""
                upstream_bad = False
                if (self.auto_correct_enabled and status in UPSTREAM_BAD_STATUSES
                        and replay_body is not None):
                    upstream_bad = True
                    self._markProxyFailure(exit_proxy, "upstream status %s" % status)
                    if attempt + 1 < self.retry:
                        auto_retry_count += 1
                        if len(chain) > 1 and not fallback_single:
                            fallback_single = True
                        self.log.warning(
                            "Auto-correct: upstream returned %s via %s, retry %s/%s: %s" % (
                                status, chain_label, attempt + 1, self.retry, target)
                        )
                        last_error = "upstream status %s" % status
                        continue
                if upstream_bad:
                    # 重试预算已用尽：返回代理错误响应，但不再对它做 WAF 检测
                    pass
                elif self.waf_enabled:
                    prefix = await self.readWafBodyPrefix(
                        upstream_reader, status, request_head, response_headers
                    )
                    waf_result = self.waf_detector.detect(status, response_headers, prefix)

                if waf_result.matched:
                    if replay_body is not None and attempt + 1 < self.retry:
                        # 先确认还有下一条代理链可用；没有则直接返回当前 WAF 响应
                        candidate_chain = self.selectChain(
                            https=False, strategy=strategy, exclude=excluded
                        )
                        if candidate_chain:
                            pending_chain = candidate_chain
                            waf_hits.append({
                                "rule": waf_result.rule,
                                "score": waf_result.score,
                                "target": target,
                                "proxy": chain_label,
                                "retried": True,
                                "blocked": False,
                            })
                            waf_retry_count += 1
                            self.log.warning(
                                "WAF %s detected (score=%s) via %s, retry %s/%s: %s" % (
                                    waf_result.rule, waf_result.score, chain_label,
                                    attempt + 1, self.retry, target,
                                )
                            )
                            last_error = "waf:%s" % waf_result.rule
                            continue

                    waf_hits.append({
                        "rule": waf_result.rule,
                        "score": waf_result.score,
                        "target": target,
                        "proxy": chain_label,
                        "retried": False,
                        "blocked": True,
                    })
                    self.log.warning(
                        "WAF %s detected (score=%s) via %s, no retry: %s" % (
                            waf_result.rule, waf_result.score, chain_label, target,
                        )
                    )
                    response_head = addWafHeaders(response_head, waf_result)
                elif not upstream_bad:
                    self.log.info("%s %s %s -> %s" % (
                        peer, request_head.method, target, chain_label))

                if not upstream_bad:
                    self._markProxySuccess(exit_proxy)
                latency_ms = int((time.monotonic() - started_at) * 1000)
                self.recordGateway(
                    target, chain_label, status,
                    (not waf_result.matched) and not upstream_bad,
                    waf_retry_count + auto_retry_count, waf_hits, latency_ms,
                    waf_result.matched,
                )

                response_started = True
                client_responded = True
                self._markResponded()
                client_writer.write(response_head)
                if prefix:
                    client_writer.write(prefix)
                await client_writer.drain()

                await self.streamResponse(
                    upstream_reader, client_writer, response_headers, status,
                    request_head.method, len(prefix),
                )
                return
            except Exception as error:
                last_error = error
                self.log.warning("Forward %s via %s failed: %s" % (
                    target, chain_label, error))
                if body_started or response_started:
                    # 请求体已被消费或响应已经开始返回，不能安全重试
                    break
                self._markProxyFailure(exit_proxy, error)
            finally:
                if body_task is not None:
                    if not body_task.done():
                        body_task.cancel()
                    await asyncio.gather(body_task, return_exceptions=True)
                self.closeWriter(upstream_writer)

        if not client_responded:
            self.log.warning("%s %s -> no usable proxy: %s" % (
                peer, request_head.method, last_error))
            latency_ms = int((time.monotonic() - started_at) * 1000)
            self.recordGateway(
                target, last_proxy, 502, False, waf_retry_count + auto_retry_count,
                waf_hits, latency_ms, False,
            )
            await self.sendError(client_writer, 502, "Bad Gateway")

    async def readReplayBody(self, request_head, reader):
        """
        读取并缓存可重放的请求体

        Returns:
            bytes: 已完整缓存，可重放
            None: 使用 chunked/Expect 或体积过大，只能流式转发，不能 WAF 重试
        """
        if request_head.method.upper() == "HEAD":
            return b""
        if not self.waf_enabled:
            expect = getHeader(request_head.headers, "Expect")
            if not getHeader(request_head.headers, "Transfer-Encoding") \
                    and not expect \
                    and getHeader(request_head.headers, "Content-Length") in (None, "0"):
                return b""
            return None

        transfer_encoding = getHeader(request_head.headers, "Transfer-Encoding")
        expect = getHeader(request_head.headers, "Expect")
        if transfer_encoding or (expect and "100-continue" in expect.lower()):
            return None

        content_length = getHeader(request_head.headers, "Content-Length")
        if content_length is None:
            return b""

        try:
            length = int(content_length)
        except (TypeError, ValueError):
            return None

        if length <= 0:
            return b""
        if self.waf_max_replay_body and length > self.waf_max_replay_body:
            return None
        if not self.waf_max_replay_body:
            return None

        try:
            return await asyncio.wait_for(
                reader.readexactly(length), timeout=self._headerTimeout()
            )
        except (asyncio.IncompleteReadError, ConnectionError) as error:
            raise RequestBodyError(str(error))

    async def pipeRequestBody(self, reader, writer):
        """流式转发请求体（不可重放场景）"""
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

    async def readFinalResponseHead(self, reader, client_writer):
        """读取最终响应头，1xx 中间响应直接转发给客户端"""
        while True:
            response_head = await asyncio.wait_for(
                reader.readuntil(b"\r\n\r\n"), timeout=self._headerTimeout()
            )
            status_line, headers = splitHeader(response_head)
            status = parseStatusLine(status_line)

            if 100 <= status < 200 and status != 101:
                client_writer.write(response_head)
                await client_writer.drain()
                continue

            return response_head, headers, status

    async def readWafBodyPrefix(self, reader, status, request_head, response_headers):
        """读取用于 WAF 关键词检测的响应体前缀"""
        if not self.waf_enabled or self.waf_body_prefix_size <= 0:
            return b""
        if request_head.method.upper() == "HEAD":
            return b""
        if status in (204, 304) or 100 <= status < 200:
            return b""
        if not self.shouldInspectBody(response_headers, status):
            return b""

        content_length = getHeader(response_headers, "Content-Length")
        if content_length == "0":
            return b""

        size = self.waf_body_prefix_size
        timeout = min(self.waf_body_read_timeout, self._headerTimeout())

        if content_length and content_length.isdigit():
            length = int(content_length)
            if length <= 0:
                return b""
            if length <= size:
                return await self.readKnownLength(reader, length, timeout)
            size = min(size, length)

        try:
            return await asyncio.wait_for(reader.read(size), timeout=timeout)
        except asyncio.TimeoutError:
            return b""

    async def readKnownLength(self, reader, length, timeout):
        """读取已知长度响应体的前 length 字节，尽量读满"""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        chunks = []
        remaining = length

        while remaining > 0:
            wait = deadline - loop.time()
            if wait <= 0:
                break
            try:
                chunk = await asyncio.wait_for(reader.read(remaining), timeout=wait)
            except asyncio.TimeoutError:
                break
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)

        return b"".join(chunks)

    @staticmethod
    def shouldInspectBody(response_headers, status):
        """根据 Content-Type/状态码决定是否值得读取响应体做关键词检测"""
        content_type = (getHeader(response_headers, "Content-Type") or "").lower()
        if "text/event-stream" in content_type:
            return False

        if content_type:
            return (
                content_type.startswith("text/")
                or "json" in content_type
                or "xml" in content_type
                or "javascript" in content_type
                or "x-www-form-urlencoded" in content_type
            )

        # 没有 Content-Type 时，只对可疑状态码读取前缀，避免无谓延迟
        return status in (403, 405, 406, 429, 503)

    async def streamResponse(self, reader, writer, response_headers, status,
                             method, prefix_length):
        """将响应体剩余部分转发给客户端"""
        if method.upper() == "HEAD":
            return
        if status in (204, 304) or 100 <= status < 200:
            return

        transfer_encoding = (getHeader(response_headers, "Transfer-Encoding") or "").lower()
        content_length = getHeader(response_headers, "Content-Length")

        if "chunked" not in transfer_encoding and content_length and content_length.isdigit():
            remaining = int(content_length) - prefix_length
            while remaining > 0:
                data = await reader.read(min(BUFFER_SIZE, remaining))
                if not data:
                    break
                writer.write(data)
                await writer.drain()
                remaining -= len(data)
            return

        await self.pipeRemaining(reader, writer)

    async def pipeRemaining(self, reader, writer):
        """按连接关闭为边界转发剩余数据（chunked/未知长度）"""
        while True:
            data = await reader.read(BUFFER_SIZE)
            if not data:
                break
            writer.write(data)
            await writer.drain()

    async def handleConnect(self, request_head, client_reader, client_writer, peer):
        """建立 HTTPS CONNECT 隧道"""
        started_at = time.monotonic()
        target = request_head.target
        if ":" not in target:
            target = target + ":443"

        strategy = self.resolveStrategy(request_head)
        excluded = set()
        last_error = None
        last_proxy = ""
        fallback_single = False

        for _ in range(self.retry):
            if fallback_single:
                chain = self._fallbackSingleChain(True, strategy, excluded)
            else:
                chain = self.selectChain(https=True, strategy=strategy, exclude=excluded)
            if not chain:
                break
            for hop in chain:
                excluded.add(hop.proxy)
            chain_label = chainLabel(chain)
            last_proxy = chain_label
            exit_proxy = chain[-1]

            # 多级代理链：逐级建链后由链尾 hop 连接目标
            if len(chain) > 1:
                try:
                    target_host, target_port = parseTargetAddress(target)
                    upstream_reader, upstream_writer, _ = await self.openChainTunnel(
                        chain, target_host, target_port
                    )
                except Exception as error:
                    last_error = error
                    self.log.warning("Connect chain %s failed: %s" % (chain_label, error))
                    self._markProxyFailure(exit_proxy, error)
                    if self.auto_correct_enabled and not fallback_single:
                        fallback_single = True
                        self.log.warning(
                            "Auto-correct: chain %s failed, fallback to single hop" % chain_label
                        )
                    continue

                try:
                    self._markResponded()
                    client_writer.write(CONNECT_ESTABLISHED_HEAD)
                    await client_writer.drain()
                except Exception as error:
                    last_error = error
                    self.closeWriter(upstream_writer)
                    break

                latency_ms = int((time.monotonic() - started_at) * 1000)
                self._markProxySuccess(exit_proxy)
                self.recordGateway(target, chain_label, 200, True, 0, [], latency_ms, False)
                self.log.info("%s CONNECT %s -> %s" % (peer, target, chain_label))
                try:
                    await self.relay(client_reader, client_writer, upstream_reader, upstream_writer)
                except Exception as error:
                    # 隧道已经建立，不能再向客户端写 HTTP 错误响应
                    self.log.warning("CONNECT relay %s -> %s failed: %s" % (
                        target, chain_label, error))
                finally:
                    self.closeWriter(upstream_writer)
                return

            proxy = chain[0]
            socks_version = socksVersion(proxy)
            if socks_version:
                try:
                    socks_host, socks_port = parseTargetAddress(target)
                    upstream_reader, upstream_writer = await self.openSocksUpstream(
                        proxy, socks_host, socks_port
                    )
                except Exception as error:
                    last_error = error
                    self.log.warning("SOCKS connect upstream %s failed: %s" % (
                        chain_label, error))
                    self._markProxyFailure(exit_proxy, error)
                    continue

                try:
                    self._markResponded()
                    client_writer.write(CONNECT_ESTABLISHED_HEAD)
                    await client_writer.drain()
                except Exception as error:
                    last_error = error
                    self.closeWriter(upstream_writer)
                    break

                latency_ms = int((time.monotonic() - started_at) * 1000)
                self._markProxySuccess(exit_proxy)
                self.recordGateway(target, chain_label, 200, True, 0, [], latency_ms, False)
                self.log.info("%s CONNECT %s -> %s (socks%s)" % (
                    peer, target, chain_label, socks_version))
                try:
                    await self.relay(client_reader, client_writer, upstream_reader, upstream_writer)
                except Exception as error:
                    # 隧道已经建立，不能再向客户端写 HTTP 错误响应
                    self.log.warning("CONNECT relay %s -> %s failed: %s" % (
                        target, chain_label, error))
                finally:
                    self.closeWriter(upstream_writer)
                return

            try:
                upstream_reader, upstream_writer, auth = await self.openUpstream(proxy)
            except Exception as error:
                last_error = error
                self.log.warning("Connect upstream %s failed: %s" % (chain_label, error))
                self._markProxyFailure(exit_proxy, error)
                continue

            try:
                upstream_writer.write(buildConnectHead(target, auth=auth))
                await upstream_writer.drain()
                response_head = await asyncio.wait_for(
                    upstream_reader.readuntil(b"\r\n\r\n"), timeout=self._headerTimeout()
                )
            except Exception as error:
                last_error = error
                self.log.warning("CONNECT upstream %s failed: %s" % (chain_label, error))
                self.closeWriter(upstream_writer)
                self._markProxyFailure(exit_proxy, error)
                continue

            try:
                status_line, _ = splitHeader(response_head)
            except ValueError as error:
                last_error = error
                self.log.warning("Invalid CONNECT response from %s: %s" % (
                    chain_label, error))
                self.closeWriter(upstream_writer)
                self._markProxyFailure(exit_proxy, error)
                continue

            status_parts = status_line.split(" ", 2)
            status = 0
            if len(status_parts) > 1 and status_parts[1].isdigit():
                status = int(status_parts[1])

            if status != 200:
                last_error = "upstream status %s" % status
                self.log.warning("CONNECT upstream %s returned %s" % (chain_label, status))
                self.closeWriter(upstream_writer)
                self._markProxyFailure(exit_proxy, last_error)
                continue

            try:
                client_writer.write(response_head)
                await client_writer.drain()
            except Exception as error:
                last_error = error
                self.closeWriter(upstream_writer)
                break

            latency_ms = int((time.monotonic() - started_at) * 1000)
            self._markProxySuccess(exit_proxy)
            self.recordGateway(target, chain_label, 200, True, 0, [], latency_ms, False)
            self.log.info("%s CONNECT %s -> %s" % (peer, target, chain_label))
            try:
                await self.relay(client_reader, client_writer, upstream_reader, upstream_writer)
            except Exception as error:
                # 隧道已经建立，不能再向客户端写 HTTP 错误响应
                self.log.warning("CONNECT relay %s -> %s failed: %s" % (
                    target, chain_label, error))
            finally:
                self.closeWriter(upstream_writer)
            return

        self.log.warning("%s CONNECT %s -> no usable proxy: %s" % (peer, target, last_error))
        latency_ms = int((time.monotonic() - started_at) * 1000)
        self.recordGateway(target, last_proxy, 502, False, 0, [], latency_ms, False)
        await self.sendError(client_writer, 502, "Bad Gateway")

    def selectProxy(self, https, strategy, exclude=None, source=None):
        """
        选择上游代理

        CONNECT 请求优先选择支持 HTTPS 的代理；如果池中没有，
        则回退到全部代理，避免 HTTPS 场景完全不可用。
        source 非空时先按来源过滤（如机场节点），取不到再回退到全部代理。
        """
        excluded = set(exclude or ())
        quarantined = self._quarantinedAddresses()
        if quarantined and quarantined - excluded:
            proxy = self._selectProxyRaw(https, strategy, excluded | quarantined, source)
            if proxy is not None:
                return proxy
            # 所有候选都在熔断冷却中：忽略熔断状态进行半开探测，避免整池“假死”无法恢复
        return self._selectProxyRaw(https, strategy, excluded, source)

    def _selectProxyRaw(self, https, strategy, exclude=None, source=None):
        """不做健康熔断过滤的实际选路（由 selectProxy 调用）"""
        candidates = [(https, source)]
        if source:
            candidates.append((https, None))
        if https:
            candidates.append((False, source))
            if source:
                candidates.append((False, None))

        for use_https, use_source in candidates:
            # 不允许本机地址时最多重试几次选路，防止自定义 handler 忽略 exclude_local
            for _ in range(5):
                proxy = self.proxy_handler.get(
                    https=use_https,
                    strategy=strategy,
                    key="gateway:%s" % ("https" if use_https else "http"),
                    exclude=exclude,
                    source=use_source,
                    exclude_local=not self.allow_local_upstream,
                )
                if proxy is None:
                    break
                if self.allow_local_upstream or not isLocalProxyAddress(proxy.proxy):
                    return proxy
                # 选到本机地址：丢弃并重新选择；宁可无代理可用也不使用本机地址
        return None

    def _fallbackSingleChain(self, https, strategy, exclude):
        """多级链失败后降级为单跳：优先机场节点（如配置了优先机场），否则任意可用代理"""
        source = AIRPORT_SOURCE if self.chain_prefer_airport else None
        proxy = self.selectProxy(
            https=https, strategy=strategy, exclude=exclude, source=source
        )
        return [proxy] if proxy is not None else []

    def chainHopStrategy(self, index, strategy):
        """
        返回第 index 级（0 基）使用的选择策略

        未配置该级策略时跟随请求策略，实现“每级代理独立切换”。
        """
        if 0 <= index < len(self.chain_hop_strategies):
            hop_strategy = self.chain_hop_strategies[index]
            if hop_strategy:
                return hop_strategy
        return strategy

    def chainHopSource(self, index):
        """
        返回第 index 级的来源过滤（None 表示不限制）

        来源过滤同样支持回退：优先取该来源，取不到时 selectProxy 会回退到任意代理。
        """
        if 0 <= index < len(self.chain_hop_sources):
            return self.chain_hop_sources[index]
        return None

    def selectChain(self, https, strategy, exclude=None):
        """
        选择上游代理链

        chain 关闭时返回只包含一个代理的列表，等价于单级代理行为；
        开启时按 GATEWAY_CHAIN_MAX / GATEWAY_CHAIN_RANDOM 确定级数，逐级
        调用 proxy_handler.get 取不同代理（exclude 累积已选地址）。

        Args:
            https: 是否为 HTTPS CONNECT 请求
            strategy: 代理选择策略
            exclude: 需要排除的代理地址集合
        Returns:
            Proxy 列表；没有可用代理时返回 []
        """
        excluded = set(exclude or ())
        if not self.chain_enabled:
            proxy = self.selectProxy(https=https, strategy=strategy, exclude=excluded)
            return [proxy] if proxy is not None else []

        depth = max(int(self.chain_max), 1)
        if self.chain_random and depth >= 2:
            depth = random.randint(2, depth)

        hops = []
        for index in range(depth):
            # 逐级切换：每级可使用独立策略与来源；首级默认优先机场节点
            hop_strategy = self.chainHopStrategy(index, strategy)
            hop_source = self.chainHopSource(index)
            if hop_source is None and (
                    index == 0 and depth >= 2 and self.chain_prefer_airport):
                hop_source = AIRPORT_SOURCE
            proxy = self.selectProxy(
                https=https, strategy=hop_strategy, exclude=set(excluded),
                source=hop_source,
            )
            if proxy is None:
                # 池中代理不足时跳过该级，最终有多少用多少
                continue
            excluded.add(proxy.proxy)
            hops.append(proxy)
        return hops

    async def tunnelToHop(self, reader, writer, previous, target_hop):
        """
        借助上一跳代理把隧道延伸到下一跳

        HTTP 上游发 CONNECT，SOCKS 上游用对应握手；认证信息取自上一跳（即
        当前直接通信的代理），目标地址取自下一跳。
        """
        target_host, target_port, _ = parseProxyAddress(target_hop.proxy)
        _, _, auth = parseProxyAddress(previous.proxy)
        version = socksVersion(previous)

        if version == SOCKS_VERSION_4:
            await asyncio.wait_for(
                socks4Handshake(reader, writer, target_host, target_port),
                timeout=self._connectTimeout(),
            )
            return

        if version == SOCKS_VERSION_5:
            await asyncio.wait_for(
                socks5Handshake(reader, writer, target_host, target_port, auth),
                timeout=self._connectTimeout(),
            )
            return

        target = formatConnectTarget(target_host, target_port)
        writer.write(buildConnectHead(target, auth=auth))
        await writer.drain()
        response_head = await asyncio.wait_for(
            reader.readuntil(b"\r\n\r\n"), timeout=self._headerTimeout()
        )
        try:
            status_line, _ = splitHeader(response_head)
            status = parseStatusLine(status_line)
        except ValueError as error:
            raise ProxyChainError("invalid CONNECT response from %s: %s" % (
                maskProxy(previous.proxy), error))
        if status != 200:
            raise ProxyChainError("CONNECT %s via %s returned %s" % (
                target, maskProxy(previous.proxy), status))

    async def connectChain(self, hops):
        """
        逐级建立代理链隧道

        先 TCP 连接 hops[0]，再借助上一跳的协议/认证把隧道逐级延伸到后续
        hop，最终返回连到最后一个 hop 的读写流以及该 hop。

        Returns:
            (reader, writer, last_hop)
        """
        if not hops:
            raise ProxyChainError("empty proxy chain")

        first_host, first_port, _ = parseProxyAddress(hops[0].proxy)
        # 首跳可能是 TLS 加密的 HTTP 代理（protocol="https"）
        reader, writer = await self.openProxyConnection(
            first_host, first_port, proxyProtocol(hops[0])
        )
        try:
            for index in range(1, len(hops)):
                await self.tunnelToHop(reader, writer, hops[index - 1], hops[index])
        except Exception:
            self.closeWriter(writer)
            raise
        return reader, writer, hops[-1]

    async def connectFinalHop(self, reader, writer, hop, host, port):
        """通过链尾 hop 连接最终目标 host:port，返回链尾 hop 的认证信息"""
        _, _, auth = parseProxyAddress(hop.proxy)
        version = socksVersion(hop)

        if version == SOCKS_VERSION_4:
            await asyncio.wait_for(
                socks4Handshake(reader, writer, host, port),
                timeout=self._connectTimeout(),
            )
            return auth

        if version == SOCKS_VERSION_5:
            await asyncio.wait_for(
                socks5Handshake(reader, writer, host, port, auth),
                timeout=self._connectTimeout(),
            )
            return auth

        target = formatConnectTarget(host, port)
        writer.write(buildConnectHead(target, auth=auth))
        await writer.drain()
        response_head = await asyncio.wait_for(
            reader.readuntil(b"\r\n\r\n"), timeout=self._headerTimeout()
        )
        try:
            status_line, _ = splitHeader(response_head)
            status = parseStatusLine(status_line)
        except ValueError as error:
            raise ProxyChainError("invalid CONNECT response from %s: %s" % (
                maskProxy(hop.proxy), error))
        if status != 200:
            raise ProxyChainError("CONNECT %s via %s returned %s" % (
                target, maskProxy(hop.proxy), status))
        return auth

    async def openChainTunnel(self, chain, host, port):
        """建立多级代理链隧道，并通过链尾 hop 连接目标 host:port"""
        reader, writer, last_hop = await self.connectChain(chain)
        try:
            await self.connectFinalHop(reader, writer, last_hop, host, port)
        except Exception:
            self.closeWriter(writer)
            raise
        return reader, writer, last_hop

    async def openProxyConnection(self, host, port, protocol=None):
        """
        连接上游代理

        protocol="https" 表示 TLS 加密的 HTTP 代理，需要在其上叠加 TLS 连接；
        其余协议（http/socks4/socks5）使用普通 TCP 连接。

        Returns:
            (reader, writer)
        """
        ssl_context = None
        if str(protocol or "").strip().lower() == "https":
            ssl_context = createProxySslContext()
        return await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ssl_context),
            timeout=self._connectTimeout(),
        )

    async def openUpstream(self, proxy):
        """连接上游代理（protocol="https" 时建立 TLS 连接）"""
        host, port, auth = parseProxyAddress(proxy.proxy)
        reader, writer = await self.openProxyConnection(host, port, proxyProtocol(proxy))
        return reader, writer, auth

    async def openSocksUpstream(self, proxy, host, port):
        """
        连接 SOCKS 上游代理并握手到目标

        握手完成后返回的流已经连到目标 host:port，可直接收发数据。
        异常统一抛给调用方进入换代理重试逻辑。
        """
        proxy_host, proxy_port, auth = parseProxyAddress(proxy.proxy)
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(proxy_host, proxy_port), timeout=self._connectTimeout()
        )

        try:
            if socksVersion(proxy) == SOCKS_VERSION_4:
                await asyncio.wait_for(
                    socks4Handshake(reader, writer, host, port),
                    timeout=self._connectTimeout(),
                )
            else:
                await asyncio.wait_for(
                    socks5Handshake(reader, writer, host, port, auth),
                    timeout=self._connectTimeout(),
                )
        except Exception:
            self.closeWriter(writer)
            raise

        return reader, writer

    async def relay(self, client_reader, client_writer, upstream_reader, upstream_writer):
        """双向转发字节流，任意一端关闭即结束"""

        async def pipe(reader, writer):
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

        tasks = [
            asyncio.ensure_future(pipe(client_reader, upstream_writer)),
            asyncio.ensure_future(pipe(upstream_reader, client_writer)),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    def checkAuth(self, request_head):
        """校验网关认证；未配置 GATEWAY_AUTH 时放行"""
        if not self.auth:
            return True

        provided = parseBasicAuth(request_head.getHeader("Proxy-Authorization"))
        if not provided:
            return False

        username, password = provided
        expected_user, _, expected_pwd = str(self.auth).partition(":")

        if username == expected_user and password == expected_pwd:
            return True

        # 允许使用 <策略名>:<password> 在同一个网关地址上临时切换更换方式
        if username.strip().lower() in STRATEGY_ALIASES and password == expected_pwd:
            return True

        return False

    def resolveStrategy(self, request_head):
        default = self.strategy
        if self.monitor is not None:
            with contextlib.suppress(Exception):
                default = normalizeStrategy(
                    self.monitor.getRuntimeStrategy(default), default=default
                )
        return resolveStrategyFromHeaders(request_head.headers, default)

    def recordGateway(self, target, proxy, status, success, retries,
                      waf_hits=None, latency_ms=0, blocked=False):
        """记录网关指标，监控异常不能影响代理转发"""
        if self.monitor is None:
            return
        # 多级代理链标签形如 "a:1 > b:2"，逐级隐藏认证信息后再入库
        proxy_label = " > ".join(maskProxy(part) for part in str(proxy or "").split(" > "))
        with contextlib.suppress(Exception):
            self.monitor.recordGatewayRequest(
                target=target,
                proxy=proxy_label,
                status=status,
                success=success,
                retries=retries,
                waf_hits=waf_hits or [],
                latency_ms=latency_ms,
                blocked=blocked,
            )

    async def sendError(self, writer, status, message, extra_headers=None):
        """返回错误响应"""
        body = str(message or "").encode("utf-8")
        reason = HTTP_REASONS.get(status, "Error")
        headers = [
            ("Content-Type", "text/plain; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Connection", "close"),
        ]
        if extra_headers:
            headers.extend(extra_headers.items())

        lines = ["HTTP/1.1 %s %s" % (status, reason)]
        lines.extend("%s: %s" % (key, value) for key, value in headers)
        lines.append("")
        lines.append("")
        data = CRLF.join(lines).encode("iso-8859-1", errors="replace") + body

        with contextlib.suppress(Exception):
            writer.write(data)
            await writer.drain()

    @staticmethod
    def closeWriter(writer):
        with contextlib.suppress(Exception):
            writer.close()


def runGateway():
    """启动网关"""
    ProxyGateway().run()
