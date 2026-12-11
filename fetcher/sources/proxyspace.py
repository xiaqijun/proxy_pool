# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     proxyspace.py
   Description :   Proxyspace 代理源（HTTPS/SOCKS5）
   Author :        JHao
   date：          2026/11/06
-------------------------------------------------
   Change Activity:
                   2026/11/06: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

from fetcher.baseFetcher import BaseFetcher
from handler.logHandler import LogHandler
from util.webRequest import WebRequest

logger = LogHandler("fetcher")


class ProxyspaceFetcher(BaseFetcher):
    """Proxyspace https://proxyspace.pro"""

    name = "proxyspace"
    url = "https://proxyspace.pro/"
    protocol = "http"

    enabled = True  # 是否启用

    limit = 300

    # (url, 协议)；HTTPS 列表是「支持 HTTPS 的 HTTP 代理」，按 http 存储
    target_urls = [
        ("https://proxyspace.pro/country/cn/https.txt", "http"),
        ("https://proxyspace.pro/country/cn/socks5.txt", "socks5"),
    ]

    def fetch(self):
        for url, protocol in self.target_urls:
            proxies = []
            try:
                r = WebRequest().get(url, timeout=10, retry_time=1, verify=False)
                proxies = self.parseProxiesFromText(r.text)[:self.limit]
            except Exception as e:
                logger.error("ProxyFetch - proxyspace(%s): %s" % (url, e))
                continue
            for proxy in self.yieldUniqueProxies(proxies):
                yield (proxy, protocol)


if __name__ == '__main__':
    for proxy in ProxyspaceFetcher().fetch():
        print(proxy)
