# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     configHandler
   Description :
   Author :        JHao
   date：          2020/6/22
-------------------------------------------------
   Change Activity:
                   2020/6/22:
-------------------------------------------------
"""
__author__ = 'JHao'

import os
import setting
from util.singleton import Singleton
from util.lazyProperty import LazyProperty
from util.six import reload_six, withMetaclass
from helper.strategy import UnknownStrategyError, normalizeStrategy


def _asBool(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _envList(name, default):
    value = os.getenv(name)
    if value is None:
        return list(default or [])
    return [item.strip() for item in value.split(",") if item.strip()]


def _envIntList(name, default):
    value = os.getenv(name)
    if value is None:
        return list(default or [])

    result = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            result.append(int(item))
        except ValueError:
            continue
    return result


def _envHopList(name, default):
    """
    读取逐级配置列表（按级序号），保留空位表示“该级不配置、使用默认”

    环境变量示例：GATEWAY_CHAIN_HOP_STRATEGIES=round_robin,,random
    """
    if name not in os.environ:
        return list(default or [])
    raw = os.environ.get(name, "")
    if not raw.strip():
        return []
    return [item.strip() for item in raw.split(",")]


def _resolvePath(path):
    """相对路径基于项目根目录转换为绝对路径"""
    if not path:
        return ""
    if not os.path.isabs(path):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, path)
    return os.path.normpath(path)


class ConfigHandler(withMetaclass(Singleton)):

    def __init__(self):
        pass

    @LazyProperty
    def serverHost(self):
        return os.environ.get("HOST", setting.HOST)

    @LazyProperty
    def serverPort(self):
        return os.environ.get("PORT", setting.PORT)

    @LazyProperty
    def dbConn(self):
        return os.getenv("DB_CONN", setting.DB_CONN)

    @LazyProperty
    def tableName(self):
        return os.getenv("TABLE_NAME", setting.TABLE_NAME)

    @property
    def fetcherExclude(self):
        reload_six(setting)
        return getattr(setting, 'PROXY_FETCHER_EXCLUDE', [])

    @LazyProperty
    def httpUrl(self):
        return os.getenv("HTTP_URL", setting.HTTP_URL)

    @LazyProperty
    def httpsUrl(self):
        return os.getenv("HTTPS_URL", setting.HTTPS_URL)

    @LazyProperty
    def verifyTimeout(self):
        return int(os.getenv("VERIFY_TIMEOUT", setting.VERIFY_TIMEOUT))

    # @LazyProperty
    # def proxyCheckCount(self):
    #     return int(os.getenv("PROXY_CHECK_COUNT", setting.PROXY_CHECK_COUNT))

    @LazyProperty
    def maxFailCount(self):
        return int(os.getenv("MAX_FAIL_COUNT", setting.MAX_FAIL_COUNT))

    # @LazyProperty
    # def maxFailRate(self):
    #     return int(os.getenv("MAX_FAIL_RATE", setting.MAX_FAIL_RATE))

    @LazyProperty
    def poolSizeMin(self):
        return int(os.getenv("POOL_SIZE_MIN", setting.POOL_SIZE_MIN))

    @LazyProperty
    def proxyRegion(self):
        return bool(os.getenv("PROXY_REGION", setting.PROXY_REGION))

    @LazyProperty
    def timezone(self):
        return os.getenv("TIMEZONE", setting.TIMEZONE)

    # ############# proxy strategy config #################

    @LazyProperty
    def defaultStrategy(self):
        return os.getenv("PROXY_STRATEGY", setting.PROXY_STRATEGY)

    # ############# gateway config #################

    @LazyProperty
    def gatewayEnabled(self):
        return _asBool(os.getenv("GATEWAY_ENABLED", setting.GATEWAY_ENABLED))

    @LazyProperty
    def gatewayHost(self):
        return os.getenv("GATEWAY_HOST", setting.GATEWAY_HOST)

    @LazyProperty
    def gatewayPort(self):
        return int(os.getenv("GATEWAY_PORT", setting.GATEWAY_PORT))

    @LazyProperty
    def gatewayStrategy(self):
        return os.getenv("GATEWAY_STRATEGY", setting.GATEWAY_STRATEGY)

    @LazyProperty
    def gatewayAuth(self):
        return os.getenv("GATEWAY_AUTH", setting.GATEWAY_AUTH)

    @LazyProperty
    def gatewayRetry(self):
        return int(os.getenv("GATEWAY_RETRY", setting.GATEWAY_RETRY))

    @LazyProperty
    def gatewayConnectTimeout(self):
        return float(os.getenv("GATEWAY_CONNECT_TIMEOUT", setting.GATEWAY_CONNECT_TIMEOUT))

    @LazyProperty
    def gatewayHeaderTimeout(self):
        return float(os.getenv("GATEWAY_HEADER_TIMEOUT", setting.GATEWAY_HEADER_TIMEOUT))

    # ############# gateway chain config #################

    @LazyProperty
    def gatewayChainEnabled(self):
        return _asBool(os.getenv("GATEWAY_CHAIN_ENABLED", setting.GATEWAY_CHAIN_ENABLED))

    @LazyProperty
    def gatewayChainMax(self):
        return max(int(os.getenv("GATEWAY_CHAIN_MAX", setting.GATEWAY_CHAIN_MAX)), 1)

    @LazyProperty
    def gatewayChainRandom(self):
        return _asBool(os.getenv("GATEWAY_CHAIN_RANDOM", setting.GATEWAY_CHAIN_RANDOM))

    @LazyProperty
    def gatewayChainPreferAirport(self):
        return _asBool(os.getenv("GATEWAY_CHAIN_PREFER_AIRPORT",
                                 setting.GATEWAY_CHAIN_PREFER_AIRPORT))

    @LazyProperty
    def gatewayChainHopStrategies(self):
        """逐级选择策略；None/空位表示该级跟随请求策略"""
        result = []
        for value in _envHopList("GATEWAY_CHAIN_HOP_STRATEGIES",
                                 setting.GATEWAY_CHAIN_HOP_STRATEGIES):
            if not value or value.lower() in ("-", "default", "none"):
                result.append(None)
                continue
            try:
                result.append(normalizeStrategy(value))
            except UnknownStrategyError:
                result.append(None)
        return result

    @LazyProperty
    def gatewayChainHopSources(self):
        """逐级来源过滤；None/空位表示该级不限制来源"""
        result = []
        for value in _envHopList("GATEWAY_CHAIN_HOP_SOURCES",
                                 setting.GATEWAY_CHAIN_HOP_SOURCES):
            if not value or value.lower() in ("-", "any", "*"):
                result.append(None)
            else:
                result.append(value)
        return result

    @LazyProperty
    def gatewayStripHeaders(self):
        return _envList("GATEWAY_STRIP_HEADERS", setting.GATEWAY_STRIP_HEADERS)

    # ############# airport config #################

    @LazyProperty
    def airportEnabled(self):
        return _asBool(os.getenv("AIRPORT_ENABLED", setting.AIRPORT_ENABLED))

    @LazyProperty
    def airportSubscriptionUrl(self):
        return os.getenv("AIRPORT_SUBSCRIPTION_URL", setting.AIRPORT_SUBSCRIPTION_URL)

    @LazyProperty
    def airportSubscriptionFile(self):
        return _resolvePath(os.getenv("AIRPORT_SUBSCRIPTION_FILE",
                                      setting.AIRPORT_SUBSCRIPTION_FILE))

    @LazyProperty
    def airportSingboxPath(self):
        """sing-box 路径；留空自动查找 tools/sing-box/ 或 PATH"""
        value = os.getenv("AIRPORT_SINGBOX_PATH", setting.AIRPORT_SINGBOX_PATH)
        return _resolvePath(value) if value else ""

    @LazyProperty
    def airportSingboxVersion(self):
        return os.getenv("AIRPORT_SINGBOX_VERSION", setting.AIRPORT_SINGBOX_VERSION)

    @LazyProperty
    def airportConfigPath(self):
        return _resolvePath(os.getenv("AIRPORT_CONFIG_PATH", setting.AIRPORT_CONFIG_PATH))

    @LazyProperty
    def airportBasePort(self):
        return int(os.getenv("AIRPORT_BASE_PORT", setting.AIRPORT_BASE_PORT))

    @LazyProperty
    def airportMaxNodes(self):
        return max(int(os.getenv("AIRPORT_MAX_NODES", setting.AIRPORT_MAX_NODES)), 1)

    @LazyProperty
    def airportRefreshHours(self):
        return float(os.getenv("AIRPORT_REFRESH_HOURS", setting.AIRPORT_REFRESH_HOURS))

    @LazyProperty
    def airportStartTimeout(self):
        return float(os.getenv("AIRPORT_START_TIMEOUT", setting.AIRPORT_START_TIMEOUT))

    @LazyProperty
    def airportLogPath(self):
        return _resolvePath(os.getenv("AIRPORT_LOG_PATH", setting.AIRPORT_LOG_PATH))

    # ############# WAF detect config #################

    @LazyProperty
    def wafDetectEnabled(self):
        return _asBool(os.getenv("WAF_DETECT_ENABLED", setting.WAF_DETECT_ENABLED))

    @LazyProperty
    def wafScoreThreshold(self):
        return int(os.getenv("WAF_SCORE_THRESHOLD", setting.WAF_SCORE_THRESHOLD))

    @LazyProperty
    def wafBodyPrefixSize(self):
        return int(os.getenv("WAF_BODY_PREFIX_SIZE", setting.WAF_BODY_PREFIX_SIZE))

    @LazyProperty
    def wafBodyReadTimeout(self):
        return float(os.getenv("WAF_BODY_READ_TIMEOUT", setting.WAF_BODY_READ_TIMEOUT))

    @LazyProperty
    def wafMaxReplayBody(self):
        return int(os.getenv("WAF_MAX_REPLAY_BODY", setting.WAF_MAX_REPLAY_BODY))

    @LazyProperty
    def wafCustomHeaders(self):
        return _envList("WAF_CUSTOM_HEADERS", setting.WAF_CUSTOM_HEADERS)

    @LazyProperty
    def wafCustomKeywords(self):
        return _envList("WAF_CUSTOM_KEYWORDS", setting.WAF_CUSTOM_KEYWORDS)

    @LazyProperty
    def wafCustomStatus(self):
        return _envIntList("WAF_CUSTOM_STATUS", setting.WAF_CUSTOM_STATUS)

    # ############# monitor config #################

    @LazyProperty
    def monitorEnabled(self):
        return _asBool(os.getenv("MONITOR_ENABLED", setting.MONITOR_ENABLED))

    @LazyProperty
    def monitorDbPath(self):
        path = os.getenv("MONITOR_DB_PATH", setting.MONITOR_DB_PATH)
        if not os.path.isabs(path):
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            path = os.path.join(root, path)
        return os.path.normpath(path)

    @LazyProperty
    def monitorAuthUser(self):
        return os.getenv("MONITOR_AUTH_USER", setting.MONITOR_AUTH_USER)

    @LazyProperty
    def monitorAuthPassword(self):
        return os.getenv("MONITOR_AUTH_PASSWORD", setting.MONITOR_AUTH_PASSWORD)

    @LazyProperty
    def monitorSessionTtl(self):
        return int(os.getenv("MONITOR_SESSION_TTL", setting.MONITOR_SESSION_TTL))

    @LazyProperty
    def monitorCookieSecure(self):
        return _asBool(os.getenv("MONITOR_COOKIE_SECURE", setting.MONITOR_COOKIE_SECURE))

    @LazyProperty
    def monitorRetentionDays(self):
        return int(os.getenv("MONITOR_RETENTION_DAYS", setting.MONITOR_RETENTION_DAYS))

    @LazyProperty
    def monitorRefreshSeconds(self):
        return int(os.getenv("MONITOR_REFRESH_SECONDS", setting.MONITOR_REFRESH_SECONDS))

