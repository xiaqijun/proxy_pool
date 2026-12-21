# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     region.py
   Description :   代理 IP 地区解析（带缓存与熔断，避免超时拖慢校验/刷日志）
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增地区解析器（缓存 + 连续失败熔断）
-------------------------------------------------
"""
__author__ = 'JHao'

import ipaddress
import re
import threading
import time
from urllib.parse import quote

import requests

from handler.configHandler import ConfigHandler
from handler.logHandler import LogHandler
from util.singleton import Singleton
from util.six import withMetaclass

COUNTRY_CODE_RE = re.compile(r"^[A-Z0-9-]{1,12}$")
CACHE_TTL_SECONDS = 6 * 3600
FAILURE_THRESHOLD = 3


class RegionResolver(withMetaclass(Singleton)):
    """
    代理地区解析器

    - 仅对公网 IP 查询，内网/回环地址（如机场本地 127.0.0.1 节点）直接返回空；
    - 成功结果按 IP 缓存 6 小时；
    - 连续失败达到阈值后熔断冷却（REGION_LOOKUP_COOLDOWN 秒），冷却期间直接跳过，
      不再为每个代理请求外网 API；冷却结束后再重试。
    """

    def __init__(self):
        conf = ConfigHandler()
        self.url_template = str(conf.regionApiUrl or "https://ipwho.is/{ip}").strip()
        self.timeout = max(float(conf.regionLookupTimeout), 0.2)
        self.cooldown = max(float(conf.regionLookupCooldown), 0.0)
        self.failure_threshold = FAILURE_THRESHOLD
        self.log = LogHandler("region")
        self._lock = threading.Lock()
        self._cache = {}
        self._failures = 0
        self._open_until = 0.0
        self.last_error = ""

    @staticmethod
    def _now():
        return time.monotonic()

    def reset(self):
        """清空缓存与熔断状态（测试或配置热更新时使用）"""
        with self._lock:
            self._cache = {}
            self._failures = 0
            self._open_until = 0.0
            self.last_error = ""

    @staticmethod
    def isPublicIp(ip):
        try:
            address = ipaddress.ip_address(str(ip).strip())
        except ValueError:
            return False
        if (address.is_private or address.is_loopback or address.is_link_local
                or address.is_unspecified or address.is_reserved or address.is_multicast):
            return False
        return bool(address.is_global)

    def _lookup(self, ip):
        url = self.url_template.format(ip=quote(str(ip), safe=""))
        response = requests.get(
            url,
            timeout=self.timeout,
            headers={"Accept": "application/json", "User-Agent": "ProxyPool/region"},
        )
        if response.status_code != 200:
            raise RuntimeError("region API HTTP %s" % response.status_code)
        data = response.json()
        if not isinstance(data, dict):
            raise RuntimeError("region API returned non-object response")
        if data.get("success") is False or str(data.get("status", "")).lower() == "fail":
            raise RuntimeError("region API reported failure")
        code = data.get("country_code") or data.get("countryCode") or ""
        code = str(code).strip().upper()
        if not code or not COUNTRY_CODE_RE.match(code):
            raise ValueError("region API response missing country code")
        return code

    def resolve(self, ip):
        ip = str(ip or "").strip()
        if not ip or not self.isPublicIp(ip):
            return ""
        now = self._now()
        with self._lock:
            cached = self._cache.get(ip)
            if cached is not None:
                code, expires_at = cached
                if expires_at > now:
                    return code
                self._cache.pop(ip, None)
            if self._open_until > now:
                return ""
            if len(self._cache) > 4096:
                self._cache = {
                    key: value for key, value in self._cache.items()
                    if value[1] > now
                }

        try:
            code = self._lookup(ip)
        except Exception as error:
            with self._lock:
                self._failures += 1
                self.last_error = "%s: %s" % (type(error).__name__, str(error)[:120])
                if self._failures >= self.failure_threshold:
                    self._open_until = self._now() + self.cooldown
                    opened = self._failures
                    self._failures = 0
                    self.log.warning(
                        "Region lookup paused for %ss after %d consecutive failures (%s)" % (
                            self.cooldown, opened, self.last_error)
                    )
            return ""

        with self._lock:
            self._failures = 0
            self._cache[ip] = (code, self._now() + CACHE_TTL_SECONDS)
        return code


def getRegionResolver():
    return RegionResolver()
