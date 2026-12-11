# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     zloi.py
   Description :   hideip.me SOCKS5 代理源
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


class ZloiFetcher(BaseFetcher):
    """hideip.me SOCKS5 https://github.com/zloi-user/hideip.me"""

    name = "zloi"
    url = "https://github.com/zloi-user/hideip.me"
    protocol = "socks5"

    enabled = True  # 是否启用

    limit = 300

    data_url = "https://raw.githubusercontent.com/zloi-user/hideip.me/main/socks5.txt"

    def fetch(self):
        proxies = []
        try:
            r = WebRequest().get(self.data_url, timeout=10, retry_time=1, verify=False)
            for line in (r.text or "").splitlines():
                # 格式：ip:port:Country
                match = re.match(r'^(\d{1,3}(?:\.\d{1,3}){3}):(\d{2,5})', line.strip())
                if match:
                    proxies.append("%s:%s" % (match.group(1), match.group(2)))
            if not proxies:
                proxies = self.parseProxiesFromText(r.text)
        except Exception as e:
            logger.error("ProxyFetch - zloi: %s" % e)
        for proxy in islice(self.yieldUniqueProxies(proxies), self.limit):
            yield proxy


if __name__ == '__main__':
    for proxy in ZloiFetcher().fetch():
        print(proxy)
