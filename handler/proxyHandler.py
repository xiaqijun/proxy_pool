# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     ProxyHandler.py
   Description :
   Author :       JHao
   date：          2016/12/3
-------------------------------------------------
   Change Activity:
                   2016/12/03:
                   2020/05/26: 区分http和https
                   2026/11/06: get/getAll 支持按代理协议过滤
-------------------------------------------------
"""
__author__ = 'JHao'

from helper.proxy import Proxy, normalizeProtocol
from helper.address import isLocalProxyAddress
from helper.strategy import STRATEGY_RANDOM, StrategyManager, normalizeStrategy
from db.dbClient import DbClient
from handler.configHandler import ConfigHandler


class ProxyHandler(object):
    """ Proxy CRUD operator"""

    def __init__(self):
        self.conf = ConfigHandler()
        self.db = DbClient(self.conf.dbConn)
        self.db.changeTable(self.conf.tableName)

    def get(self, https=False, strategy=None, key=None, exclude=None, protocol=None,
            source=None, exclude_local=False):
        """
        return a proxy

        默认行为保持不变：不指定策略且不排除代理时，直接调用 DbClient.get 随机取一个。
        指定策略后从代理列表中按 random/round_robin/weighted 选择。

        Args:
            https: True/False
            strategy: 代理选择策略，None 表示使用默认行为
            key: 轮询状态 key
            exclude: 需要排除的代理地址集合
            protocol: 按上游协议过滤（http/https/socks4/socks5），None 表示不过滤
            source: 按代理来源过滤（子串匹配，不区分大小写，如 "airport"）
            exclude_local: 是否排除本机/回环地址（127.0.0.1、::1、localhost 等）
        Returns:
            Proxy 或 None
        """
        normalized_strategy = normalizeStrategy(strategy, default=None)
        normalized_protocol = normalizeProtocol(protocol) if protocol else None
        normalized_source = str(source).strip() if source else None

        # 随机策略且无需排除/协议/来源过滤时，复用 DbClient.get，避免读取整个代理池
        if not exclude and not exclude_local and normalized_protocol is None and not normalized_source and (
                normalized_strategy == STRATEGY_RANDOM
                or (normalized_strategy is None and not strategy)):
            proxy = self.db.get(https)
            return Proxy.createFromJson(proxy) if proxy else None

        proxies = self.getAll(https, protocol=normalized_protocol, source=normalized_source)
        if exclude_local:
            proxies = [item for item in proxies if not isLocalProxyAddress(item.proxy)]
        if exclude:
            excluded = set(exclude)
            proxies = [item for item in proxies if item.proxy not in excluded]
        if not proxies:
            return None

        if normalized_strategy is None:
            normalized_strategy = normalizeStrategy(self.conf.defaultStrategy)
        return StrategyManager().select(proxies, strategy=normalized_strategy, key=key)

    def pop(self, https):
        """
        return and delete a useful proxy
        :return:
        """
        proxy = self.db.pop(https)
        if proxy:
            return Proxy.createFromJson(proxy)
        return None

    def put(self, proxy):
        """
        put proxy into use proxy
        :return:
        """
        self.db.put(proxy)

    def delete(self, proxy):
        """
        delete useful proxy
        :param proxy:
        :return:
        """
        return self.db.delete(proxy.proxy)

    def getAll(self, https=False, protocol=None, source=None):
        """
        get all proxy from pool as Proxy list

        Args:
            https: True/False
            protocol: 按上游协议过滤（http/https/socks4/socks5），None 表示不过滤
            source: 按代理来源过滤（子串匹配，不区分大小写，如 "airport"）
        Returns:
            Proxy 列表
        """
        proxies = self.db.getAll(https)
        proxy_list = [Proxy.createFromJson(_) for _ in proxies]
        if protocol:
            normalized_protocol = normalizeProtocol(protocol)
            proxy_list = [item for item in proxy_list if item.protocol == normalized_protocol]
        if source:
            token = str(source).strip().lower()
            if token:
                proxy_list = [item for item in proxy_list
                              if token in str(item.source).lower()]
        return proxy_list

    def exists(self, proxy):
        """
        check proxy exists
        :param proxy:
        :return:
        """
        return self.db.exists(proxy.proxy)

    def getCount(self):
        """
        return raw_proxy and use_proxy count
        :return:
        """
        total_use_proxy = self.db.getCount()
        return {'count': total_use_proxy}
