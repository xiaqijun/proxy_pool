# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     proxydb.py
   Description :   ProxyDB HTTPS 代理源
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


class ProxydbFetcher(BaseFetcher):
    """ProxyDB https://proxydb.net"""

    name = "proxydb"
    url = "https://proxydb.net/"
    protocol = "http"  # 支持 HTTPS 目标的 HTTP 代理

    enabled = True  # 是否启用

    limit = 300

    data_url = "https://proxydb.net/?protocol=https"

    def fetch(self):
        proxies = []
        try:
            r = WebRequest().get(self.data_url, timeout=10, retry_time=1, verify=False)
            if r.tree is not None:
                for tr in r.tree.xpath("//tbody/tr"):
                    ip = "".join(tr.xpath("./td[1]//text()")).strip()
                    port = "".join(tr.xpath("./td[2]/a/text()")).strip()
                    if re.match(r'^\d{1,3}(?:\.\d{1,3}){3}$', ip) and port.isdigit():
                        proxies.append("%s:%s" % (ip, port))
            if not proxies:
                proxies = self.parseProxiesFromText(r.text)
        except Exception as e:
            logger.error("ProxyFetch - proxydb: %s" % e)
        for proxy in islice(self.yieldUniqueProxies(proxies), self.limit):
            yield proxy


if __name__ == '__main__':
    for proxy in ProxydbFetcher().fetch():
        print(proxy)
