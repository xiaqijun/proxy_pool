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


class _OverridableProperty(object):
    """
    动态配置属性：每次读取都会检查运行时覆盖（前端保存）与静态配置

    同时支持实例级赋值/删除（测试 mock 与临时覆盖用）：
        conf.airportEnabled = True    # 仅当前实例生效
        del conf.airportEnabled       # 恢复动态读取
    """

    def __init__(self, getter):
        self.getter = getter
        self.name = getter.__name__
        self.manual_key = "_manual_" + self.name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        if self.manual_key in obj.__dict__:
            return obj.__dict__[self.manual_key]
        return self.getter(obj)

    def __set__(self, obj, value):
        obj.__dict__[self.manual_key] = value

    def __delete__(self, obj):
        obj.__dict__.pop(self.manual_key, None)


class ConfigHandler(withMetaclass(Singleton)):

    def __init__(self):
        pass

    def _runtimeOverride(self, name):
        """
        读取前端保存的运行时配置覆盖（MonitorStore SQLite settings，2 秒缓存）

        Returns:
            (value, found)
        """
        try:
            from monitor.monitorStore import MonitorStore
            store = MonitorStore()
            if not store.enabled:
                return None, False
            overrides = store.getRuntimeConfig()
            if isinstance(overrides, dict) and name in overrides:
                return overrides[name], True
        except Exception:
            pass
        return None, False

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
    def regionApiUrl(self):
        return os.getenv("REGION_API_URL", setting.REGION_API_URL)

    @LazyProperty
    def regionLookupTimeout(self):
        try:
            return max(float(os.getenv("REGION_LOOKUP_TIMEOUT", setting.REGION_LOOKUP_TIMEOUT)), 0.2)
        except (TypeError, ValueError):
            return float(setting.REGION_LOOKUP_TIMEOUT)

    @LazyProperty
    def regionLookupCooldown(self):
        try:
            return max(float(os.getenv("REGION_LOOKUP_COOLDOWN", setting.REGION_LOOKUP_COOLDOWN)), 0.0)
        except (TypeError, ValueError):
            return float(setting.REGION_LOOKUP_COOLDOWN)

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

    @LazyProperty
    def gatewayAutoCorrect(self):
        return _asBool(os.getenv("GATEWAY_AUTO_CORRECT", setting.GATEWAY_AUTO_CORRECT))

    @LazyProperty
    def gatewayHealthFailureThreshold(self):
        return max(int(os.getenv("GATEWAY_HEALTH_FAILURE_THRESHOLD",
                                 setting.GATEWAY_HEALTH_FAILURE_THRESHOLD)), 1)

    @LazyProperty
    def gatewayHealthCooldown(self):
        return max(float(os.getenv("GATEWAY_HEALTH_COOLDOWN",
                                   setting.GATEWAY_HEALTH_COOLDOWN)), 0.0)

    @LazyProperty
    def gatewayHealthMaxCooldown(self):
        try:
            configured = float(os.getenv("GATEWAY_HEALTH_MAX_COOLDOWN",
                                         setting.GATEWAY_HEALTH_MAX_COOLDOWN))
        except (TypeError, ValueError):
            configured = float(setting.GATEWAY_HEALTH_MAX_COOLDOWN)
        return max(configured, self.gatewayHealthCooldown)

    @LazyProperty
    def gatewayAllowLocalUpstream(self):
        return _asBool(os.getenv("GATEWAY_ALLOW_LOCAL_UPSTREAM",
                                 setting.GATEWAY_ALLOW_LOCAL_UPSTREAM))

    # ############# gateway chain config #################
    # 说明：以下属性支持运行时覆盖（前端保存于 MonitorStore），因此使用动态 @property

    @_OverridableProperty
    def gatewayChainEnabled(self):
        value, found = self._runtimeOverride("gatewayChainEnabled")
        if found:
            return bool(value)
        return _asBool(os.getenv("GATEWAY_CHAIN_ENABLED", setting.GATEWAY_CHAIN_ENABLED))

    @_OverridableProperty
    def gatewayChainMax(self):
        value, found = self._runtimeOverride("gatewayChainMax")
        if found:
            try:
                return max(int(value), 1)
            except (TypeError, ValueError):
                pass
        return max(int(os.getenv("GATEWAY_CHAIN_MAX", setting.GATEWAY_CHAIN_MAX)), 1)

    @_OverridableProperty
    def gatewayChainRandom(self):
        value, found = self._runtimeOverride("gatewayChainRandom")
        if found:
            return bool(value)
        return _asBool(os.getenv("GATEWAY_CHAIN_RANDOM", setting.GATEWAY_CHAIN_RANDOM))

    @_OverridableProperty
    def gatewayChainPreferAirport(self):
        value, found = self._runtimeOverride("gatewayChainPreferAirport")
        if found:
            return bool(value)
        return _asBool(os.getenv("GATEWAY_CHAIN_PREFER_AIRPORT",
                                 setting.GATEWAY_CHAIN_PREFER_AIRPORT))

    @_OverridableProperty
    def gatewayChainHopStrategies(self):
        """逐级选择策略；None/空位表示该级跟随请求策略（支持运行时覆盖）"""
        value, found = self._runtimeOverride("gatewayChainHopStrategies")
        if found and isinstance(value, list):
            raw_values = value
        else:
            raw_values = _envHopList("GATEWAY_CHAIN_HOP_STRATEGIES",
                                     setting.GATEWAY_CHAIN_HOP_STRATEGIES)
        result = []
        for value in raw_values:
            if value is None:
                result.append(None)
                continue
            value = str(value).strip()
            if not value or value.lower() in ("-", "default", "none"):
                result.append(None)
                continue
            try:
                result.append(normalizeStrategy(value))
            except UnknownStrategyError:
                result.append(None)
        return result

    @_OverridableProperty
    def gatewayChainHopSources(self):
        """逐级来源过滤；None/空位表示该级不限制来源（支持运行时覆盖）"""
        value, found = self._runtimeOverride("gatewayChainHopSources")
        if found and isinstance(value, list):
            raw_values = value
        else:
            raw_values = _envHopList("GATEWAY_CHAIN_HOP_SOURCES",
                                     setting.GATEWAY_CHAIN_HOP_SOURCES)
        result = []
        for value in raw_values:
            if value is None:
                result.append(None)
                continue
            value = str(value).strip()
            if not value or value.lower() in ("-", "any", "*"):
                result.append(None)
            else:
                result.append(value)
        return result

    @LazyProperty
    def gatewayStripHeaders(self):
        return _envList("GATEWAY_STRIP_HEADERS", setting.GATEWAY_STRIP_HEADERS)

    # ############# airport config #################
    # airportEnabled / airportSubscriptionUrl / airportMaxNodes 支持前端运行时覆盖

    @_OverridableProperty
    def airportEnabled(self):
        value, found = self._runtimeOverride("airportEnabled")
        if found:
            return bool(value)
        return _asBool(os.getenv("AIRPORT_ENABLED", setting.AIRPORT_ENABLED))

    @_OverridableProperty
    def airportSubscriptionUrl(self):
        value, found = self._runtimeOverride("airportSubscriptionUrl")
        if found:
            return str(value or "").strip()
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

    @_OverridableProperty
    def airportMaxNodes(self):
        value, found = self._runtimeOverride("airportMaxNodes")
        if found:
            try:
                return max(int(value), 1)
            except (TypeError, ValueError):
                pass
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

    # ############# MCP config #################

    @LazyProperty
    def mcpEnabled(self):
        return _asBool(os.getenv("MCP_ENABLED", setting.MCP_ENABLED))

    @LazyProperty
    def mcpAuthToken(self):
        return os.getenv("MCP_AUTH_TOKEN", setting.MCP_AUTH_TOKEN)

    @LazyProperty
    def mcpFetchTimeout(self):
        try:
            return max(float(os.getenv("MCP_FETCH_TIMEOUT", setting.MCP_FETCH_TIMEOUT)), 1.0)
        except (TypeError, ValueError):
            return 30.0

    @LazyProperty
    def mcpFetchMaxBytes(self):
        try:
            return max(int(os.getenv("MCP_FETCH_MAX_BYTES", setting.MCP_FETCH_MAX_BYTES)), 256)
        except (TypeError, ValueError):
            return 65536
