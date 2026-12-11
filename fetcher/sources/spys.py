# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     spys.py
   Description :   Spys.me HTTPS 代理源
   Author :        JHao
   date：          2026/11/06
-------------------------------------------------
   Change Activity:
                   2026/11/06: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

import re
from itertools import islice

from fetcher.baseFetcher import BaseFetcher
from handler.logHandler import LogHandler
from util.webRequest import WebRequest

logger = LogHandler("fetcher")


class SpysFetcher(BaseFetcher):
    """Spys.me https://spys.me"""

    name = "spys"
    url = "https://spys.me/"
    protocol = "http"  # 支持 HTTPS(SSL) 的 HTTP 代理

    enabled = True  # 是否启用

    limit = 200

    data_url = "https://spys.me/proxy.txt"

    def fetch(self):
        proxies = []
        try:
            r = WebRequest().get(self.data_url, timeout=10, retry_time=1, verify=False)
            for line in (r.text or "").splitlines():
                match = re.match(
                    r'^(\d{1,3}(?:\.\d{1,3}){3}:\d{2,5})\s+(\S+)', line.strip())
                if not match:
                    continue
                fields = match.group(2).split('-')
                # 第 1 段是国家代码，第 2 段匿名级别，之后出现 S 表示支持 SSL(HTTPS)
                if any(field.startswith("S") for field in fields[2:]):
                    proxies.append(match.group(1))
        except Exception as e:
            logger.error("ProxyFetch - spys: %s" % e)
        for proxy in islice(self.yieldUniqueProxies(proxies), self.limit):
            yield proxy


if __name__ == '__main__':
    for proxy in SpysFetcher().fetch():
        print(proxy)
