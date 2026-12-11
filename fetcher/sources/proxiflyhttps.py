# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     proxiflyhttps.py
   Description :   Proxifly HTTPS(TLS) 代理源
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


class ProxiFlyHttpsFetcher(BaseFetcher):
    """Proxifly HTTPS https://proxifly.dev"""

    name = "proxiflyhttps"
    url = "https://proxifly.dev/"
    protocol = "https"

    enabled = True  # 是否启用

    limit = 300

    data_url = ("https://raw.githubusercontent.com/proxifly/free-proxy-list/"
                "main/proxies/protocols/https/data.txt")

    def fetch(self):
        proxies = []
        try:
            r = WebRequest().get(self.data_url, timeout=10, retry_time=1, verify=False)
            for line in (r.text or "").splitlines():
                line = line.strip()
                if line.startswith("https://"):
                    match = re.search(r'(\d{1,3}(?:\.\d{1,3}){3}:\d{2,5})', line)
                    if match:
                        proxies.append(match.group(1))
            if not proxies:
                proxies = self.parseProxiesFromText(r.text)
        except Exception as e:
            logger.error("ProxyFetch - proxiflyhttps: %s" % e)
        for proxy in islice(self.yieldUniqueProxies(proxies), self.limit):
            yield proxy


if __name__ == '__main__':
    for proxy in ProxiFlyHttpsFetcher().fetch():
        print(proxy)
