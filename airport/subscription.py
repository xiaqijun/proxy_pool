# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     subscription.py
   Description :   机场订阅解析：sing-box JSON / Clash YAML / base64 链接列表 /
                   纯文本分享链接（ss、vmess、trojan、vless、hysteria2、socks、http）
   Author :        JHao
   date：          2026/12/11
-------------------------------------------------
   Change Activity:
                   2026/12/11: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

import base64
import binascii
import copy
import ipaddress
import json
import os
import re
from urllib.parse import parse_qs, unquote

import requests
import yaml

from airport import safeNodeName
from handler.logHandler import LogHandler

_logger = LogHandler("airport")

# 支持的分享链接协议前缀（统一小写比较）
LINK_SCHEMES = (
    "ss://",
    "vmess://",
    "trojan://",
    "vless://",
    "hysteria2://",
    "hy2://",
    "socks5://",
    "socks5h://",
    "socks4://",
    "socks4a://",
    "socks://",
    "http://",
    "https://",
)

# sing-box 配置里不作为机场出口节点的 outbound 类型
SKIP_OUTBOUND_TYPES = frozenset({
    "direct", "block", "dns", "selector", "urltest",
})

# Clash proxies 支持的类型映射（值统一为 sing-box outbound 类型）
CLASH_TYPE_MAP = {
    "ss": "shadowsocks",
    "shadowsocks": "shadowsocks",
    "vmess": "vmess",
    "trojan": "trojan",
    "vless": "vless",
    "hysteria2": "hysteria2",
    "hy2": "hysteria2",
    "socks": "socks",
    "socks5": "socks",
    "http": "http",
    "https": "http",
}

# ss 插件名别名（Clash / 分享链接风格 -> sing-box plugin）
SS_PLUGIN_ALIAS = {
    "obfs": "obfs-local",
    "simple-obfs": "obfs-local",
    "obfs-local": "obfs-local",
    "v2ray-plugin": "v2ray-plugin",
    "shadow-tls": "shadow-tls",
    "restls": "restls",
}

# 下载订阅时使用的请求头
REQUEST_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"),
    "Accept": "*/*",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

# base64 文本合法字符（同时兼容标准与 URL-safe 字母表）
_BASE64_TEXT_RE = re.compile(r"^[A-Za-z0-9+/_-]+$")
# 带单位的带宽数字，如 "50 Mbps" / "30"
_MBPS_RE = re.compile(r"(\d+(?:\.\d+)?)")


class AirportNode(object):
    """机场节点：name 为清理后的节点名，outbound 为不含 tag 的 sing-box outbound"""

    def __init__(self, name, type, outbound):
        self.name = safeNodeName(name)
        self.type = str(type or "").strip()
        self.outbound = copy.deepcopy(outbound) if isinstance(outbound, dict) else {}

    def toDict(self):
        """转为可序列化字典（供 manager / 缓存使用）"""
        return {
            "name": self.name,
            "type": self.type,
            "outbound": copy.deepcopy(self.outbound),
        }

    def key(self):
        """去重键：(outbound 类型, server, server_port, 关键凭据)"""
        outbound = self.outbound if isinstance(self.outbound, dict) else {}
        server = str(outbound.get("server") or "").strip().lower()
        port = _toInt(outbound.get("server_port"), 0) or 0
        kind = self.type
        if kind == "shadowsocks":
            secret = "%s:%s" % (outbound.get("method") or "", outbound.get("password") or "")
        elif kind in ("vmess", "vless"):
            secret = str(outbound.get("uuid") or "")
        elif kind in ("trojan", "hysteria2"):
            secret = str(outbound.get("password") or "")
        elif kind in ("socks", "http"):
            secret = "%s:%s" % (outbound.get("username") or "", outbound.get("password") or "")
        else:
            secret = str(outbound.get("password") or outbound.get("uuid") or "")
        return (kind, server, port, secret)

    def __repr__(self):
        return "AirportNode(name=%r, type=%r)" % (self.name, self.type)


# ############################## 通用小工具 ##############################

def _toInt(value, default=None):
    """安全转 int，失败返回 default"""
    if isinstance(value, bool):
        return int(value)
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _toBool(value):
    """兼容 bool / 0/1 / true/false 的布尔解析"""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _parseMbps(value):
    """解析 Clash 带宽字段，如 "50 Mbps" / 50 -> int(Mbps)"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    match = _MBPS_RE.search(str(value))
    if not match:
        return None
    try:
        return int(float(match.group(1)))
    except (TypeError, ValueError):
        return None


def _splitCommaList(value):
    """把 "h2,http/1.1" 或 list 统一转为字符串列表"""
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    if not value:
        return []
    return [item.strip() for item in str(value).split(",") if item.strip()]


def _isIpAddress(host):
    """判断是否为 IP 字面量"""
    try:
        ipaddress.ip_address(str(host or "").strip())
    except ValueError:
        return False
    return True


def _pickServerName(explicit, host, server):
    """挑选 TLS server_name：显式 sni > host 参数 > 非 IP 的 server"""
    name = str(explicit or "").strip() or str(host or "").strip()
    if name:
        return name
    server = str(server or "").strip()
    return "" if _isIpAddress(server) else server


def _normalizeContent(content):
    """统一订阅内容为去 BOM 的字符串"""
    if content is None:
        return ""
    if isinstance(content, (bytes, bytearray)):
        try:
            text = bytes(content).decode("utf-8")
        except UnicodeDecodeError:
            text = bytes(content).decode("utf-8", "replace")
    else:
        text = str(content)
    return text.lstrip("\ufeff").strip()


def _splitLines(text):
    """按行拆分并去掉空行"""
    return [line.strip() for line in str(text or "").splitlines() if line.strip()]


def _looksLikeLink(text):
    """判断一行文本是否以支持的协议前缀开头"""
    lower = str(text or "").strip().lower()
    return any(lower.startswith(scheme) for scheme in LINK_SCHEMES)


def _qval(query, *keys):
    """从 parse_qs 结果里取第一个非空值"""
    for key in keys:
        values = query.get(key)
        if not values:
            continue
        for value in values:
            text = str(value or "").strip()
            if text:
                return text
    return ""


def _splitHostPort(text):
    """拆分 host:port（兼容 [IPv6]:port），失败抛 ValueError"""
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("地址为空")
    if raw.startswith("["):
        end = raw.find("]")
        if end <= 1:
            raise ValueError("IPv6 地址格式错误")
        host = raw[1:end]
        rest = raw[end + 1:]
        if not rest.startswith(":"):
            raise ValueError("缺少端口")
        port_text = rest[1:]
    else:
        if ":" not in raw:
            raise ValueError("缺少端口")
        host, port_text = raw.rsplit(":", 1)
    host = host.strip()
    port_text = port_text.strip()
    if not host or not port_text.isdigit():
        raise ValueError("地址或端口非法")
    port = int(port_text)
    if not 0 < port < 65536:
        raise ValueError("端口越界")
    return host, port


def decodeBase64Text(text):
    """解码 base64 文本（兼容标准/URL-safe、缺少 padding、换行包裹），失败返回 "" """
    if text is None:
        return ""
    if isinstance(text, (bytes, bytearray)):
        try:
            text = bytes(text).decode("utf-8")
        except UnicodeDecodeError:
            text = bytes(text).decode("utf-8", "replace")
    compact = re.sub(r"\s+", "", str(text or "").strip())
    if not compact:
        return ""
    # 兼容 data URI 形式
    if compact.lower().startswith("data:") and "," in compact:
        compact = compact.split(",", 1)[1]
    compact = compact.rstrip("=")
    if not compact or not _BASE64_TEXT_RE.match(compact):
        return ""
    pad = (-len(compact)) % 4
    if pad == 3:
        # 长度 mod 4 为 1 的串不可能是合法 base64
        return ""
    padded = compact + "=" * pad
    try:
        raw = base64.urlsafe_b64decode(padded)
    except (binascii.Error, ValueError):
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return ""


def _buildTransport(network, host=None, path=None, service_name=None, header_type=None):
    """把分享链接/Clash 的网络参数映射为 sing-box transport（tcp 不返回 transport）"""
    net = str(network or "").strip().lower()
    host = str(host or "").strip()
    path = str(path or "").strip()
    service_name = str(service_name or "").strip()
    header_type = str(header_type or "").strip().lower()
    if net in ("", "tcp", "none"):
        if header_type in ("http", "h2"):
            net = "http"
        else:
            return None
    if net in ("ws", "websocket"):
        transport = {"type": "ws"}
        if path:
            transport["path"] = path
        if host:
            transport["headers"] = {"Host": host}
        return transport
    if net in ("grpc", "gun"):
        transport = {"type": "grpc"}
        name = service_name or path.lstrip("/")
        if name:
            transport["service_name"] = name
        return transport
    if net in ("http", "h2", "h2c"):
        transport = {"type": "http"}
        if host:
            transport["host"] = _splitCommaList(host)
        if path:
            transport["path"] = path
        return transport
    if net == "httpupgrade":
        transport = {"type": "httpupgrade"}
        if host:
            transport["host"] = host
        if path:
            transport["path"] = path
        return transport
    if net == "quic":
        return {"type": "quic"}
    return None


def _applyTls(outbound, enabled=False, server_name="", insecure=False,
              alpn=None, fingerprint="", reality=None):
    """为 outbound 挂上 sing-box tls 配置；未启用 tls 时原样返回"""
    if not enabled:
        return outbound
    tls = {"enabled": True}
    server_name = str(server_name or "").strip()
    if server_name:
        tls["server_name"] = server_name
    if insecure:
        tls["insecure"] = True
    alpn_list = _splitCommaList(alpn)
    if alpn_list:
        tls["alpn"] = alpn_list
    reality = reality or {}
    public_key = str(reality.get("public_key") or "").strip()
    short_id = str(reality.get("short_id") or "").strip()
    if public_key or short_id:
        reality_dict = {"enabled": True}
        if public_key:
            reality_dict["public_key"] = public_key
        if short_id:
            reality_dict["short_id"] = short_id
        tls["reality"] = reality_dict
        # reality 依赖 uTLS 指纹，未显式给出时用 chrome
        fingerprint = fingerprint or "chrome"
    fingerprint = str(fingerprint or "").strip()
    if fingerprint:
        tls["utls"] = {"enabled": True, "fingerprint": fingerprint}
    outbound["tls"] = tls
    return outbound


def _makeNode(name, kind, outbound, server, port):
    """构造 AirportNode，名称为空时用 类型-server:port 兜底"""
    text = str(name or "").strip()
    if not text:
        text = "%s-%s:%s" % (kind, server, port)
    return AirportNode(text, kind, outbound)


# ############################## 分享链接解析 ##############################

def _splitLinkUrl(link):
    """拆分 x://userinfo@host:port/path?query#name，返回
    (scheme, userinfo(已 unquote), server, port(int), query(dict), name(已 unquote))"""
    raw = str(link or "").strip()
    if "://" not in raw:
        raise ValueError("缺少协议前缀")
    scheme, rest = raw.split("://", 1)
    scheme = scheme.strip().lower()
    name = ""
    if "#" in rest:
        rest, fragment = rest.split("#", 1)
        name = unquote(fragment).strip()
    query_text = ""
    if "?" in rest:
        rest, query_text = rest.split("?", 1)
    rest = rest.split("/", 1)[0]
    query = parse_qs(query_text, keep_blank_values=True) if query_text else {}
    userinfo = ""
    if "@" in rest:
        userinfo, rest = rest.rsplit("@", 1)
        userinfo = unquote(userinfo).strip()
    server, port = _splitHostPort(rest)
    return scheme, userinfo, server, port, query, name


def _parseSsUserInfo(userinfo):
    """解析 ss 用户信息，返回 (method, password)；兼容明文与 base64 两种形式"""
    text = str(userinfo or "").strip()
    if not text:
        return "", ""
    if ":" in text:
        method, password = text.split(":", 1)
        return method.strip(), password
    decoded = decodeBase64Text(text)
    if ":" in decoded:
        method, password = decoded.split(":", 1)
        return method.strip(), password
    return "", ""


def _applySsPlugin(outbound, plugin_value):
    """ss 插件参数（obfs-local;obfs=http;obfs-host=...）转 sing-box plugin/plugin_opts"""
    parts = [part.strip() for part in str(plugin_value or "").split(";")]
    plugin = parts[0].strip() if parts else ""
    if not plugin:
        return outbound
    name = SS_PLUGIN_ALIAS.get(plugin.lower(), plugin)
    outbound["plugin"] = name
    option_text = ";".join(part for part in parts[1:] if part)
    if option_text:
        outbound["plugin_opts"] = option_text
    return outbound


def _parseSs(link):
    """解析 ss://（SIP002 userinfo base64/明文 与 旧版整体 base64 两种）"""
    body = str(link or "").strip()[len("ss://"):]
    name = ""
    if "#" in body:
        body, fragment = body.split("#", 1)
        name = unquote(fragment).strip()
    plugin_value = ""
    if "?" in body:
        body, query_text = body.split("?", 1)
        query = parse_qs(query_text, keep_blank_values=True)
        plugin_value = _qval(query, "plugin")
    body = body.strip()
    if "@" in body:
        userinfo, hostport = body.rsplit("@", 1)
        method, password = _parseSsUserInfo(unquote(userinfo))
        hostport = hostport.split("/", 1)[0].strip().rstrip("/")
        server, port = _splitHostPort(hostport)
    else:
        # 旧版：整段 base64(method:password@host:port)
        decoded = decodeBase64Text(body).strip()
        if "@" not in decoded:
            return None
        userinfo, hostport = decoded.rsplit("@", 1)
        method, password = _parseSsUserInfo(userinfo)
        hostport = hostport.split("/", 1)[0].strip().rstrip("/")
        server, port = _splitHostPort(hostport)
    if not method or not password:
        return None
    outbound = {
        "type": "shadowsocks",
        "server": server,
        "server_port": port,
        "method": method,
        "password": password,
    }
    if plugin_value:
        _applySsPlugin(outbound, plugin_value)
    return _makeNode(name, "shadowsocks", outbound, server, port)


def _parseVmess(link):
    """解析 vmess://（base64 JSON：v/ps/add/port/id/aid/net/type/host/path/tls/sni 等）"""
    body = str(link or "").strip()[len("vmess://"):].strip()
    if "#" in body:
        body = body.split("#", 1)[0].strip()
    decoded = decodeBase64Text(body)
    if not decoded:
        return None
    try:
        data = json.loads(decoded)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    server = str(data.get("add") or data.get("server") or "").strip()
    port = _toInt(data.get("port"))
    uuid = str(data.get("id") or data.get("uuid") or "").strip()
    if not server or not port or not uuid:
        return None
    outbound = {
        "type": "vmess",
        "server": server,
        "server_port": port,
        "uuid": uuid,
        "security": str(data.get("scy") or data.get("security") or "auto").strip() or "auto",
        "alter_id": _toInt(data.get("aid", data.get("alterId", 0)), 0) or 0,
    }
    network = str(data.get("net") or data.get("network") or "tcp").strip()
    header_type = str(data.get("type") or data.get("headerType") or "").strip()
    host = str(data.get("host") or "").strip()
    path = str(data.get("path") or "").strip()
    service_name = str(data.get("serviceName") or data.get("service_name") or "").strip()
    transport = _buildTransport(network, host=host, path=path,
                                service_name=service_name, header_type=header_type)
    if transport:
        outbound["transport"] = transport
    tls_value = str(data.get("tls") or "").strip().lower()
    if tls_value in ("tls", "reality", "xtls") or str(data.get("sni") or "").strip():
        reality = {}
        if tls_value == "reality":
            reality = {"public_key": data.get("pbk"), "short_id": data.get("sid")}
        _applyTls(
            outbound,
            enabled=True,
            server_name=_pickServerName(data.get("sni"), host, server),
            insecure=_toBool(data.get("allowInsecure") or data.get("insecure")
                             or data.get("skip-cert-verify")),
            alpn=_splitCommaList(data.get("alpn")),
            fingerprint=str(data.get("fp") or ""),
            reality=reality,
        )
    return _makeNode(str(data.get("ps") or ""), "vmess", outbound, server, port)


def _parseShareLink(link):
    """解析 trojan / vless / hysteria2 / socks / http(s) 分享链接"""
    scheme, userinfo, server, port, query, name = _splitLinkUrl(link)
    network = _qval(query, "type") or _qval(query, "network") or "tcp"
    header_type = _qval(query, "headerType") or _qval(query, "header-type")
    host = _qval(query, "host")
    path = _qval(query, "path")
    service_name = _qval(query, "serviceName") or _qval(query, "service_name")
    sni = _qval(query, "sni") or _qval(query, "peer") or _qval(query, "servername")
    security = (_qval(query, "security") or _qval(query, "tls")).lower()
    insecure = _toBool(_qval(query, "allowInsecure") or _qval(query, "insecure")
                       or _qval(query, "skip-cert-verify"))
    alpn = _splitCommaList(_qval(query, "alpn"))
    fingerprint = _qval(query, "fp") or _qval(query, "fingerprint")

    if scheme == "trojan":
        if not userinfo:
            return None
        outbound = {
            "type": "trojan",
            "server": server,
            "server_port": port,
            "password": userinfo,
        }
        transport = _buildTransport(network, host=host, path=path,
                                    service_name=service_name, header_type=header_type)
        if transport:
            outbound["transport"] = transport
        # trojan 默认启用 TLS，security=none 时退化为明文
        tls_enabled = security not in ("none", "0", "false")
        if tls_enabled:
            reality = {}
            if security == "reality":
                reality = {"public_key": _qval(query, "pbk"), "short_id": _qval(query, "sid")}
            _applyTls(
                outbound,
                enabled=True,
                server_name=_pickServerName(sni, host, server),
                insecure=insecure,
                alpn=alpn,
                fingerprint=fingerprint,
                reality=reality,
            )
        return _makeNode(name, "trojan", outbound, server, port)

    if scheme == "vless":
        if not userinfo:
            return None
        outbound = {
            "type": "vless",
            "server": server,
            "server_port": port,
            "uuid": userinfo,
        }
        flow = _qval(query, "flow")
        if flow:
            outbound["flow"] = flow
        transport = _buildTransport(network, host=host, path=path,
                                    service_name=service_name, header_type=header_type)
        if transport:
            outbound["transport"] = transport
        if security in ("tls", "xtls", "reality", "1", "true"):
            reality = {}
            if security == "reality":
                reality = {"public_key": _qval(query, "pbk"), "short_id": _qval(query, "sid")}
            _applyTls(
                outbound,
                enabled=True,
                server_name=_pickServerName(sni, host, server),
                insecure=insecure,
                alpn=alpn,
                fingerprint=fingerprint,
                reality=reality,
            )
        return _makeNode(name, "vless", outbound, server, port)

    if scheme in ("hysteria2", "hy2"):
        if not userinfo:
            return None
        outbound = {
            "type": "hysteria2",
            "server": server,
            "server_port": port,
            "password": userinfo,
        }
        obfs = _qval(query, "obfs")
        obfs_password = _qval(query, "obfs-password") or _qval(query, "obfs_password")
        if obfs:
            obfs_dict = {"type": obfs}
            if obfs_password:
                obfs_dict["password"] = obfs_password
            outbound["obfs"] = obfs_dict
        up = _parseMbps(_qval(query, "up") or _qval(query, "upmbps") or _qval(query, "up_mbps"))
        down = _parseMbps(_qval(query, "down") or _qval(query, "downmbps")
                          or _qval(query, "down_mbps"))
        if up:
            outbound["up_mbps"] = up
        if down:
            outbound["down_mbps"] = down
        # hysteria2 必须启用 TLS
        _applyTls(
            outbound,
            enabled=True,
            server_name=_pickServerName(sni, "", server),
            insecure=insecure,
            alpn=alpn or ["h3"],
            fingerprint=fingerprint,
        )
        return _makeNode(name, "hysteria2", outbound, server, port)

    if scheme in ("socks", "socks4", "socks4a", "socks5", "socks5h"):
        outbound = {
            "type": "socks",
            "server": server,
            "server_port": port,
            "version": "4" if scheme in ("socks4", "socks4a") else "5",
        }
        if userinfo:
            if ":" in userinfo:
                username, password = userinfo.split(":", 1)
                outbound["username"] = username
                outbound["password"] = password
            else:
                outbound["username"] = userinfo
        if insecure:
            _applyTls(outbound, enabled=True, server_name=_pickServerName(sni, "", server),
                      insecure=True)
        return _makeNode(name, "socks", outbound, server, port)

    if scheme in ("http", "https"):
        outbound = {
            "type": "http",
            "server": server,
            "server_port": port,
        }
        if userinfo:
            if ":" in userinfo:
                username, password = userinfo.split(":", 1)
                outbound["username"] = username
                outbound["password"] = password
            else:
                outbound["username"] = userinfo
        if scheme == "https" or insecure:
            _applyTls(outbound, enabled=True, server_name=_pickServerName(sni, "", server),
                      insecure=insecure, alpn=alpn, fingerprint=fingerprint)
        return _makeNode(name, "http", outbound, server, port)

    return None


def _parseLink(link):
    """解析单条分享链接，无法识别/非法时返回 None（不抛异常）"""
    text = str(link or "").strip()
    if not text or not _looksLikeLink(text):
        return None
    scheme = text.split("://", 1)[0].strip().lower()
    try:
        if scheme == "ss":
            return _parseSs(text)
        if scheme == "vmess":
            return _parseVmess(text)
        return _parseShareLink(text)
    except (ValueError, TypeError, KeyError, IndexError):
        return None


def _parseLinks(lines):
    """逐行解析分享链接并统计无效条数"""
    nodes = []
    invalid = 0
    for line in lines:
        text = str(line or "").strip()
        if not text or text.startswith(("#", ";", "//")):
            continue
        node = _parseLink(text)
        if node is None:
            invalid += 1
            continue
        nodes.append(node)
    if invalid:
        _logger.info("机场订阅链接解析：成功 %d 条，跳过 %d 条无效/不支持链接",
                     len(nodes), invalid)
    return nodes


# ############################## Clash YAML 解析 ##############################

def _clashTransportAndTls(outbound, proxy, tls_default=False):
    """把 Clash proxy 的 network/ws-opts/grpc-opts/tls/reality 等映射进 outbound"""
    network = str(proxy.get("network") or "tcp").strip().lower()
    host = ""
    path = ""
    service_name = ""
    if network in ("ws", "websocket"):
        ws_opts = proxy.get("ws-opts") or {}
        if isinstance(ws_opts, dict):
            path = str(ws_opts.get("path") or "")
            headers = ws_opts.get("headers") or {}
            if isinstance(headers, dict):
                for key, value in headers.items():
                    if str(key).lower() == "host":
                        host = str(value or "")
                        break
    elif network in ("grpc", "gun"):
        grpc_opts = proxy.get("grpc-opts") or {}
        if isinstance(grpc_opts, dict):
            service_name = str(grpc_opts.get("grpc-service-name")
                               or grpc_opts.get("serviceName") or "")
    elif network in ("h2", "http"):
        http_opts = proxy.get("http-opts") or {}
        if isinstance(http_opts, dict):
            path_value = http_opts.get("path")
            if isinstance(path_value, (list, tuple)):
                path = str(path_value[0]) if path_value else ""
            elif path_value:
                path = str(path_value)
            headers = http_opts.get("headers") or {}
            if isinstance(headers, dict):
                for key, value in headers.items():
                    if str(key).lower() == "host":
                        if isinstance(value, (list, tuple)):
                            host = str(value[0]) if value else ""
                        else:
                            host = str(value or "")
                        break
    transport = _buildTransport(network, host=host, path=path, service_name=service_name)
    if transport:
        outbound["transport"] = transport

    reality_opts = proxy.get("reality-opts") or {}
    reality = {}
    if isinstance(reality_opts, dict):
        reality = {
            "public_key": reality_opts.get("public-key") or reality_opts.get("public_key"),
            "short_id": reality_opts.get("short-id") or reality_opts.get("short_id"),
        }
    enabled = (_toBool(proxy.get("tls")) or tls_default
               or bool(str(reality.get("public_key") or "").strip())
               or bool(str(reality.get("short_id") or "").strip()))
    if not enabled:
        return outbound
    sni = proxy.get("servername") or proxy.get("sni") or proxy.get("server-name") or host
    server_name = _pickServerName(sni, host, proxy.get("server"))
    fingerprint = (proxy.get("client-fingerprint") or proxy.get("fingerprint")
                   or reality.get("fingerprint") or "")
    _applyTls(
        outbound,
        enabled=True,
        server_name=server_name,
        insecure=_toBool(proxy.get("skip-cert-verify")),
        alpn=_splitCommaList(proxy.get("alpn")),
        fingerprint=str(fingerprint or ""),
        reality=reality,
    )
    return outbound


def _clashSsPlugin(proxy):
    """Clash ss plugin/plugin-opts -> (sing-box plugin, plugin_opts)"""
    plugin = str(proxy.get("plugin") or "").strip()
    if not plugin:
        return "", ""
    name = SS_PLUGIN_ALIAS.get(plugin.lower(), plugin)
    options = proxy.get("plugin-opts") or {}
    parts = []
    if isinstance(options, dict):
        if name == "obfs-local":
            mode = str(options.get("mode") or "http").strip() or "http"
            parts.append("obfs=%s" % mode)
            obfs_host = str(options.get("host") or "").strip()
            if obfs_host:
                parts.append("obfs-host=%s" % obfs_host)
        else:
            for key, value in options.items():
                if value is True:
                    parts.append(str(key))
                elif value not in (None, False, ""):
                    parts.append("%s=%s" % (key, value))
    return name, ";".join(parts)


def _clashProxyToNode(proxy, kind):
    """Clash 单条 proxy 转 AirportNode；kind 为映射后的 sing-box 类型，失败返回 None"""
    if not isinstance(proxy, dict):
        return None
    server = str(proxy.get("server") or "").strip()
    port = _toInt(proxy.get("port"))
    if not server or not port or not 0 < port < 65536:
        return None
    name = proxy.get("name")

    if kind == "shadowsocks":
        method = str(proxy.get("cipher") or proxy.get("method") or "").strip()
        password = str(proxy.get("password") or "")
        if not method or not password:
            return None
        outbound = {
            "type": "shadowsocks",
            "server": server,
            "server_port": port,
            "method": method,
            "password": password,
        }
        plugin, plugin_opts = _clashSsPlugin(proxy)
        if plugin:
            outbound["plugin"] = plugin
            if plugin_opts:
                outbound["plugin_opts"] = plugin_opts
        return _makeNode(name, "shadowsocks", outbound, server, port)

    if kind == "vmess":
        uuid = str(proxy.get("uuid") or "").strip()
        if not uuid:
            return None
        alter_id = _toInt(proxy.get("alterId", proxy.get("alter-id", 0)), 0) or 0
        outbound = {
            "type": "vmess",
            "server": server,
            "server_port": port,
            "uuid": uuid,
            "security": str(proxy.get("cipher") or "auto").strip() or "auto",
            "alter_id": alter_id,
        }
        _clashTransportAndTls(outbound, proxy)
        return _makeNode(name, "vmess", outbound, server, port)

    if kind == "trojan":
        password = str(proxy.get("password") or "")
        if not password:
            return None
        outbound = {
            "type": "trojan",
            "server": server,
            "server_port": port,
            "password": password,
        }
        # trojan 未显式声明 tls 时默认启用
        _clashTransportAndTls(outbound, proxy, tls_default=proxy.get("tls") is None)
        return _makeNode(name, "trojan", outbound, server, port)

    if kind == "vless":
        uuid = str(proxy.get("uuid") or "").strip()
        if not uuid:
            return None
        outbound = {
            "type": "vless",
            "server": server,
            "server_port": port,
            "uuid": uuid,
        }
        flow = str(proxy.get("flow") or "").strip()
        if flow:
            outbound["flow"] = flow
        _clashTransportAndTls(outbound, proxy)
        return _makeNode(name, "vless", outbound, server, port)

    if kind == "hysteria2":
        password = str(proxy.get("password") or proxy.get("auth") or "")
        if not password:
            return None
        outbound = {
            "type": "hysteria2",
            "server": server,
            "server_port": port,
            "password": password,
        }
        obfs = str(proxy.get("obfs") or "").strip()
        if obfs:
            obfs_dict = {"type": obfs}
            obfs_password = proxy.get("obfs-password") or proxy.get("obfs_password")
            if obfs_password:
                obfs_dict["password"] = str(obfs_password)
            outbound["obfs"] = obfs_dict
        up = _parseMbps(proxy.get("up") or proxy.get("up-speed") or proxy.get("upSpeed"))
        down = _parseMbps(proxy.get("down") or proxy.get("down-speed")
                          or proxy.get("downSpeed"))
        if up:
            outbound["up_mbps"] = up
        if down:
            outbound["down_mbps"] = down
        sni = proxy.get("sni") or proxy.get("servername") or proxy.get("server-name")
        _applyTls(
            outbound,
            enabled=True,
            server_name=_pickServerName(sni, "", server),
            insecure=_toBool(proxy.get("skip-cert-verify")),
            alpn=_splitCommaList(proxy.get("alpn")) or ["h3"],
            fingerprint=str(proxy.get("fingerprint") or ""),
        )
        return _makeNode(name, "hysteria2", outbound, server, port)

    if kind == "socks":
        outbound = {
            "type": "socks",
            "server": server,
            "server_port": port,
            "version": "5",
        }
        username = proxy.get("username")
        if username not in (None, ""):
            outbound["username"] = str(username)
        password = proxy.get("password")
        if password not in (None, ""):
            outbound["password"] = str(password)
        if _toBool(proxy.get("tls")):
            _applyTls(outbound, enabled=True,
                      server_name=_pickServerName(proxy.get("sni"), "", server),
                      insecure=_toBool(proxy.get("skip-cert-verify")))
        return _makeNode(name, "socks", outbound, server, port)

    if kind == "http":
        outbound = {
            "type": "http",
            "server": server,
            "server_port": port,
        }
        username = proxy.get("username")
        if username not in (None, ""):
            outbound["username"] = str(username)
        password = proxy.get("password")
        if password not in (None, ""):
            outbound["password"] = str(password)
        if _toBool(proxy.get("tls")):
            _applyTls(outbound, enabled=True,
                      server_name=_pickServerName(proxy.get("sni")
                                                  or proxy.get("servername"), "", server),
                      insecure=_toBool(proxy.get("skip-cert-verify")),
                      alpn=_splitCommaList(proxy.get("alpn")))
        return _makeNode(name, "http", outbound, server, port)

    return None


def _parseClash(text):
    """解析 Clash YAML（需 mapping 含 proxies 列表）；不是 Clash 配置时返回 None"""
    source = str(text or "")
    if "proxies" not in source:
        return None
    try:
        data = yaml.safe_load(source)
    except (yaml.YAMLError, ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    proxies = data.get("proxies")
    if not isinstance(proxies, list):
        return None
    nodes = []
    unknown = 0
    invalid = 0
    for proxy in proxies:
        if not isinstance(proxy, dict):
            invalid += 1
            continue
        clash_type = str(proxy.get("type") or "").strip().lower()
        kind = CLASH_TYPE_MAP.get(clash_type)
        if not kind:
            unknown += 1
            continue
        node = _clashProxyToNode(proxy, kind)
        if node is None:
            invalid += 1
            continue
        nodes.append(node)
    if unknown or invalid:
        _logger.info("Clash 订阅解析：成功 %d 个节点，跳过未知类型 %d 个、无效 %d 个",
                     len(nodes), unknown, invalid)
    return nodes


# ############################## sing-box JSON 解析 ##############################

def _singboxOutboundToNode(outbound):
    """sing-box 单条 outbound 转 AirportNode；缺少 server/server_port 时返回 None"""
    if not isinstance(outbound, dict):
        return None
    kind = str(outbound.get("type") or "").strip().lower()
    if not kind:
        return None
    server = str(outbound.get("server") or "").strip()
    port = _toInt(outbound.get("server_port"))
    if not server or not port or not 0 < port < 65536:
        return None
    payload = copy.deepcopy(outbound)
    payload.pop("tag", None)
    payload["server_port"] = port
    return _makeNode(str(outbound.get("tag") or ""), kind, payload, server, port)


def _parseSingbox(data):
    """解析 sing-box JSON（dict 含 outbounds，或 outbound 列表）"""
    if isinstance(data, dict):
        outbounds = data.get("outbounds")
        if isinstance(outbounds, list):
            candidates = outbounds
        elif data.get("type") and (data.get("server") or data.get("tag")):
            # 容忍单个 outbound 字典
            candidates = [data]
        else:
            return None
    elif isinstance(data, list):
        if not any(isinstance(item, dict) and item.get("type") for item in data):
            return None
        candidates = data
    else:
        return None
    nodes = []
    ignored = 0
    invalid = 0
    for outbound in candidates:
        kind = ""
        if isinstance(outbound, dict):
            kind = str(outbound.get("type") or "").strip().lower()
        if kind in SKIP_OUTBOUND_TYPES:
            ignored += 1
            continue
        node = _singboxOutboundToNode(outbound)
        if node is None:
            invalid += 1
            continue
        nodes.append(node)
    if ignored or invalid:
        _logger.info("sing-box 订阅解析：成功 %d 个节点，忽略 %d 个内置出站、跳过 %d 个无效 outbound",
                     len(nodes), ignored, invalid)
    return nodes


def _parseStructured(text):
    """尝试解析 JSON / Clash YAML；无法识别时返回 None"""
    stripped = str(text or "").strip()
    if not stripped:
        return None
    if stripped[0] in ("{", "["):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if data is not None:
            nodes = _parseSingbox(data)
            if nodes is not None:
                return nodes
    if "proxies" in stripped:
        nodes = _parseClash(stripped)
        if nodes is not None:
            return nodes
    return None


# ############################## 去重与总入口 ##############################

def _dedupNodes(nodes):
    """按 AirportNode.key() 去重，保留第一个出现的节点"""
    result = []
    seen = set()
    duplicate = 0
    for node in nodes:
        try:
            node_key = node.key()
        except (TypeError, ValueError):
            node_key = None
        if node_key is not None:
            if node_key in seen:
                duplicate += 1
                continue
            seen.add(node_key)
        result.append(node)
    if duplicate:
        _logger.info("机场订阅去重：保留 %d 个节点，跳过重复 %d 个", len(result), duplicate)
    return result


def parseSubscription(content):
    """解析订阅内容，自动识别 sing-box JSON / Clash YAML / base64 链接列表 / 纯文本链接"""
    text = _normalizeContent(content)
    if not text:
        return []

    nodes = _parseStructured(text)
    if nodes is not None:
        return _dedupNodes(nodes)

    lines = _splitLines(text)
    if lines and _looksLikeLink(lines[0]):
        return _dedupNodes(_parseLinks(lines))

    # 首行不是协议链接：最多再尝试两层 base64（部分机场会对 Clash/链接列表再包一层 base64）
    decoded = text
    for _ in range(2):
        candidate = decodeBase64Text(decoded).strip()
        if not candidate or candidate == decoded:
            break
        decoded = candidate
        nodes = _parseStructured(decoded)
        if nodes is not None:
            return _dedupNodes(nodes)
        decoded_lines = _splitLines(decoded)
        # 解码后允许前面有注释/空行，只要含有协议链接就按链接列表解析
        if any(_looksLikeLink(line) for line in decoded_lines):
            nodes = _parseLinks(decoded_lines)
            if nodes:
                return _dedupNodes(nodes)

    # 兜底：按原始文本逐行解析（无效行会被跳过并统计）
    return _dedupNodes(_parseLinks(_splitLines(text)))


# ############################## 订阅下载 / 缓存 ##############################

def _responseText(response):
    """兼容 requests 响应与 mock 响应，取出文本内容"""
    text = getattr(response, "text", "") or ""
    if not str(text).strip():
        content = getattr(response, "content", b"") or b""
        if isinstance(content, (bytes, bytearray)):
            text = bytes(content).decode("utf-8", "replace")
    return str(text)


def _downloadSubscription(url, timeout):
    """下载订阅（失败重试 1 次），成功返回文本，失败返回 "" """
    headers = dict(REQUEST_HEADERS)
    for attempt in range(2):
        try:
            response = requests.get(url, headers=headers, timeout=timeout, verify=False)
        except requests.RequestException as exc:
            _logger.warning("下载机场订阅失败（第 %d/2 次）：%s", attempt + 1, exc)
            continue
        except Exception as exc:  # 防御性兜底，避免第三方实现/异常导致解析中断
            _logger.warning("下载机场订阅异常（第 %d/2 次）：%s", attempt + 1, exc)
            continue
        status = _toInt(getattr(response, "status_code", 0), 0) or 0
        if 200 <= status < 300:
            text = _responseText(response)
            if text.strip():
                return text
            _logger.warning("下载机场订阅失败（第 %d/2 次）：响应内容为空", attempt + 1)
        else:
            _logger.warning("下载机场订阅失败（第 %d/2 次）：HTTP %s", attempt + 1, status)
    return ""


def _readSubscriptionFile(path):
    """读取本地订阅缓存文件，失败返回 "" """
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as file_obj:
            return file_obj.read()
    except OSError as exc:
        _logger.info("读取本地机场订阅失败：%s", exc)
        return ""


def _writeSubscriptionFile(path, text):
    """把下载到的订阅写入缓存文件（目录自动创建），失败只记日志"""
    try:
        target = os.path.abspath(os.path.expanduser(str(path)))
        directory = os.path.dirname(target)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as file_obj:
            file_obj.write(text)
    except OSError as exc:
        _logger.warning("缓存机场订阅失败：%s", exc)


def fetchSubscription(url=None, file=None, timeout=15):
    """获取订阅内容：优先 URL 下载（成功则写缓存文件），失败/为空时回退读取 file"""
    url = str(url or "").strip()
    file = str(file or "").strip()
    timeout_value = timeout if isinstance(timeout, (int, float)) and timeout > 0 else 15
    text = ""
    if url:
        text = _downloadSubscription(url, timeout_value)
        if text and file:
            _writeSubscriptionFile(file, text)
    if not text and file:
        text = _readSubscriptionFile(file)
    return text
