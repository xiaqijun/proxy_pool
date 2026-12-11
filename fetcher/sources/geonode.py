# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     geonode.py
   Description :   Geonode SOCKS5 代理源
   Author :        JHao
   date：          2026/5/31
-------------------------------------------------
   Change Activity:
                   2026/05/31:
                   2026/11/06: 仅保留 SOCKS5 采集
-------------------------------------------------
"""
__author__ = 'JHao'

from fetcher.baseFetcher import BaseFetcher
from handler.logHandler import LogHandler
from util.webRequest import WebRequest

logger = LogHandler("fetcher")


class GeonodeFetcher(BaseFetcher):
    """Geonode SOCKS5 https://geonode.com/"""

    name = "geonode"
    url = "https://geonode.com/"
    protocol = "socks5"

    enabled = True  # 是否启用

    limit = 200

    def fetch(self):
        url = ("https://proxylist.geonode.com/api/proxy-list?"
               "filterLastChecked=10&page=1&limit=100&protocols=socks5"
               "&sort_by=lastChecked&sort_type=desc")
        r = WebRequest().get(url, timeout=5, retry_time=1, verify=False)
        try:
            proxies = []
            for item in r.json.get("data", []):
                ip = item.get("ip", "")
                port = item.get("port", "")
                if ip and port:
                    proxies.append("%s:%s" % (ip, port))
            if not proxies:
                proxies = self.parseProxiesFromText(r.text)
            for proxy in self.yieldUniqueProxies(proxies[:self.limit]):
                yield proxy
        except Exception as e:
            logger.error("ProxyFetch - geonode: %s" % e)


if __name__ == '__main__':
    for proxy in GeonodeFetcher().fetch():
        print(proxy)
