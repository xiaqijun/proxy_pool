# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     fetch.py
   Description :   代理采集（机场节点 + 插件代理源）
   Author :        JHao
   date：          2019/8/6
-------------------------------------------------
   Change Activity:
                   2019/08/06: 多线程采集
                   2026/05/31: 重构为动态加载 fetcher 插件
                   2026/11/06: 采集时写入代理协议 protocol，支持 socks 源
                   2026/12/11: 接入机场节点（sing-box 本地 socks5）
-------------------------------------------------
"""
__author__ = 'JHao'

import os
import sys
import importlib
from threading import Thread

from helper.proxy import Proxy
from helper.check import DoValidator
from handler.logHandler import LogHandler
from handler.configHandler import ConfigHandler
from fetcher.baseFetcher import BaseFetcher

_logger = LogHandler("fetch")

# 模块缓存: {module_name: (mtime, module)}
_module_cache = {}


def _get_sources_dir():
    return os.path.join(
        os.path.dirname(os.path.abspath(__file__)), '..', 'fetcher', 'sources')


def _load_module(module_name, filepath):
    """加载或 reload 模块，仅在文件 mtime 变化时 reload"""
    global _module_cache
    mtime = os.path.getmtime(filepath)
    cached = _module_cache.get(module_name)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        if module_name in sys.modules:
            module = importlib.reload(sys.modules[module_name])
        else:
            module = importlib.import_module(module_name)
        _module_cache[module_name] = (mtime, module)
        return module
    except Exception as e:
        _logger.warning("ProxyFetch : load %s error - %s" % (module_name, e))
        return None


def _discover_fetchers(exclude_list):
    """
    自动扫描 sources/ 目录，返回所有 enabled=True 且不在黑名单中的 fetcher 类列表。
    仅在文件 mtime 变化时重新加载模块，支持运行时热更新。
    """
    global _module_cache
    sources_dir = _get_sources_dir()
    fetcher_classes = []
    seen_modules = set()

    for filename in os.listdir(sources_dir):
        if not filename.endswith('.py') or filename.startswith('_'):
            continue
        module_name = "fetcher.sources.%s" % filename[:-3]
        seen_modules.add(module_name)
        filepath = os.path.join(sources_dir, filename)
        module = _load_module(module_name, filepath)
        if module is None:
            continue
        for attr_name in dir(module):
            attr = getattr(module, attr_name, None)
            if (attr and isinstance(attr, type)
                    and issubclass(attr, BaseFetcher)
                    and attr is not BaseFetcher
                    and attr.name
                    and attr.enabled
                    and attr.__name__ not in exclude_list):
                fetcher_classes.append(attr)

    # 清理已删除文件的缓存
    for name in list(_module_cache):
        if name not in seen_modules:
            del _module_cache[name]

    return sorted(fetcher_classes, key=lambda c: c.name)


def _normalizeYield(fetcher_class, item):
    """
    归一化采集结果：字符串使用类的 protocol，二元组按条指定协议

    Returns:
        (proxy, protocol) 或 None
    """
    if isinstance(item, (tuple, list)):
        if not item:
            return None
        proxy, protocol = item[0], (item[1] if len(item) > 1 else None)
    else:
        proxy, protocol = item, None
    if not proxy:
        return None
    return str(proxy).strip(), protocol or getattr(fetcher_class, "protocol", "http")


class _ThreadFetcher(Thread):

    def __init__(self, fetcher_class, proxy_dict):
        Thread.__init__(self)
        self.fetcher_class = fetcher_class
        self.proxy_dict = proxy_dict
        self.log = LogHandler("fetcher")

    def run(self):
        fetcher_name = self.fetcher_class.name
        self.log.info("ProxyFetch - {func}: start".format(func=fetcher_name))
        try:
            for item in self.fetcher_class().fetch():
                normalized = _normalizeYield(self.fetcher_class, item)
                if normalized is None:
                    continue
                proxy, protocol = normalized
                self.log.info('ProxyFetch - %s: %s ok' % (fetcher_name, proxy.ljust(23)))
                if proxy in self.proxy_dict:
                    self.proxy_dict[proxy].add_source(fetcher_name)
                    continue
                self.proxy_dict[proxy] = Proxy(
                    proxy, source=fetcher_name, protocol=protocol)
        except Exception as e:
            self.log.error("ProxyFetch - {func}: error".format(func=fetcher_name))
            self.log.error(str(e))


class Fetcher(object):
    name = "fetcher"

    def __init__(self):
        self.log = LogHandler(self.name)
        self.conf = ConfigHandler()

    def _airportProxies(self):
        """
        机场节点：确保 sing-box 本地客户端运行，返回本地 socks5 代理列表

        Returns:
            list: [(proxy_address, node_name)]
        """
        if not getattr(self.conf, "airportEnabled", False):
            # 前端关闭机场功能后，若 sing-box 仍在运行需要停止，旧节点会被校验淘汰
            try:
                from airport.manager import getManager
                manager = getManager()
                if manager.isRunning():
                    manager.stop()
                    self.log.info("ProxyFetch - airport disabled, sing-box stopped")
            except Exception as error:
                self.log.warning("ProxyFetch - stop airport error: %s" % error)
            return []

        try:
            from airport.manager import getManager
            manager = getManager()
            if not manager.sync():
                self.log.warning("ProxyFetch - airport: sing-box 未启动，跳过机场节点")
                return []
            return [(item["proxy"], item.get("name", "node"))
                    for item in manager.getLocalProxies() if item.get("proxy")]
        except Exception as error:
            self.log.error("ProxyFetch - airport error: %s" % error)
            return []

    def run(self):
        """
        同步机场节点 + 插件代理源，返回待校验的代理

        :return: Proxy 生成器
        """
        proxy_dict = dict()
        thread_list = list()
        self.log.info("ProxyFetch : start")

        # 机场节点：由 sing-box 转换成本地 socks5 代理入池
        airport_proxies = self._airportProxies()
        for proxy, node_name in airport_proxies:
            proxy_dict[proxy] = Proxy(
                proxy, source="airport/%s" % node_name, protocol="socks5")
        if airport_proxies:
            self.log.info("ProxyFetch : airport nodes [%d]" % len(airport_proxies))

        # 插件代理源（https / socks 源）
        exclude_list = self.conf.fetcherExclude
        fetcher_classes = _discover_fetchers(exclude_list)
        if fetcher_classes:
            self.log.info("ProxyFetch : active fetchers [%s]" % ", ".join(
                c.name for c in fetcher_classes))

        for fetcher_class in fetcher_classes:
            thread_list.append(_ThreadFetcher(fetcher_class, proxy_dict))

        for thread in thread_list:
            thread.setDaemon(True)
            thread.start()

        for thread in thread_list:
            thread.join()

        self.log.info("ProxyFetch - all complete!")
        for _ in proxy_dict.values():
            if DoValidator.preValidator(_.proxy):
                yield _
