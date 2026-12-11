# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     baseFetcher.py
   Description :   代理源基类
   Author :        JHao
   date：          2026/5/31
-------------------------------------------------
   Change Activity:
                   2026/05/31:
                   2026/11/06: 新增 protocol 属性，支持 socks4/socks5 源
-------------------------------------------------
"""
__author__ = 'JHao'

import re


class BaseFetcher(object):
    """代理源基类"""

    # ---- 子类必须声明 ----
    name = ""        # 唯一标识，如 "kuaidaili"
    url = ""         # 源网站首页 URL

    # ---- 子类可覆盖 ----
    enabled = True   # 是否启用，设为 False 可禁用该源
    protocol = "http"  # 该源代理的协议：http/https/socks4/socks5

    def fetch(self):
        """爬取代理，yield "host:port" 字符串或 ("host:port", protocol) 二元组"""
        raise NotImplementedError

    @staticmethod
    def parseProxiesFromText(text):
        """从文本中用正则提取 ip:port"""
        if not text:
            return []
        proxy_pattern = re.compile(
            r'(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?:\s*:\s*|\s+)(\d{2,5})(?!\d)')
        return ["%s:%s" % proxy for proxy in proxy_pattern.findall(text)]

    @staticmethod
    def yieldUniqueProxies(proxies):
        """去重 yield"""
        seen = set()
        for proxy in proxies:
            if proxy not in seen:
                seen.add(proxy)
                yield proxy
