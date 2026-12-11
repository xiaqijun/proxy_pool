# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     proxifly.py
   Description :   Proxifly SOCKS5 代理源
   Author :        JHao
   date：          2026/06/01
-------------------------------------------------
   Change Activity:
                   2026/06/01:
                   2026/11/06: 仅保留 SOCKS5 采集
-------------------------------------------------
"""
__author__ = 'JHao'

import re
from itertools import islice

from fetcher.baseFetcher import BaseFetcher
from handler.logHandler import LogHandler
from util.webRequest import WebRequest

logger = LogHandler("fetcher")


class ProxiFlyFetcher(BaseFetcher):
    """Proxifly SOCKS5 https://proxifly.dev"""

    name = "proxifly"
    url = "https://proxifly.dev/"
    protocol = "socks5"

    enabled = True  # 是否启用

    # 每轮最多采集条数，避免校验压力过大
    limit = 300

    # 按协议拆分的原始列表
    data_url = ("https://raw.githubusercontent.com/proxifly/free-proxy-list/"
                "main/proxies/protocols/socks5/data.txt")

    def fetch(self):
        proxies = []
        try:
            r = WebRequest().get(self.data_url, timeout=10, retry_time=1, verify=False)
            for line in (r.text or "").splitlines():
                line = line.strip()
                if line.startswith("socks5://"):
                    match = re.search(r'(\d{1,3}(?:\.\d{1,3}){3}:\d{2,5})', line)
                    if match:
                        proxies.append(match.group(1))
            if not proxies:
                proxies = self.parseProxiesFromText(r.text)
        except Exception as e:
            logger.error("ProxyFetch - proxifly: %s" % e)
        for proxy in islice(self.yieldUniqueProxies(proxies), self.limit):
            yield proxy


if __name__ == '__main__':
    for proxy in ProxiFlyFetcher().fetch():
        print(proxy)
