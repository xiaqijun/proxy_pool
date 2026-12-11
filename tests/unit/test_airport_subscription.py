# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_airport_subscription.py
   Description :   机场订阅解析单元测试（sing-box JSON / Clash YAML / base64 /
                   纯文本分享链接；ss、vmess、trojan、vless、hysteria2、socks、http）
   Author :        JHao
   date：          2026/12/11
-------------------------------------------------
   Change Activity:
                   2026/12/11: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

import base64
import json
from urllib.parse import quote
from unittest.mock import MagicMock, patch

import pytest
import requests

from airport.subscription import (
    AirportNode,
    decodeBase64Text,
    fetchSubscription,
    parseSubscription,
)

SS_USERINFO = "aes-256-gcm:secret-password"
UUID = "11111111-2222-3333-4444-555555555555"


# ############################## 构造订阅数据的辅助函数 ##############################

def _b64(text):
    """标准 base64 编码并去掉 padding"""
    return base64.b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def _b64_urlsafe(text):
    """URL-safe base64 编码并去掉 padding"""
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def make_vmess_link(**overrides):
    """构造 vmess:// 分享链接"""
    data = {
        "v": "2",
        "ps": "VMESS-WS",
        "add": "vmess.example.com",
        "port": "443",
        "id": UUID,
        "aid": "0",
        "scy": "auto",
        "net": "ws",
        "type": "none",
        "host": "cdn.example.com",
        "path": "/vmess",
        "tls": "tls",
        "sni": "vmess.example.com",
    }
    data.update(overrides)
    return "vmess://" + _b64(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def make_ss_link(method="aes-256-gcm", password="secret-password",
                 server="1.2.3.4", port=8388, name="", query="", use_base64=True):
    """构造 ss:// 链接（SIP002 或明文 userinfo）"""
    if use_base64:
        userinfo = _b64("%s:%s" % (method, password))
    else:
        userinfo = "%s:%s" % (method, password)
    link = "ss://%s@%s:%s" % (userinfo, server, port)
    if query:
        link += "/?" + query
    if name:
        link += "#" + quote(name)
    return link


def make_ss_legacy_link(method="aes-256-gcm", password="secret-password",
                        server="5.6.7.8", port=1234, name=""):
    """构造旧版 ss://base64(method:password@host:port) 链接"""
    body = "%s:%s@%s:%s" % (method, password, server, port)
    link = "ss://" + _b64(body)
    if name:
        link += "#" + quote(name)
    return link


def make_vless_link(server="vless.example.com", port=443, uuid=UUID,
                    name="VLESS-REALITY", query=""):
    """构造 vless:// 链接"""
    return "vless://%s@%s:%s?%s#%s" % (uuid, server, port, query, quote(name))


def make_trojan_link(server="trojan.example.com", port=443,
                     password="pass@word:123", name="TROJAN-WS", query=""):
    """构造 trojan:// 链接"""
    return "trojan://%s@%s:%s?%s#%s" % (quote(password, safe=""),
                                        server, port, query, quote(name))


def make_hysteria2_link(server="hy.example.com", port=8443,
                        password="hy2-password", name="HY2", query="", scheme="hysteria2"):
    """构造 hysteria2:// 或 hy2:// 链接"""
    return "%s://%s@%s:%s?%s#%s" % (scheme, quote(password, safe=""),
                                    server, port, query, quote(name))


def make_singbox_json():
    """构造 sing-box JSON 订阅（含应被跳过的内置 outbound 与未知但有效的 outbound）"""
    return json.dumps({
        "log": {"level": "info"},
        "outbounds": [
            {"type": "selector", "tag": "select", "outbounds": ["ss-1", "direct"]},
            {"type": "direct", "tag": "direct"},
            {"type": "block", "tag": "block"},
            {"type": "dns", "tag": "dns-out"},
            {"type": "urltest", "tag": "auto", "outbounds": ["ss-1"]},
            {
                "type": "shadowsocks",
                "tag": "ss-1",
                "server": "1.1.1.1",
                "server_port": "8388",
                "method": "aes-128-gcm",
                "password": "ss-pass",
            },
            {
                "type": "vmess",
                "tag": "vmess-1",
                "server": "2.2.2.2",
                "server_port": 443,
                "uuid": UUID,
                "tls": {"enabled": True},
                "transport": {"type": "ws", "path": "/ws"},
            },
            {
                "type": "anytls",
                "tag": "anytls-1",
                "server": "3.3.3.3",
                "server_port": 8443,
                "password": "any-pass",
            },
        ],
    }, ensure_ascii=False)


def make_clash_yaml():
    """构造 Clash YAML 订阅（覆盖 7 种支持类型 + 1 种未知类型）"""
    return """
mixed-port: 7890
allow-lan: false
proxies:
  - name: SS-01
    type: ss
    server: ss.example.com
    port: 8388
    cipher: aes-256-gcm
    password: ss-pass
    plugin: obfs
    plugin-opts:
      mode: http
      host: bing.com
  - name: VMESS-WS
    type: vmess
    server: vmess.example.com
    port: 443
    uuid: %s
    alterId: 2
    cipher: auto
    network: ws
    tls: true
    servername: vmess.example.com
    ws-opts:
      path: /vmess
      headers:
        Host: cdn.example.com
  - name: TROJAN-01
    type: trojan
    server: trojan.example.com
    port: 443
    password: trojan-pass
    sni: trojan.example.com
    skip-cert-verify: true
  - name: VLESS-GRPC
    type: vless
    server: vless.example.com
    port: 443
    uuid: %s
    network: grpc
    tls: true
    servername: vless.example.com
    grpc-opts:
      grpc-service-name: grpcsvc
  - name: HY2-01
    type: hysteria2
    server: hy.example.com
    port: 8443
    password: hy-pass
    sni: hy.example.com
    skip-cert-verify: true
    obfs: salamander
    obfs-password: obfspass
    up: "50 Mbps"
    down: 100
  - name: SOCKS-01
    type: socks5
    server: sock.example.com
    port: 1080
    username: sock-user
    password: sock-pass
  - name: HTTP-01
    type: http
    server: http.example.com
    port: 8080
    username: http-user
    password: http-pass
  - name: UNSUPPORTED
    type: tuic
    server: tuic.example.com
    port: 443
    uuid: %s
""" % (UUID, UUID, UUID)


# ############################## fixtures ##############################

@pytest.fixture
def ss_sip002_link():
    """SIP002 ss 链接（userinfo 为 base64，名称含中文与分隔符）"""
    return make_ss_link(name="香港 01/测试")


@pytest.fixture
def vmess_ws_link():
    """vmess ws+tls 分享链接"""
    return make_vmess_link()


@pytest.fixture
def link_list_text():
    """纯文本多协议链接列表"""
    return "\n".join([
        "# 机场订阅（注释行应被忽略）",
        make_ss_link(name="SS-01"),
        "",
        make_vmess_link(),
        make_trojan_link(query="sni=trojan.example.com&allowInsecure=1"),
        make_vless_link(query="security=tls&sni=vless.example.com&type=ws&path=%2Fvl&host=cdn.example.com"),
        make_hysteria2_link(query="sni=hy.example.com&insecure=1&obfs=salamander&obfs-password=ob"),
        "socks5://sock-user:sock-pass@1.2.3.4:1080#SOCKS-01",
        "https://http-user:http-pass@http.example.com:443#HTTP-01",
    ])


@pytest.fixture
def singbox_json_text():
    """sing-box JSON 订阅文本"""
    return make_singbox_json()


@pytest.fixture
def clash_yaml_text():
    """Clash YAML 订阅文本"""
    return make_clash_yaml()


def mock_response(text="", status_code=200, content=b""):
    """构造 requests 响应的 mock"""
    response = MagicMock()
    response.text = text
    response.status_code = status_code
    response.content = content
    return response


# ############################## decodeBase64Text ##############################

class TestDecodeBase64Text(object):

    def test_standard_base64_with_padding(self):
        assert decodeBase64Text("aGVsbG8gd29ybGQ=") == "hello world"

    def test_urlsafe_base64(self):
        # "\ufffd" 的 base64 含 +，urlsafe 版本含 -
        assert decodeBase64Text("77+9") == "\ufffd"
        assert decodeBase64Text("77-9") == "\ufffd"

    def test_missing_padding(self):
        assert decodeBase64Text("aGVsbG8gd29ybGQ") == "hello world"

    def test_line_wrapped_text(self):
        encoded = base64.b64encode("ss://example".encode("utf-8")).decode("ascii")
        wrapped = "\n".join(encoded[i:i + 8] for i in range(0, len(encoded), 8))
        assert decodeBase64Text(wrapped) == "ss://example"

    def test_data_uri_prefix(self):
        assert decodeBase64Text("data:text/plain;base64,aGVsbG8=") == "hello"

    @pytest.mark.parametrize("bad", ["", None, "   ", "not base64!!", "a", "%%%%"])
    def test_invalid_returns_empty(self, bad):
        assert decodeBase64Text(bad) == ""

    def test_bytes_input(self):
        assert decodeBase64Text(b"aGVsbG8=") == "hello"


# ############################## AirportNode ##############################

class TestAirportNode(object):

    def test_attributes_and_to_dict(self):
        node = AirportNode("HK-01", "shadowsocks", {
            "type": "shadowsocks",
            "server": "1.2.3.4",
            "server_port": 8388,
            "method": "aes-256-gcm",
            "password": "pw",
        })
        assert node.name == "HK-01"
        assert node.type == "shadowsocks"
        assert node.outbound["server"] == "1.2.3.4"
        assert "tag" not in node.outbound
        data = node.toDict()
        assert set(data) == {"name", "type", "outbound"}
        assert data["name"] == "HK-01"
        assert data["type"] == "shadowsocks"
        assert data["outbound"]["password"] == "pw"

    def test_to_dict_returns_copy(self):
        node = AirportNode("HK-01", "vmess", {"type": "vmess", "server": "1.2.3.4",
                                              "server_port": 443, "uuid": "u"})
        data = node.toDict()
        data["outbound"]["server"] = "9.9.9.9"
        assert node.outbound["server"] == "1.2.3.4"

    def test_name_is_cleaned(self):
        node = AirportNode("US/01:节点\tA", "socks", {})
        assert node.name == "US_01_节点_A"

    def test_empty_name_fallback(self):
        assert AirportNode("", "ss", {}).name == "node"
        assert AirportNode(None, "ss", {}).name == "node"

    def test_key_dedup(self):
        first = AirportNode("A", "shadowsocks", {
            "type": "shadowsocks", "server": "1.2.3.4", "server_port": 8388,
            "method": "aes-256-gcm", "password": "pw",
        })
        second = AirportNode("B", "shadowsocks", {
            "type": "shadowsocks", "server": "1.2.3.4", "server_port": 8388,
            "method": "aes-256-gcm", "password": "pw",
        })
        other = AirportNode("C", "shadowsocks", {
            "type": "shadowsocks", "server": "1.2.3.4", "server_port": 8389,
            "method": "aes-256-gcm", "password": "pw",
        })
        assert first.key() == second.key()
        assert first.key() != other.key()


# ############################## ss:// ##############################

class TestSsLinks(object):

    def test_sip002_base64_userinfo(self, ss_sip002_link):
        nodes = parseSubscription(ss_sip002_link)
        assert len(nodes) == 1
        node = nodes[0]
        assert node.type == "shadowsocks"
        assert node.name == "香港 01_测试"
        assert node.outbound == {
            "type": "shadowsocks",
            "server": "1.2.3.4",
            "server_port": 8388,
            "method": "aes-256-gcm",
            "password": "secret-password",
        }

    def test_sip002_plain_userinfo(self):
        nodes = parseSubscription(make_ss_link(use_base64=False, name="PLAIN"))
        assert len(nodes) == 1
        assert nodes[0].outbound["method"] == "aes-256-gcm"
        assert nodes[0].outbound["password"] == "secret-password"

    def test_legacy_whole_base64(self):
        nodes = parseSubscription(make_ss_legacy_link(name="LEGACY"))
        assert len(nodes) == 1
        outbound = nodes[0].outbound
        assert outbound["server"] == "5.6.7.8"
        assert outbound["server_port"] == 1234
        assert outbound["method"] == "aes-256-gcm"
        assert outbound["password"] == "secret-password"

    def test_plugin_mapping(self):
        query = "plugin=%s" % quote("obfs-local;obfs=http;obfs-host=bing.com", safe="")
        nodes = parseSubscription(make_ss_link(name="PLUGIN", query=query))
        assert len(nodes) == 1
        outbound = nodes[0].outbound
        assert outbound["plugin"] == "obfs-local"
        assert outbound["plugin_opts"] == "obfs=http;obfs-host=bing.com"

    def test_ipv6_server(self):
        userinfo = _b64("aes-256-gcm:pw")
        nodes = parseSubscription("ss://%s@[2001:db8::1]:8388#V6" % userinfo)
        assert len(nodes) == 1
        assert nodes[0].outbound["server"] == "2001:db8::1"
        assert nodes[0].outbound["server_port"] == 8388

    def test_invalid_ss_ignored(self):
        assert parseSubscription("ss://") == []
        assert parseSubscription("ss://not-base64-userinfo@1.2.3.4:8388") == []
        assert parseSubscription("ss://" + _b64("no-password@1.2.3.4:8388")) == []


# ############################## vmess:// ##############################

class TestVmessLinks(object):

    def test_ws_tls(self, vmess_ws_link):
        nodes = parseSubscription(vmess_ws_link)
        assert len(nodes) == 1
        node = nodes[0]
        assert node.type == "vmess"
        assert node.name == "VMESS-WS"
        outbound = node.outbound
        assert outbound["server"] == "vmess.example.com"
        assert outbound["server_port"] == 443
        assert outbound["uuid"] == UUID
        assert outbound["security"] == "auto"
        assert outbound["alter_id"] == 0
        assert outbound["transport"] == {
            "type": "ws",
            "path": "/vmess",
            "headers": {"Host": "cdn.example.com"},
        }
        assert outbound["tls"] == {
            "enabled": True,
            "server_name": "vmess.example.com",
        }

    def test_grpc_insecure_and_alter_id(self):
        link = make_vmess_link(
            ps="VMESS-GRPC", add="2.2.2.2", port=2053, aid="3", net="grpc",
            path="grpcsvc", tls="tls", allowInsecure=1,
        )
        nodes = parseSubscription(link)
        assert len(nodes) == 1
        outbound = nodes[0].outbound
        assert outbound["alter_id"] == 3
        assert outbound["transport"] == {"type": "grpc", "service_name": "grpcsvc"}
        assert outbound["tls"]["insecure"] is True

    def test_without_tls(self):
        link = make_vmess_link(ps="VMESS-TCP", tls="", sni="", net="tcp", type="none")
        nodes = parseSubscription(link)
        assert len(nodes) == 1
        assert "tls" not in nodes[0].outbound
        assert "transport" not in nodes[0].outbound

    @pytest.mark.parametrize("bad", [
        "vmess://",
        "vmess://not-base64",
        "vmess://" + _b64('{"add": "1.2.3.4", "port": 443}'),
        "vmess://" + _b64('[1, 2, 3]'),
    ])
    def test_invalid_vmess_ignored(self, bad):
        assert parseSubscription(bad) == []


# ############################## trojan/vless/hysteria2/socks/http ##############################

class TestShareLinks(object):

    def test_trojan_ws(self):
        link = make_trojan_link(
            password="pass@word:123",
            query="sni=trojan.example.com&type=ws&path=%2Fws&host=cdn.example.com"
                  "&allowInsecure=1",
        )
        nodes = parseSubscription(link)
        assert len(nodes) == 1
        node = nodes[0]
        assert node.type == "trojan"
        outbound = node.outbound
        assert outbound["password"] == "pass@word:123"
        assert outbound["transport"] == {
            "type": "ws",
            "path": "/ws",
            "headers": {"Host": "cdn.example.com"},
        }
        assert outbound["tls"]["enabled"] is True
        assert outbound["tls"]["server_name"] == "trojan.example.com"
        assert outbound["tls"]["insecure"] is True

    def test_vless_reality(self):
        link = make_vless_link(
            query="security=reality&sni=vless.example.com&pbk=PUBLICKEY&sid=abcd"
                  "&fp=chrome&flow=xtls-rprx-vision&type=tcp",
        )
        nodes = parseSubscription(link)
        assert len(nodes) == 1
        outbound = nodes[0].outbound
        assert outbound["uuid"] == UUID
        assert outbound["flow"] == "xtls-rprx-vision"
        assert outbound["tls"]["server_name"] == "vless.example.com"
        assert outbound["tls"]["reality"] == {
            "enabled": True,
            "public_key": "PUBLICKEY",
            "short_id": "abcd",
        }
        assert outbound["tls"]["utls"] == {"enabled": True, "fingerprint": "chrome"}

    def test_vless_ws_tls(self):
        link = make_vless_link(
            name="VLESS-WS",
            query="security=tls&sni=vless.example.com&type=ws&path=%2Fvl&host=cdn.example.com",
        )
        nodes = parseSubscription(link)
        assert len(nodes) == 1
        outbound = nodes[0].outbound
        assert outbound["transport"]["type"] == "ws"
        assert outbound["transport"]["path"] == "/vl"
        assert outbound["tls"]["enabled"] is True

    def test_hysteria2_with_obfs(self):
        link = make_hysteria2_link(
            query="sni=hy.example.com&insecure=1&obfs=salamander&obfs-password=obfspass"
                  "&alpn=h3&up=50&down=100",
        )
        nodes = parseSubscription(link)
        assert len(nodes) == 1
        node = nodes[0]
        assert node.type == "hysteria2"
        outbound = node.outbound
        assert outbound["password"] == "hy2-password"
        assert outbound["obfs"] == {"type": "salamander", "password": "obfspass"}
        assert outbound["up_mbps"] == 50
        assert outbound["down_mbps"] == 100
        assert outbound["tls"]["enabled"] is True
        assert outbound["tls"]["insecure"] is True
        assert outbound["tls"]["alpn"] == ["h3"]

    def test_hy2_alias(self):
        link = make_hysteria2_link(scheme="hy2", query="sni=hy2.example.com")
        nodes = parseSubscription(link)
        assert len(nodes) == 1
        assert nodes[0].type == "hysteria2"
        assert nodes[0].outbound["tls"]["server_name"] == "hy2.example.com"

    def test_socks5_with_auth(self):
        nodes = parseSubscription("socks5://sock-user:sock-pass@1.2.3.4:1080#SOCKS")
        assert len(nodes) == 1
        node = nodes[0]
        assert node.type == "socks"
        assert node.outbound == {
            "type": "socks",
            "server": "1.2.3.4",
            "server_port": 1080,
            "version": "5",
            "username": "sock-user",
            "password": "sock-pass",
        }

    def test_socks4_version(self):
        nodes = parseSubscription("socks4://1.2.3.4:1080#SOCKS4")
        assert len(nodes) == 1
        assert nodes[0].outbound["version"] == "4"

    def test_http_proxy(self):
        nodes = parseSubscription("http://1.2.3.4:8080#HTTP")
        assert len(nodes) == 1
        outbound = nodes[0].outbound
        assert outbound == {"type": "http", "server": "1.2.3.4", "server_port": 8080}
        assert "tls" not in outbound

    def test_https_proxy_has_tls(self):
        nodes = parseSubscription("https://http-user:http-pass@http.example.com:443#HTTPS")
        assert len(nodes) == 1
        outbound = nodes[0].outbound
        assert outbound["username"] == "http-user"
        assert outbound["password"] == "http-pass"
        assert outbound["tls"] == {"enabled": True, "server_name": "http.example.com"}

    @pytest.mark.parametrize("bad", [
        "trojan://@1.2.3.4:443",
        "trojan://password@1.2.3.4:99999",
        "vless://uuid@1.2.3.4",
        "hysteria2://1.2.3.4:443",
        "socks5://1.2.3.4:99999",
        "http://:80",
        "://missing-scheme",
    ])
    def test_invalid_links_ignored(self, bad):
        assert parseSubscription(bad) == []


# ############################## 订阅格式识别 ##############################

class TestSubscriptionFormats(object):

    def test_plain_text_links(self, link_list_text):
        nodes = parseSubscription(link_list_text)
        assert len(nodes) == 7
        names = [node.name for node in nodes]
        assert names == ["SS-01", "VMESS-WS", "TROJAN-WS", "VLESS-REALITY",
                         "HY2", "SOCKS-01", "HTTP-01"]
        assert [node.type for node in nodes] == [
            "shadowsocks", "vmess", "trojan", "vless", "hysteria2", "socks", "http",
        ]

    def test_base64_link_list(self, link_list_text):
        content = base64.b64encode(link_list_text.encode("utf-8")).decode("ascii")
        nodes = parseSubscription(content)
        assert len(nodes) == 7
        assert nodes[0].name == "SS-01"

    def test_base64_urlsafe_no_padding(self, link_list_text):
        content = _b64_urlsafe(link_list_text)
        nodes = parseSubscription(content)
        assert len(nodes) == 7

    def test_bytes_content(self, link_list_text):
        nodes = parseSubscription(link_list_text.encode("utf-8"))
        assert len(nodes) == 7

    def test_base64_clash_yaml(self, clash_yaml_text):
        content = _b64(clash_yaml_text)
        nodes = parseSubscription(content)
        assert len(nodes) == 7
        assert nodes[0].name == "SS-01"

    def test_singbox_json(self, singbox_json_text):
        nodes = parseSubscription(singbox_json_text)
        assert len(nodes) == 3
        names = [node.name for node in nodes]
        assert names == ["ss-1", "vmess-1", "anytls-1"]
        for node in nodes:
            assert "tag" not in node.outbound
            assert node.outbound["type"] == node.type
            assert isinstance(node.outbound["server_port"], int)
        # JSON 里的字符串端口要归一化成 int
        assert nodes[0].outbound["server_port"] == 8388
        # 未列入跳过清单的 outbound 原样保留（不破坏 sing-box 配置兼容性）
        assert nodes[2].type == "anytls"
        assert nodes[2].outbound["password"] == "any-pass"

    def test_singbox_outbound_list(self, singbox_json_text):
        data = json.loads(singbox_json_text)
        nodes = parseSubscription(json.dumps(data["outbounds"]))
        assert len(nodes) == 3

    def test_clash_yaml(self, clash_yaml_text):
        nodes = parseSubscription(clash_yaml_text)
        assert len(nodes) == 7
        mapping = {node.name: node for node in nodes}
        assert "UNSUPPORTED" not in mapping

        ss_node = mapping["SS-01"]
        assert ss_node.type == "shadowsocks"
        assert ss_node.outbound["method"] == "aes-256-gcm"
        assert ss_node.outbound["plugin"] == "obfs-local"
        assert ss_node.outbound["plugin_opts"] == "obfs=http;obfs-host=bing.com"

        vmess_node = mapping["VMESS-WS"]
        assert vmess_node.outbound["alter_id"] == 2
        assert vmess_node.outbound["transport"] == {
            "type": "ws", "path": "/vmess", "headers": {"Host": "cdn.example.com"},
        }
        assert vmess_node.outbound["tls"]["enabled"] is True

        trojan_node = mapping["TROJAN-01"]
        assert trojan_node.outbound["tls"]["insecure"] is True
        assert trojan_node.outbound["tls"]["server_name"] == "trojan.example.com"

        vless_node = mapping["VLESS-GRPC"]
        assert vless_node.outbound["transport"] == {"type": "grpc",
                                                    "service_name": "grpcsvc"}
        assert vless_node.outbound["tls"]["enabled"] is True

        hy2_node = mapping["HY2-01"]
        assert hy2_node.outbound["obfs"] == {"type": "salamander", "password": "obfspass"}
        assert hy2_node.outbound["up_mbps"] == 50
        assert hy2_node.outbound["down_mbps"] == 100
        assert hy2_node.outbound["tls"]["enabled"] is True

        socks_node = mapping["SOCKS-01"]
        assert socks_node.outbound["version"] == "5"
        assert socks_node.outbound["username"] == "sock-user"

        http_node = mapping["HTTP-01"]
        assert http_node.outbound["type"] == "http"
        assert "tls" not in http_node.outbound

    def test_all_outbounds_are_valid_singbox(self, link_list_text, clash_yaml_text):
        nodes = parseSubscription(link_list_text) + parseSubscription(clash_yaml_text)
        assert nodes
        for node in nodes:
            outbound = node.outbound
            assert isinstance(outbound, dict)
            assert outbound.get("type")
            assert outbound.get("server")
            assert isinstance(outbound.get("server_port"), int)
            assert "tag" not in outbound
            if "tls" in outbound:
                assert outbound["tls"]["enabled"] is True
            if "transport" in outbound:
                assert outbound["transport"]["type"] in ("ws", "grpc", "http",
                                                         "httpupgrade", "quic")


# ############################## 去重 / 名称清理 / 坏数据 ##############################

class TestDedupAndRobustness(object):

    def test_duplicate_links_are_removed(self):
        link = make_ss_link(name="SS-01")
        trojan = make_trojan_link()
        nodes = parseSubscription("\n".join([link, link, trojan, link]))
        assert len(nodes) == 2
        assert nodes[0].name == "SS-01"
        assert nodes[1].type == "trojan"

    def test_same_credentials_different_name_keeps_first(self):
        first = make_ss_link(name="节点A")
        second = make_ss_link(name="节点B")
        nodes = parseSubscription("\n".join([first, second]))
        assert len(nodes) == 1
        assert nodes[0].name == "节点A"

    def test_different_port_not_deduped(self):
        nodes = parseSubscription("\n".join([
            make_ss_link(port=8388, name="A"),
            make_ss_link(port=8389, name="B"),
        ]))
        assert len(nodes) == 2

    def test_name_cleanup_in_subscription(self):
        nodes = parseSubscription(make_ss_link(name="US/01:节点|1x"))
        assert len(nodes) == 1
        assert nodes[0].name == "US_01_节点|1x"

    def test_base64_duplicates_are_removed(self):
        content = _b64("\n".join([make_ss_link(name="A"), make_vmess_link()]))
        nodes = parseSubscription(content)
        assert len(nodes) == 2

    @pytest.mark.parametrize("bad", [
        "",
        None,
        "   \n\t ",
        "not a subscription at all",
        "{bad json",
        "proxies: [",
        "vmess://@@@",
        "ss://",
        "random line\nanother line",
        b"\xff\xfe\x00bad",
    ])
    def test_bad_content_does_not_raise(self, bad):
        assert parseSubscription(bad) == []

    def test_json_without_outbounds_does_not_raise(self):
        assert parseSubscription('{"log": {"level": "info"}}') == []
        assert parseSubscription('[1, 2, 3]') == []

    def test_empty_content_returns_empty_list(self):
        assert parseSubscription(None) == []
        assert parseSubscription("") == []


# ############################## fetchSubscription ##############################

class TestFetchSubscription(object):

    def test_url_success_writes_cache_file(self, tmp_path):
        cache = tmp_path / "nested" / "subscription.txt"
        response = mock_response(text="ss://cached@1.2.3.4:8388#A")
        with patch("airport.subscription.requests.get", return_value=response) as mock_get:
            result = fetchSubscription(url="https://airport.example.com/sub",
                                       file=str(cache), timeout=7)
        assert result == "ss://cached@1.2.3.4:8388#A"
        assert cache.read_text(encoding="utf-8") == result
        kwargs = mock_get.call_args.kwargs
        assert kwargs["timeout"] == 7
        assert kwargs["verify"] is False
        assert "User-Agent" in kwargs["headers"]
        assert mock_get.call_count == 1

    def test_url_success_without_file(self):
        response = mock_response(text="subscription-content")
        with patch("airport.subscription.requests.get", return_value=response) as mock_get:
            result = fetchSubscription(url="https://airport.example.com/sub")
        assert result == "subscription-content"
        assert mock_get.call_args.kwargs["timeout"] == 15

    def test_url_failure_retries_once_then_uses_file(self, tmp_path):
        cache = tmp_path / "subscription.txt"
        cache.write_text("ss://from-file@1.2.3.4:8388#F", encoding="utf-8")
        with patch("airport.subscription.requests.get",
                   side_effect=requests.exceptions.ConnectionError("boom")) as mock_get:
            result = fetchSubscription(url="https://airport.example.com/sub",
                                       file=str(cache))
        assert result == "ss://from-file@1.2.3.4:8388#F"
        assert mock_get.call_count == 2

    def test_non_200_retries_then_uses_file(self, tmp_path):
        cache = tmp_path / "subscription.txt"
        cache.write_text("cached-content", encoding="utf-8")
        response = mock_response(text="<html>error</html>", status_code=500)
        with patch("airport.subscription.requests.get", return_value=response) as mock_get:
            result = fetchSubscription(url="https://airport.example.com/sub",
                                       file=str(cache))
        assert result == "cached-content"
        assert mock_get.call_count == 2

    def test_url_failure_without_file_returns_empty(self):
        with patch("airport.subscription.requests.get",
                   side_effect=requests.exceptions.Timeout("timeout")):
            result = fetchSubscription(url="https://airport.example.com/sub")
        assert result == ""

    def test_no_url_reads_file(self, tmp_path):
        cache = tmp_path / "subscription.txt"
        cache.write_text("file-only-content", encoding="utf-8")
        with patch("airport.subscription.requests.get") as mock_get:
            result = fetchSubscription(file=str(cache))
        assert result == "file-only-content"
        mock_get.assert_not_called()

    def test_nothing_returns_empty(self):
        assert fetchSubscription() == ""

    def test_missing_file_returns_empty(self, tmp_path):
        assert fetchSubscription(file=str(tmp_path / "missing.txt")) == ""

    def test_response_content_bytes_fallback(self):
        response = mock_response(text="", content="ss://bytes@1.2.3.4:8388#B".encode("utf-8"))
        with patch("airport.subscription.requests.get", return_value=response):
            result = fetchSubscription(url="https://airport.example.com/sub")
        assert result == "ss://bytes@1.2.3.4:8388#B"

    def test_read_file_tolerates_utf8_bom(self, tmp_path):
        cache = tmp_path / "subscription.txt"
        cache.write_bytes(b"\xef\xbb\xbfss://bom@1.2.3.4:8388#B")
        result = fetchSubscription(file=str(cache))
        assert result.startswith("ss://bom@")

    def test_cache_write_failure_does_not_raise(self, tmp_path):
        # file 指向已存在目录时写缓存失败，但下载内容仍应返回
        response = mock_response(text="downloaded-content")
        with patch("airport.subscription.requests.get", return_value=response):
            result = fetchSubscription(url="https://airport.example.com/sub",
                                       file=str(tmp_path))
        assert result == "downloaded-content"

    def test_invalid_timeout_falls_back_to_default(self):
        response = mock_response(text="content")
        with patch("airport.subscription.requests.get", return_value=response) as mock_get:
            fetchSubscription(url="https://airport.example.com/sub", timeout=0)
        assert mock_get.call_args.kwargs["timeout"] == 15
