# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     Proxy
   Description :   代理对象类型封装
   Author :        JHao
   date：          2019/7/11
-------------------------------------------------
   Change Activity:
                   2019/7/11: 代理对象类型封装
                   2026/11/06: 新增 protocol 字段与 proxy_url
-------------------------------------------------
"""
__author__ = 'JHao'

import json

PROTOCOL_HTTP = "http"
PROTOCOL_HTTPS = "https"
PROTOCOL_SOCKS4 = "socks4"
PROTOCOL_SOCKS5 = "socks5"

SUPPORTED_PROTOCOLS = (PROTOCOL_HTTP, PROTOCOL_HTTPS, PROTOCOL_SOCKS4, PROTOCOL_SOCKS5)

# 上游代理连接协议 -> requests 代理 URL scheme
PROTOCOL_SCHEMES = {
    PROTOCOL_HTTP: "http",
    PROTOCOL_HTTPS: "https",
    PROTOCOL_SOCKS4: "socks4a",
    PROTOCOL_SOCKS5: "socks5h",
}


def normalizeProtocol(protocol):
    """规范化代理协议，无法识别时回退为 http"""
    if not protocol:
        return PROTOCOL_HTTP
    value = str(protocol).strip().lower()
    aliases = {
        "http": PROTOCOL_HTTP,
        "https": PROTOCOL_HTTPS,
        "socks4": PROTOCOL_SOCKS4,
        "socks4a": PROTOCOL_SOCKS4,
        "socks5": PROTOCOL_SOCKS5,
        "socks5h": PROTOCOL_SOCKS5,
        "socks": PROTOCOL_SOCKS5,
    }
    return aliases.get(value, PROTOCOL_HTTP)


class Proxy(object):

    def __init__(self, proxy, fail_count=0, region="", anonymous="",
                 source="", check_count=0, last_status="", last_time="", https=False,
                 protocol=PROTOCOL_HTTP):
        self._proxy = proxy
        self._fail_count = fail_count
        self._region = region
        self._anonymous = anonymous
        self._source = source.split('/')
        self._check_count = check_count
        self._last_status = last_status
        self._last_time = last_time
        self._https = https
        self._protocol = normalizeProtocol(protocol)

    @classmethod
    def createFromJson(cls, proxy_json):
        _dict = json.loads(proxy_json)
        return cls(proxy=_dict.get("proxy", ""),
                   fail_count=_dict.get("fail_count", 0),
                   region=_dict.get("region", ""),
                   anonymous=_dict.get("anonymous", ""),
                   source=_dict.get("source", ""),
                   check_count=_dict.get("check_count", 0),
                   last_status=_dict.get("last_status", ""),
                   last_time=_dict.get("last_time", ""),
                   https=_dict.get("https", False),
                   protocol=_dict.get("protocol", PROTOCOL_HTTP)
                   )

    @property
    def proxy(self):
        """ 代理 ip:port """
        return self._proxy

    @property
    def fail_count(self):
        """ 检测失败次数 """
        return self._fail_count

    @property
    def region(self):
        """ 地理位置(国家/城市) """
        return self._region

    @property
    def anonymous(self):
        """ 匿名 """
        return self._anonymous

    @property
    def source(self):
        """ 代理来源 """
        return '/'.join(self._source)

    @property
    def check_count(self):
        """ 代理检测次数 """
        return self._check_count

    @property
    def last_status(self):
        """ 最后一次检测结果  True -> 可用; False -> 不可用"""
        return self._last_status

    @property
    def last_time(self):
        """ 最后一次检测时间 """
        return self._last_time

    @property
    def https(self):
        """ 是否支持https """
        return self._https

    @property
    def protocol(self):
        """ 上游代理协议: http / https / socks4 / socks5 """
        return self._protocol

    @property
    def is_socks(self):
        """ 是否为 socks 代理 """
        return self._protocol in (PROTOCOL_SOCKS4, PROTOCOL_SOCKS5)

    @property
    def proxy_url(self):
        """ 带协议 scheme 的代理地址，如 socks5h://1.2.3.4:1080 """
        return "%s://%s" % (PROTOCOL_SCHEMES.get(self._protocol, "http"), self._proxy)

    @property
    def to_dict(self):
        """ 属性字典 """
        return {"proxy": self.proxy,
                "protocol": self.protocol,
                "https": self.https,
                "fail_count": self.fail_count,
                "region": self.region,
                "anonymous": self.anonymous,
                "source": self.source,
                "check_count": self.check_count,
                "last_status": self.last_status,
                "last_time": self.last_time}

    @property
    def to_json(self):
        """ 属性json格式 """
        return json.dumps(self.to_dict, ensure_ascii=False)

    @fail_count.setter
    def fail_count(self, value):
        self._fail_count = value

    @check_count.setter
    def check_count(self, value):
        self._check_count = value

    @last_status.setter
    def last_status(self, value):
        self._last_status = value

    @last_time.setter
    def last_time(self, value):
        self._last_time = value

    @https.setter
    def https(self, value):
        self._https = value

    @protocol.setter
    def protocol(self, value):
        self._protocol = normalizeProtocol(value)

    @region.setter
    def region(self, value):
        self._region = value

    def add_source(self, source_str):
        if source_str:
            self._source.append(source_str)
            self._source = list(set(self._source))
