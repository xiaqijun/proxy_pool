# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     address.py
   Description :   代理地址工具：识别本机/回环地址，避免把 127.0.0.1 等本机入口当作上游代理
   Author :        JHao
   date：          2026/12/24
-------------------------------------------------
   Change Activity:
                   2026/12/24: 新增本机/回环代理地址判断
-------------------------------------------------
"""
__author__ = 'JHao'

import ipaddress

LOCAL_HOSTNAMES = frozenset((
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
))


def extractProxyHost(address):
    """从 host:port / [::1]:port / auth@host:port 中提取主机名（不解析 DNS）"""
    text = str(address or "").strip()
    if "@" in text:
        text = text.rsplit("@", 1)[1]
    if text.startswith("["):
        host = text[1:].split("]", 1)[0]
    elif text.count(":") == 1:
        host = text.rsplit(":", 1)[0]
    else:
        host = text
    return host.strip().lower().strip("[]")


def isLocalProxyAddress(address):
    """
    判断代理地址是否指向本机/回环地址：
    - 127.0.0.0/8、::1、IPv4-mapped ::ffff:127.0.0.0/104
    - 0.0.0.0 / ::（未指定地址）
    - localhost / *.localhost 等本机主机名
    不做 DNS 解析，避免选路时阻塞。
    """
    host = extractProxyHost(address)
    if not host:
        return False
    if host in LOCAL_HOSTNAMES or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(ip.is_loopback or ip.is_unspecified)
