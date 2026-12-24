# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     testConfig.py
   Description :   ConfigHandler环境变量测试
   Author :        JHao
   date：          2026/5/28
-------------------------------------------------
   Change Activity:
                   2026/05/28:
-------------------------------------------------
"""
__author__ = 'JHao'

import os
import pytest
import setting
from handler.configHandler import ConfigHandler


@pytest.fixture(autouse=True)
def clean_env():
    """测试前后清理可能设置的环境变量"""
    env_keys = ["DB_CONN", "PORT", "HOST", "TABLE_NAME", "HTTP_URL",
                "HTTPS_URL", "VERIFY_TIMEOUT", "MAX_FAIL_COUNT",
                "POOL_SIZE_MIN", "PROXY_REGION", "TIMEZONE",
                "PROXY_STRATEGY", "GATEWAY_ENABLED", "GATEWAY_HOST",
                "GATEWAY_PORT", "GATEWAY_STRATEGY", "GATEWAY_AUTH",
                "GATEWAY_RETRY", "GATEWAY_CONNECT_TIMEOUT",
                "GATEWAY_HEADER_TIMEOUT", "GATEWAY_AUTO_CORRECT",
                "GATEWAY_HEALTH_FAILURE_THRESHOLD", "GATEWAY_HEALTH_COOLDOWN",
                "GATEWAY_HEALTH_MAX_COOLDOWN", "GATEWAY_ALLOW_LOCAL_UPSTREAM",
                "WAF_DETECT_ENABLED",
                "WAF_SCORE_THRESHOLD", "WAF_BODY_PREFIX_SIZE",
                "WAF_BODY_READ_TIMEOUT", "WAF_MAX_REPLAY_BODY",
                "WAF_CUSTOM_HEADERS", "WAF_CUSTOM_KEYWORDS",
                "WAF_CUSTOM_STATUS", "MONITOR_ENABLED",
                "MONITOR_DB_PATH", "MONITOR_AUTH_USER",
                "MONITOR_AUTH_PASSWORD", "MONITOR_SESSION_TTL",
                "MONITOR_COOKIE_SECURE", "MONITOR_RETENTION_DAYS",
                "MONITOR_REFRESH_SECONDS",
                "GATEWAY_CHAIN_ENABLED", "GATEWAY_CHAIN_MAX",
                "GATEWAY_CHAIN_RANDOM", "GATEWAY_CHAIN_PREFER_AIRPORT",
                "GATEWAY_CHAIN_HOP_STRATEGIES", "GATEWAY_CHAIN_HOP_SOURCES",
                "GATEWAY_STRIP_HEADERS", "AIRPORT_ENABLED",
                "AIRPORT_SUBSCRIPTION_URL", "AIRPORT_SUBSCRIPTION_FILE",
                "AIRPORT_SINGBOX_PATH", "AIRPORT_SINGBOX_VERSION",
                "AIRPORT_CONFIG_PATH", "AIRPORT_BASE_PORT",
                "AIRPORT_MAX_NODES", "AIRPORT_REFRESH_HOURS",
                "AIRPORT_START_TIMEOUT", "AIRPORT_LOG_PATH",
                "MCP_ENABLED", "MCP_AUTH_TOKEN", "MCP_FETCH_TIMEOUT",
                "MCP_FETCH_MAX_BYTES", "REGION_API_URL",
                "REGION_LOOKUP_TIMEOUT", "REGION_LOOKUP_COOLDOWN"]
    saved = {k: os.environ.get(k) for k in env_keys}
    for k in env_keys:
        os.environ.pop(k, None)
    yield
    for k, v in saved.items():
        if v is not None:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)


@pytest.fixture
def conf():
    return ConfigHandler()


class TestConfigHandlerDefaults:

    def test_db_conn_default(self, conf):
        assert conf.dbConn == setting.DB_CONN

    def test_server_host_default(self, conf):
        assert conf.serverHost == setting.HOST

    def test_server_port_default(self, conf):
        assert str(conf.serverPort) == str(setting.PORT)

    def test_table_name_default(self, conf):
        assert conf.tableName == setting.TABLE_NAME

    def test_http_url_default(self, conf):
        assert conf.httpUrl == setting.HTTP_URL

    def test_https_url_default(self, conf):
        assert conf.httpsUrl == setting.HTTPS_URL

    def test_verify_timeout_default(self, conf):
        assert conf.verifyTimeout == setting.VERIFY_TIMEOUT

    def test_max_fail_count_default(self, conf):
        assert conf.maxFailCount == setting.MAX_FAIL_COUNT

    def test_pool_size_min_default(self, conf):
        assert conf.poolSizeMin == setting.POOL_SIZE_MIN

    def test_timezone_default(self, conf):
        assert conf.timezone == setting.TIMEZONE

    def test_fetcher_exclude_is_list(self, conf):
        assert isinstance(conf.fetcherExclude, list)

    def test_proxy_strategy_default(self, conf):
        assert conf.defaultStrategy == setting.PROXY_STRATEGY

    def test_gateway_enabled_default(self, conf):
        assert conf.gatewayEnabled is True

    def test_gateway_host_default(self, conf):
        assert conf.gatewayHost == setting.GATEWAY_HOST

    def test_gateway_port_default(self, conf):
        assert conf.gatewayPort == setting.GATEWAY_PORT

    def test_gateway_strategy_default(self, conf):
        assert conf.gatewayStrategy == setting.GATEWAY_STRATEGY

    def test_gateway_auth_default(self, conf):
        assert conf.gatewayAuth == setting.GATEWAY_AUTH

    def test_gateway_retry_default(self, conf):
        assert conf.gatewayRetry == setting.GATEWAY_RETRY

    def test_gateway_connect_timeout_default(self, conf):
        assert conf.gatewayConnectTimeout == setting.GATEWAY_CONNECT_TIMEOUT

    def test_waf_detect_enabled_default(self, conf):
        assert conf.wafDetectEnabled is True

    def test_waf_score_threshold_default(self, conf):
        assert conf.wafScoreThreshold == setting.WAF_SCORE_THRESHOLD

    def test_waf_body_prefix_size_default(self, conf):
        assert conf.wafBodyPrefixSize == setting.WAF_BODY_PREFIX_SIZE

    def test_waf_body_read_timeout_default(self, conf):
        assert conf.wafBodyReadTimeout == setting.WAF_BODY_READ_TIMEOUT

    def test_waf_max_replay_body_default(self, conf):
        assert conf.wafMaxReplayBody == setting.WAF_MAX_REPLAY_BODY

    def test_waf_custom_rules_default(self, conf):
        assert conf.wafCustomHeaders == []
        assert conf.wafCustomKeywords == []
        assert conf.wafCustomStatus == []

    def test_monitor_defaults(self, conf):
        assert conf.monitorEnabled is True
        assert conf.monitorAuthUser == "admin"
        assert conf.monitorAuthPassword == "change-me"
        assert conf.monitorSessionTtl == 86400
        assert conf.monitorCookieSecure is False
        assert conf.monitorRetentionDays == 7
        assert conf.monitorRefreshSeconds == 5

    def test_monitor_db_path_is_absolute(self, conf):
        assert os.path.isabs(conf.monitorDbPath)
        assert conf.monitorDbPath.endswith("monitor.db")


class TestConfigHandlerEnvOverride:

    def test_db_conn_override(self):
        os.environ["DB_CONN"] = "redis://:newpwd@10.0.0.1:6380/3"
        conf = ConfigHandler()
        assert conf.dbConn == "redis://:newpwd@10.0.0.1:6380/3"

    def test_port_override(self):
        os.environ["PORT"] = "8080"
        conf = ConfigHandler()
        assert str(conf.serverPort) == "8080"

    def test_verify_timeout_override(self):
        os.environ["VERIFY_TIMEOUT"] = "30"
        conf = ConfigHandler()
        assert conf.verifyTimeout == 30

    def test_max_fail_count_override(self):
        os.environ["MAX_FAIL_COUNT"] = "5"
        conf = ConfigHandler()
        assert conf.maxFailCount == 5

    def test_proxy_strategy_override(self):
        os.environ["PROXY_STRATEGY"] = "weighted"
        conf = ConfigHandler()
        assert conf.defaultStrategy == "weighted"

    def test_gateway_enabled_override(self):
        os.environ["GATEWAY_ENABLED"] = "false"
        conf = ConfigHandler()
        assert conf.gatewayEnabled is False

    def test_gateway_port_override(self):
        os.environ["GATEWAY_PORT"] = "6011"
        conf = ConfigHandler()
        assert conf.gatewayPort == 6011

    def test_gateway_auth_override(self):
        os.environ["GATEWAY_AUTH"] = "user:pass"
        conf = ConfigHandler()
        assert conf.gatewayAuth == "user:pass"

    def test_waf_detect_enabled_override(self):
        os.environ["WAF_DETECT_ENABLED"] = "false"
        conf = ConfigHandler()
        assert conf.wafDetectEnabled is False

    def test_waf_score_threshold_override(self):
        os.environ["WAF_SCORE_THRESHOLD"] = "3"
        conf = ConfigHandler()
        assert conf.wafScoreThreshold == 3

    def test_waf_custom_headers_override(self):
        os.environ["WAF_CUSTOM_HEADERS"] = "x-my-waf: blocked, x-another-waf"
        conf = ConfigHandler()
        assert conf.wafCustomHeaders == ["x-my-waf: blocked", "x-another-waf"]

    def test_waf_custom_keywords_override(self):
        os.environ["WAF_CUSTOM_KEYWORDS"] = "custom block, 自定义拦截"
        conf = ConfigHandler()
        assert conf.wafCustomKeywords == ["custom block", "自定义拦截"]

    def test_waf_custom_status_override(self):
        os.environ["WAF_CUSTOM_STATUS"] = "418, 403, bad"
        conf = ConfigHandler()
        assert conf.wafCustomStatus == [418, 403]

    def test_monitor_overrides(self):
        os.environ["MONITOR_ENABLED"] = "false"
        os.environ["MONITOR_AUTH_PASSWORD"] = "secret"
        os.environ["MONITOR_SESSION_TTL"] = "120"
        os.environ["MONITOR_COOKIE_SECURE"] = "true"
        os.environ["MONITOR_RETENTION_DAYS"] = "3"
        os.environ["MONITOR_REFRESH_SECONDS"] = "10"
        conf = ConfigHandler()
        assert conf.monitorEnabled is False
        assert conf.monitorAuthPassword == "secret"
        assert conf.monitorSessionTtl == 120
        assert conf.monitorCookieSecure is True
        assert conf.monitorRetentionDays == 3
        assert conf.monitorRefreshSeconds == 10

    def test_monitor_relative_db_path(self):
        os.environ["MONITOR_DB_PATH"] = "tmp/monitor-test.db"
        conf = ConfigHandler()
        assert os.path.isabs(conf.monitorDbPath)
        assert conf.monitorDbPath.endswith(os.path.join("tmp", "monitor-test.db"))


class TestAirportAndChainConfig:

    def test_airport_defaults(self, conf):
        assert conf.airportEnabled is False
        assert conf.airportSubscriptionUrl == ""
        assert os.path.isabs(conf.airportSubscriptionFile)
        assert conf.airportSubscriptionFile.endswith(
            os.path.join("data", "airport", "subscription.txt"))
        assert conf.airportBasePort == 21001
        assert conf.airportMaxNodes == 20
        assert conf.airportRefreshHours == 12
        assert conf.airportStartTimeout == 15
        assert os.path.isabs(conf.airportConfigPath)
        assert os.path.isabs(conf.airportLogPath)
        assert conf.airportSingboxPath == ""

    def test_chain_defaults(self, conf):
        assert conf.gatewayChainEnabled is False
        assert conf.gatewayChainMax == 2
        assert conf.gatewayChainRandom is True
        assert conf.gatewayChainPreferAirport is True
        assert conf.gatewayChainHopStrategies == []
        assert conf.gatewayChainHopSources == []
        assert "X-Forwarded-For" in conf.gatewayStripHeaders
        assert "Via" in conf.gatewayStripHeaders

    def test_airport_env_override(self):
        os.environ["AIRPORT_ENABLED"] = "true"
        os.environ["AIRPORT_SUBSCRIPTION_URL"] = "https://airport.example/sub"
        os.environ["AIRPORT_BASE_PORT"] = "22000"
        os.environ["AIRPORT_MAX_NODES"] = "5"
        os.environ["AIRPORT_REFRESH_HOURS"] = "6"
        os.environ["AIRPORT_START_TIMEOUT"] = "30"
        os.environ["AIRPORT_SINGBOX_VERSION"] = "1.14.9"
        os.environ["AIRPORT_SINGBOX_PATH"] = "tools/sing-box/sing-box.exe"
        conf = ConfigHandler()
        assert conf.airportEnabled is True
        assert conf.airportSubscriptionUrl == "https://airport.example/sub"
        assert conf.airportBasePort == 22000
        assert conf.airportMaxNodes == 5
        assert conf.airportRefreshHours == 6
        assert conf.airportStartTimeout == 30
        assert conf.airportSingboxVersion == "1.14.9"
        assert os.path.isabs(conf.airportSingboxPath)

    def test_airport_max_nodes_at_least_one(self):
        os.environ["AIRPORT_MAX_NODES"] = "0"
        conf = ConfigHandler()
        assert conf.airportMaxNodes == 1

    def test_chain_env_override(self):
        os.environ["GATEWAY_CHAIN_ENABLED"] = "true"
        os.environ["GATEWAY_CHAIN_MAX"] = "3"
        os.environ["GATEWAY_CHAIN_RANDOM"] = "false"
        os.environ["GATEWAY_CHAIN_PREFER_AIRPORT"] = "false"
        os.environ["GATEWAY_STRIP_HEADERS"] = "X-Custom, Via"
        conf = ConfigHandler()
        assert conf.gatewayChainEnabled is True
        assert conf.gatewayChainMax == 3
        assert conf.gatewayChainRandom is False
        assert conf.gatewayChainPreferAirport is False
        assert conf.gatewayStripHeaders == ["X-Custom", "Via"]

    def test_chain_max_at_least_one(self):
        os.environ["GATEWAY_CHAIN_MAX"] = "0"
        conf = ConfigHandler()
        assert conf.gatewayChainMax == 1

    def test_chain_hop_strategies_env_override(self):
        os.environ["GATEWAY_CHAIN_HOP_STRATEGIES"] = "round_robin,,weighted"
        conf = ConfigHandler()
        assert conf.gatewayChainHopStrategies == ["round_robin", None, "weighted"]

    def test_chain_hop_strategy_invalid_falls_back(self):
        os.environ["GATEWAY_CHAIN_HOP_STRATEGIES"] = "unknown_strategy,random"
        conf = ConfigHandler()
        assert conf.gatewayChainHopStrategies == [None, "random"]

    def test_chain_hop_sources_env_override(self):
        os.environ["GATEWAY_CHAIN_HOP_SOURCES"] = "airport,,free"
        conf = ConfigHandler()
        assert conf.gatewayChainHopSources == ["airport", None, "free"]

    def test_chain_hop_sources_placeholders(self):
        os.environ["GATEWAY_CHAIN_HOP_SOURCES"] = "airport,-,any"
        conf = ConfigHandler()
        assert conf.gatewayChainHopSources == ["airport", None, None]

    def test_chain_hop_lists_empty_env(self):
        os.environ["GATEWAY_CHAIN_HOP_STRATEGIES"] = ""
        os.environ["GATEWAY_CHAIN_HOP_SOURCES"] = "  "
        conf = ConfigHandler()
        assert conf.gatewayChainHopStrategies == []
        assert conf.gatewayChainHopSources == []

    def test_runtime_config_overrides_airport_and_chain(self):
        from monitor.monitorStore import MonitorStore
        store = MonitorStore()
        store.setRuntimeConfig({
            "airportEnabled": True,
            "airportSubscriptionUrl": "https://airport.example/sub",
            "airportMaxNodes": 7,
            "gatewayChainEnabled": True,
            "gatewayChainMax": 3,
            "gatewayChainRandom": False,
            "gatewayChainPreferAirport": False,
            "gatewayChainHopStrategies": ["round_robin", None, "weighted"],
            "gatewayChainHopSources": ["airport", None],
        })
        conf = ConfigHandler()

        assert conf.airportEnabled is True
        assert conf.airportSubscriptionUrl == "https://airport.example/sub"
        assert conf.airportMaxNodes == 7
        assert conf.gatewayChainEnabled is True
        assert conf.gatewayChainMax == 3
        assert conf.gatewayChainRandom is False
        assert conf.gatewayChainPreferAirport is False
        assert conf.gatewayChainHopStrategies == ["round_robin", None, "weighted"]
        assert conf.gatewayChainHopSources == ["airport", None]

        store.clearRuntimeConfig()
        # 清除覆盖后回落到 setting.py / 环境变量默认值
        assert conf.airportEnabled is False
        assert conf.airportSubscriptionUrl == ""
        assert conf.gatewayChainEnabled is False
        assert conf.gatewayChainMax == 2
        assert conf.gatewayChainHopStrategies == []

    def test_runtime_override_removed_falls_back_to_env(self):
        os.environ["AIRPORT_ENABLED"] = "false"
        os.environ["GATEWAY_CHAIN_MAX"] = "4"
        from monitor.monitorStore import MonitorStore
        store = MonitorStore()
        store.setRuntimeConfig({"airportEnabled": True, "gatewayChainMax": 2})
        conf = ConfigHandler()
        assert conf.airportEnabled is True
        assert conf.gatewayChainMax == 2

        store.setRuntimeConfig({"gatewayChainMax": 3})
        assert conf.airportEnabled is False
        assert conf.gatewayChainMax == 3

        store.clearRuntimeConfig()
        assert conf.gatewayChainMax == 4


class TestMcpConfig:

    def test_defaults(self):
        conf = ConfigHandler()
        assert conf.mcpEnabled is True
        assert conf.mcpAuthToken == ""
        assert conf.mcpFetchTimeout == 30.0
        assert conf.mcpFetchMaxBytes == 65536

    def test_env_override(self):
        os.environ["MCP_ENABLED"] = "false"
        os.environ["MCP_AUTH_TOKEN"] = "secret-token"
        os.environ["MCP_FETCH_TIMEOUT"] = "12.5"
        os.environ["MCP_FETCH_MAX_BYTES"] = "4096"
        conf = ConfigHandler()
        assert conf.mcpEnabled is False
        assert conf.mcpAuthToken == "secret-token"
        assert conf.mcpFetchTimeout == 12.5
        assert conf.mcpFetchMaxBytes == 4096

    def test_invalid_numbers_fall_back(self):
        os.environ["MCP_FETCH_TIMEOUT"] = "bad"
        os.environ["MCP_FETCH_MAX_BYTES"] = "bad"
        conf = ConfigHandler()
        assert conf.mcpFetchTimeout == 30.0
        assert conf.mcpFetchMaxBytes == 65536


class TestRegionConfig:

    def test_defaults(self):
        conf = ConfigHandler()
        assert conf.proxyRegion is True
        assert conf.regionApiUrl == "https://ipwho.is/{ip}"
        assert conf.regionLookupTimeout == 3.0
        assert conf.regionLookupCooldown == 300.0

    def test_env_override(self):
        os.environ["REGION_API_URL"] = "https://region.example/{ip}"
        os.environ["REGION_LOOKUP_TIMEOUT"] = "1.5"
        os.environ["REGION_LOOKUP_COOLDOWN"] = "60"
        conf = ConfigHandler()
        assert conf.regionApiUrl == "https://region.example/{ip}"
        assert conf.regionLookupTimeout == 1.5
        assert conf.regionLookupCooldown == 60.0

    def test_invalid_numbers_fall_back(self):
        os.environ["REGION_LOOKUP_TIMEOUT"] = "bad"
        os.environ["REGION_LOOKUP_COOLDOWN"] = "bad"
        conf = ConfigHandler()
        assert conf.regionLookupTimeout == 3.0
        assert conf.regionLookupCooldown == 300.0


class TestGatewayAutoCorrectConfig:

    def test_defaults(self):
        conf = ConfigHandler()
        assert conf.gatewayAutoCorrect is True
        assert conf.gatewayHealthFailureThreshold == 2
        assert conf.gatewayHealthCooldown == 60.0
        assert conf.gatewayHealthMaxCooldown == 600.0
        assert conf.gatewayAllowLocalUpstream is False

    def test_env_override(self):
        os.environ["GATEWAY_AUTO_CORRECT"] = "false"
        os.environ["GATEWAY_HEALTH_FAILURE_THRESHOLD"] = "4"
        os.environ["GATEWAY_HEALTH_COOLDOWN"] = "15"
        os.environ["GATEWAY_HEALTH_MAX_COOLDOWN"] = "120"
        conf = ConfigHandler()
        assert conf.gatewayAutoCorrect is False
        assert conf.gatewayHealthFailureThreshold == 4
        assert conf.gatewayHealthCooldown == 15.0
        assert conf.gatewayHealthMaxCooldown == 120.0

    def test_allow_local_upstream_env_override(self):
        os.environ["GATEWAY_ALLOW_LOCAL_UPSTREAM"] = "true"
        assert ConfigHandler().gatewayAllowLocalUpstream is True
        os.environ["GATEWAY_ALLOW_LOCAL_UPSTREAM"] = "false"
        from util.singleton import Singleton
        Singleton._inst.clear()
        assert ConfigHandler().gatewayAllowLocalUpstream is False

    def test_invalid_values_clamped(self):
        os.environ["GATEWAY_HEALTH_FAILURE_THRESHOLD"] = "0"
        os.environ["GATEWAY_HEALTH_COOLDOWN"] = "-5"
        os.environ["GATEWAY_HEALTH_MAX_COOLDOWN"] = "10"
        conf = ConfigHandler()
        assert conf.gatewayHealthFailureThreshold == 1
        assert conf.gatewayHealthCooldown == 0.0
        # 冷却时间不能为负；上限配置 10 秒生效且不低于初始冷却（0）
        assert conf.gatewayHealthMaxCooldown == 10.0
