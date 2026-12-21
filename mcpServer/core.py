# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     mcpServer/core.py
   Description :   MCP (Model Context Protocol) 服务端核心
                   JSON-RPC 2.0 分发 + 工具/资源/提示（stdio 与 HTTP 共用）
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增代理池 MCP 服务端
-------------------------------------------------
"""
__author__ = 'JHao'

import copy
import json
import os
import re
import socket
import time
from collections import Counter
from urllib.parse import quote, urlsplit, urlunsplit

import requests

from handler.configHandler import ConfigHandler
from handler.logHandler import LogHandler
from handler.proxyHandler import ProxyHandler
from helper.proxy import SUPPORTED_PROTOCOLS, Proxy
from helper.strategy import (
    STRATEGY_RANDOM,
    SUPPORTED_STRATEGIES,
    UnknownStrategyError,
    normalizeStrategy,
)
from setting import VERSION

log = LogHandler("mcp")

SERVER_NAME = "proxy-pool-mcp"
SERVER_TITLE = "ProxyPool MCP Server"

DEFAULT_PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
RESOURCE_NOT_FOUND = -32002

SERVER_INSTRUCTIONS = (
    "ProxyPool 是本地代理池服务。使用 pool_status 查看池内代理与网关概况，"
    "使用 proxy_get 获取一个可用代理（返回 host:port 与可直接用于 requests 的 proxy_url），"
    "使用 pool_list 按协议/来源筛选代理，使用 fetch_url 通过代理池或稳定网关发起 HTTP 请求。"
    "配置类工具会修改运行时配置并持久化：机场节点配置由调度器下一轮采集生效，"
    "多级代理链配置由网关约 2 秒内热加载生效；可用 config_reset 恢复 setting.py 默认值。"
    "除非用户明确要求，优先使用只读工具；subscription_url 等敏感字段在输出中会被脱敏。"
)


class ToolError(ValueError):
    """工具执行错误（作为 isError=true 的工具结果返回，含 error_type / retryable 供 Agent 决策）"""

    def __init__(self, message, code="invalid_argument", retryable=False):
        super(ToolError, self).__init__(message)
        self.code = str(code or "invalid_argument")
        self.retryable = bool(retryable)


class RpcError(Exception):
    """JSON-RPC 协议层错误"""

    def __init__(self, code, message, data=None):
        super(RpcError, self).__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _maskUrl(url):
    """订阅地址脱敏：隐藏 query 中的令牌，避免进入模型上下文/日志"""
    url = str(url or "").strip()
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc, parts.path,
                           "***" if parts.query else "", "")) or "***"
    except Exception:
        return "***"


def _sanitizeConfig(config):
    result = copy.deepcopy(config) if isinstance(config, dict) else config
    if isinstance(result, dict):
        airport = result.get("airport")
        if isinstance(airport, dict):
            url = str(airport.get("subscription_url") or "")
            airport["subscription_url_configured"] = bool(url)
            airport["subscription_url"] = _maskUrl(url)
    return result


def _summarizeProxies(proxies):
    """代理池统计：基于 monitorApi._poolStats，并把来源归并为一级来源（如 airport）"""
    from monitor import monitorApi
    stats = monitorApi._poolStats(proxies)
    clean = Counter()
    for proxy in proxies:
        raw = str(getattr(proxy, "source", "") or "").strip()
        first = raw.split("/")[0] if raw else "unknown"
        if first:
            clean[first or "unknown"] += 1
    stats["sources"] = dict(clean.most_common())
    stats["airport_nodes"] = clean.get("airport", 0)
    return stats


def _schema(properties=None, required=None):
    return {
        "type": "object",
        "properties": properties or {},
        "required": list(required or []),
        "additionalProperties": False,
    }


class McpServer(object):
    """MCP 服务端：处理 JSON-RPC 消息，提供代理池工具/资源/提示"""

    def __init__(self, proxy_handler=None, store=None, conf=None):
        self._handler = proxy_handler
        self._store = store
        self._conf = conf
        self.protocol_version = DEFAULT_PROTOCOL_VERSION
        self._methods = {
            "initialize": self._initialize,
            "ping": self._ping,
            "tools/list": self._toolsList,
            "tools/call": self._toolsCall,
            "resources/list": self._resourcesList,
            "resources/templates/list": self._resourcesTemplatesList,
            "resources/read": self._resourcesRead,
            "prompts/list": self._promptsList,
            "prompts/get": self._promptsGet,
            "logging/setLevel": self._setLogLevel,
        }
        self._tools = self._buildTools()
        self._toolHandlers = {
            "pool_status": self._tool_pool_status,
            "pool_count": self._tool_pool_count,
            "pool_list": self._tool_pool_list,
            "proxy_get": self._tool_proxy_get,
            "proxy_delete": self._tool_proxy_delete,
            "strategy_get": self._tool_strategy_get,
            "strategy_set": self._tool_strategy_set,
            "config_get": self._tool_config_get,
            "config_update": self._tool_config_update,
            "config_reset": self._tool_config_reset,
            "chain_stats": self._tool_chain_stats,
            "fetch_url": self._tool_fetch_url,
            "waf_rules_list": self._tool_waf_rules_list,
            "waf_rule_save": self._tool_waf_rule_save,
            "waf_rule_delete": self._tool_waf_rule_delete,
        }
        self._resources = [
            {
                "uri": "proxy-pool://status",
                "name": "代理池状态",
                "description": "代理池概况：总数/协议分布/健康度/策略/机场节点/网关与代理链统计（24 小时）",
                "mimeType": "application/json",
            },
            {
                "uri": "proxy-pool://config",
                "name": "代理池配置",
                "description": "当前生效配置与运行时覆盖（机场订阅地址已脱敏）",
                "mimeType": "application/json",
            },
        ]
        self._prompts = [
            {
                "name": "proxy_pool_health_check",
                "title": "代理池健康检查",
                "description": "检查代理池、机场节点、网关与多级链路状态并给出建议（只读）",
                "arguments": [],
            }
        ]

    # ------------------------------------------------------------------
    # 依赖懒加载
    # ------------------------------------------------------------------
    def _getHandler(self):
        if self._handler is None:
            self._handler = ProxyHandler()
        return self._handler

    def _getStore(self):
        if self._store is None:
            from monitor.monitorStore import MonitorStore
            self._store = MonitorStore()
        return self._store

    def _getConf(self):
        if self._conf is None:
            self._conf = ConfigHandler()
        return self._conf

    # ------------------------------------------------------------------
    # JSON-RPC 2.0 / MCP 方法分发
    # ------------------------------------------------------------------
    def handle_message(self, message):
        """处理单条或批量 JSON-RPC 消息；通知返回 None"""
        if isinstance(message, list):
            if not message:
                return self._errorResponse(None, INVALID_REQUEST, "Invalid Request")
            responses = []
            for item in message:
                response = self._handleSingle(item)
                if response is not None:
                    responses.append(response)
            return responses or None
        return self._handleSingle(message)

    # 兼容 snake_case 别名
    handleMessage = handle_message

    @staticmethod
    def _errorResponse(request_id, code, message, data=None):
        error = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        return {"jsonrpc": "2.0", "id": request_id, "error": error}

    def _handleSingle(self, message):
        if not isinstance(message, dict):
            return self._errorResponse(None, INVALID_REQUEST, "Invalid Request")
        has_id = "id" in message
        request_id = message.get("id")
        if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            if not has_id:
                return None
            return self._errorResponse(request_id, INVALID_REQUEST, "Invalid Request")
        method = message["method"]
        params = message.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            if not has_id:
                return None
            return self._errorResponse(request_id, INVALID_PARAMS, "Invalid params",
                                       {"detail": "params must be an object"})
        if method.startswith("notifications/"):
            return None
        handler = self._methods.get(method)
        if handler is None:
            if not has_id:
                return None
            return self._errorResponse(request_id, METHOD_NOT_FOUND, "Method not found",
                                       {"method": method})
        try:
            result = handler(params)
        except RpcError as error:
            if not has_id:
                return None
            return self._errorResponse(request_id, error.code, error.message, error.data)
        except Exception as error:
            log.warning("MCP method %s failed: %s" % (method, error), exc_info=True)
            if not has_id:
                return None
            return self._errorResponse(request_id, INTERNAL_ERROR, "Internal error",
                                       {"detail": str(error)})
        if not has_id:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _initialize(self, params):
        requested = params.get("protocolVersion")
        if requested in SUPPORTED_PROTOCOL_VERSIONS:
            version = requested
        else:
            version = DEFAULT_PROTOCOL_VERSION
        self.protocol_version = version
        return {
            "protocolVersion": version,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"subscribe": False, "listChanged": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": {
                "name": SERVER_NAME,
                "title": SERVER_TITLE,
                "version": VERSION,
            },
            "instructions": SERVER_INSTRUCTIONS,
        }

    def _ping(self, params):
        return {}

    def _setLogLevel(self, params):
        return {}

    # ------------------------------------------------------------------
    # 工具定义与调用
    # ------------------------------------------------------------------
    def _buildTools(self):
        readOnly = {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        }
        readNetwork = {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        }
        writable = {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        }
        destructive = {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": False,
        }
        networkWrite = {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        }

        protocolProp = {
            "type": "string",
            "enum": list(SUPPORTED_PROTOCOLS),
            "description": "实际代理协议（http / https / socks4 / socks5）",
        }
        strategyProp = {
            "type": "string",
            "enum": list(SUPPORTED_STRATEGIES),
            "description": "代理选择策略；省略时使用当前生效策略",
        }

        return [
            {
                "name": "pool_status",
                "title": "代理池状态概览",
                "description": "获取代理池健康概况：代理总数、实际协议分布、HTTPS 支持数量、来源/地区分布、机场节点数量、当前策略、网关与代理链 24 小时指标及当前配置摘要。",
                "inputSchema": _schema({
                    "hours": {
                        "type": "integer", "minimum": 1, "maximum": 168, "default": 24,
                        "description": "网关/链路统计的小时窗口，默认 24",
                    },
                }),
                "annotations": readOnly,
            },
            {
                "name": "pool_count",
                "title": "代理池数量分布",
                "description": "返回代理总数、实际协议分布（http/https/socks4/socks5）、HTTPS 支持数量与来源分布（来源按一级来源汇总，如 airport）。",
                "inputSchema": _schema(),
                "annotations": readOnly,
            },
            {
                "name": "pool_list",
                "title": "列出代理",
                "description": "列出代理池中的代理及其元数据（地址、协议、是否支持 HTTPS、来源、地区、健康度），支持按协议、来源、HTTPS 支持、健康状态和最近校验结果过滤与分页。",
                "inputSchema": _schema({
                    "protocol": protocolProp,
                    "source": {"type": "string", "description": "来源子串过滤，如 airport、proxyspace"},
                    "https": {"type": "boolean", "description": "按是否支持 HTTPS 过滤"},
                    "healthy": {"type": "boolean", "description": "true=仅无失败记录的代理；false=仅有失败记录的代理"},
                    "last_status": {"type": "boolean", "description": "最近一次校验结果（true=可用，false=失败）"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 20},
                    "offset": {"type": "integer", "minimum": 0, "default": 0},
                }),
                "annotations": readOnly,
            },
            {
                "name": "proxy_get",
                "title": "获取一个可用代理",
                "description": "按策略从代理池获取一个可用代理（不会删除），返回 host:port、proxy_url（如 socks5h://127.0.0.1:21001、http://1.2.3.4:8080）以及来源/地区/协议等元数据。可指定协议、来源或仅支持 HTTPS 的代理。",
                "inputSchema": _schema({
                    "strategy": strategyProp,
                    "protocol": protocolProp,
                    "source": {"type": "string", "description": "来源子串过滤，如 airport、proxyspace"},
                    "https": {"type": "boolean", "description": "true 时只返回支持 HTTPS 的代理（等同 API 的 type=https）"},
                }),
                "annotations": readOnly,
            },
            {
                "name": "proxy_delete",
                "title": "删除代理",
                "description": "从代理池中删除指定代理（host:port）。仅在用户明确要求删除时使用。",
                "inputSchema": _schema({
                    "proxy": {"type": "string", "description": "要删除的代理地址 host:port，如 1.2.3.4:8080"},
                }, ["proxy"]),
                "annotations": destructive,
            },
            {
                "name": "strategy_get",
                "title": "读取代理策略",
                "description": "读取当前生效的代理选择策略、配置默认策略、运行时覆盖值及支持的策略列表。",
                "inputSchema": _schema(),
                "annotations": readOnly,
            },
            {
                "name": "strategy_set",
                "title": "切换代理策略",
                "description": "设置运行时默认策略（random / round_robin / weighted），对 API、网关（默认策略）以及后续 proxy_get 立即生效并持久化；传 default 可清除运行时覆盖、恢复配置默认策略。",
                "inputSchema": _schema({
                    "strategy": {
                        "type": "string",
                        "enum": list(SUPPORTED_STRATEGIES) + ["default"],
                        "description": "目标策略；default 表示恢复配置默认",
                    },
                }, ["strategy"]),
                "annotations": writable,
            },
            {
                "name": "config_get",
                "title": "读取配置",
                "description": "读取当前生效配置摘要（网关、WAF、多级代理链、机场节点、监控配置及运行时覆盖列表）。机场订阅地址会脱敏显示，不返回完整令牌。",
                "inputSchema": _schema(),
                "annotations": readOnly,
            },
            {
                "name": "config_update",
                "title": "更新运行时配置",
                "description": "保存机场节点与多级代理链的运行时配置（持久化到监控 SQLite，优先级高于 setting.py/环境变量）；可只传 airport 或 chain 部分字段。机场配置由调度器下一轮采集生效；多级代理链配置网关约 2 秒内热生效。",
                "inputSchema": _schema({
                    "airport": {
                        "type": "object",
                        "properties": {
                            "enabled": {"type": "boolean", "description": "是否启用机场节点"},
                            "subscription_url": {"type": "string", "description": "机场订阅地址（http/https）；空字符串表示清空"},
                            "max_nodes": {"type": "integer", "minimum": 1, "maximum": 200, "description": "最大启用节点数"},
                        },
                        "additionalProperties": False,
                    },
                    "chain": {
                        "type": "object",
                        "properties": {
                            "enabled": {"type": "boolean", "description": "是否启用多级代理链"},
                            "max": {"type": "integer", "minimum": 1, "maximum": 10, "description": "最大级数"},
                            "random": {"type": "boolean", "description": "是否随机级数"},
                            "prefer_airport": {"type": "boolean", "description": "第一级是否优先机场节点"},
                            "hop_strategies": {
                                "type": "array",
                                "items": {"type": ["string", "null"]},
                                "description": "逐级策略列表；null 表示该级跟随请求策略",
                            },
                            "hop_sources": {
                                "type": "array",
                                "items": {"type": ["string", "null"]},
                                "description": "逐级来源列表；null 表示该级不限来源",
                            },
                        },
                        "additionalProperties": False,
                    },
                }),
                "annotations": writable,
            },
            {
                "name": "config_reset",
                "title": "恢复配置默认值",
                "description": "清除所有前端/MCP 保存的运行时配置覆盖（机场节点与多级代理链），恢复 setting.py / 环境变量默认值；不会影响策略切换的运行时覆盖。",
                "inputSchema": _schema(),
                "annotations": writable,
            },
            {
                "name": "chain_stats",
                "title": "代理链统计",
                "description": "读取网关多级代理链统计：链路请求量、成功率、平均级数、级数分布、Top 链路与第一级使用情况。",
                "inputSchema": _schema({
                    "hours": {"type": "integer", "minimum": 1, "maximum": 168, "default": 24},
                    "top": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                }),
                "annotations": readOnly,
            },
            {
                "name": "fetch_url",
                "title": "通过代理池请求 URL",
                "description": "通过稳定代理网关（优先，可用时享受重试、WAF 检测与多级代理链）或池内代理直接向目标 URL 发起 HTTP 请求；返回状态码、响应头、响应体（默认最多 64KB，超出会标记 truncated）与耗时。timeout 为整次请求总时限：网关会在时限前收尾（必要时返回 504），超时/失败会以 isError=true 与明确原因返回，不会无限阻塞。适合实际测试代理连通性或获取网页内容。",
                "inputSchema": _schema({
                    "url": {"type": "string", "description": "目标地址，必须是 http:// 或 https://"},
                    "method": {
                        "type": "string",
                        "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
                        "default": "GET",
                    },
                    "headers": {
                        "type": "object",
                        "additionalProperties": {"type": "string"},
                        "description": "可选请求头",
                    },
                    "body": {"type": "string", "description": "可选请求体（适合 POST/PUT）"},
                    "timeout": {
                        "type": "number", "minimum": 1, "maximum": 120,
                        "description": "整次请求总时限（秒），默认 30；覆盖网关的重试次数与所有上游尝试",
                    },
                    "max_bytes": {
                        "type": "integer", "minimum": 256, "maximum": 1048576,
                        "description": "响应体最大读取字节数，默认 65536",
                    },
                    "strategy": {
                        "type": "string",
                        "enum": list(SUPPORTED_STRATEGIES),
                        "description": "本次请求的代理选择策略；经网关时以 Proxy-Authorization 临时切换（如 weighted 优先成功率高的代理），直连时用于选择池内代理；省略则使用当前生效策略",
                    },
                }, ["url"]),
                "annotations": networkWrite,
            },
            {
                "name": "waf_rules_list",
                "title": "列出 WAF 指纹规则",
                "description": "列出当前生效的 WAF 识别指纹：内置指纹、已被运行时修改的内置指纹以及自定义指纹（包含响应头、关键词、状态码、分值、阈值与启用状态），并返回全局阈值和统计。",
                "inputSchema": _schema(),
                "annotations": readOnly,
            },
            {
                "name": "waf_rule_save",
                "title": "新增或修改 WAF 指纹",
                "description": "新增自定义 WAF 指纹，或修改已有指纹（与内置指纹同名时为覆盖内置定义，可只提交要修改的字段）。字段：name（规则标识）、title、enabled、headers [{name,value,score}]、keywords [{value,score}]、status_codes、threshold（1~20，留空用全局阈值）。修改内置规则后可调用 waf_rule_delete 恢复默认；保存后网关约 2 秒内热生效。",
                "inputSchema": _schema({
                    "name": {
                        "type": "string",
                        "description": "规则标识（字母/数字/下划线/点/连字符，最长 64；与内置规则同名时覆盖内置规则）",
                    },
                    "title": {"type": "string", "description": "显示名称（可选，最长 80）"},
                    "enabled": {"type": "boolean", "description": "是否启用该指纹"},
                    "headers": {
                        "type": "array",
                        "description": "响应头信号列表；score 为命中分值（1~20，默认 2）",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "description": "响应头名称，支持以 * 结尾的前缀匹配"},
                                "value": {"type": ["string", "null"], "description": "可选：响应头值需包含的子串（不区分大小写）"},
                                "score": {"type": "integer", "minimum": 1, "maximum": 20},
                            },
                            "required": ["name"],
                        },
                    },
                    "keywords": {
                        "type": "array",
                        "description": "响应体关键词信号列表；score 为命中分值（1~20，默认 2）",
                        "items": {
                            "type": "object",
                            "properties": {
                                "value": {"type": "string", "description": "关键词（不区分大小写，自动解压/解码响应体）"},
                                "score": {"type": "integer", "minimum": 1, "maximum": 20},
                            },
                            "required": ["value"],
                        },
                    },
                    "status_codes": {
                        "type": "array",
                        "items": {"type": "integer", "minimum": 100, "maximum": 599},
                        "description": "附加状态码（仅在其他信号命中时额外 +1 分，不能单独触发）",
                    },
                    "threshold": {
                        "type": ["integer", "null"],
                        "minimum": 1, "maximum": 20,
                        "description": "该规则的命中阈值（1~20）；null/省略使用全局阈值",
                    },
                }, ["name"]),
                "annotations": writable,
            },
            {
                "name": "waf_rule_delete",
                "title": "删除 WAF 指纹或恢复默认",
                "description": "删除自定义 WAF 指纹规则；对内置指纹则移除其运行时修改、恢复内置默认定义。保存/删除后网关约 2 秒内热生效。",
                "inputSchema": _schema({
                    "name": {"type": "string", "description": "要删除/恢复默认的规则标识"},
                }, ["name"]),
                "annotations": writable,
            },
        ]

    def _toolsList(self, params):
        return {"tools": self._tools}

    def _toolResult(self, payload, is_error=False):
        if not isinstance(payload, dict):
            payload = {"result": payload}
        return {
            "content": [{
                "type": "text",
                "text": json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            }],
            "structuredContent": payload,
            "isError": bool(is_error),
        }

    def _toolsCall(self, params):
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not name:
            raise RpcError(INVALID_PARAMS, "Invalid params", {"detail": "tool name is required"})
        if not isinstance(arguments, dict):
            raise RpcError(INVALID_PARAMS, "Invalid params", {"detail": "arguments must be an object"})
        handler = self._toolHandlers.get(name)
        if handler is None:
            raise RpcError(INVALID_PARAMS, "Unknown tool: %s" % name,
                           {"availableTools": sorted(self._toolHandlers.keys())})
        try:
            payload = handler(arguments)
        except ToolError as error:
            return self._toolResult({
                "error": str(error),
                "error_type": error.code,
                "retryable": error.retryable,
                "tool": name,
            }, is_error=True)
        except UnknownStrategyError as error:
            return self._toolResult({
                "error": str(error), "error_type": "invalid_argument",
                "retryable": False, "tool": name,
            }, is_error=True)
        except Exception as error:
            log.warning("MCP tool %s failed: %s" % (name, error), exc_info=True)
            return self._toolResult({"error": "工具执行失败: %s" % error, "tool": name,
                                     "error_type": "internal_error", "retryable": False},
                                    is_error=True)
        return self._toolResult(payload, is_error=False)

    # ------------------------------------------------------------------
    # 参数解析辅助
    # ------------------------------------------------------------------
    @staticmethod
    def _requiredString(arguments, name):
        value = arguments.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ToolError("参数 %s 必填，且必须是非空字符串" % name)
        return value.strip()

    @staticmethod
    def _optionalString(arguments, name):
        value = arguments.get(name)
        if value is None:
            return None
        if not isinstance(value, str):
            raise ToolError("参数 %s 必须是字符串" % name)
        value = value.strip()
        return value or None

    @staticmethod
    def _optionalBool(arguments, name):
        if name not in arguments or arguments.get(name) is None:
            return None
        value = arguments.get(name)
        if isinstance(value, bool):
            return value
        if value in (0, 1):
            return bool(value)
        raise ToolError("参数 %s 必须是布尔值" % name)

    @staticmethod
    def _intArg(arguments, name, default, minimum=None, maximum=None):
        value = arguments.get(name)
        if value is None:
            value = default
        if isinstance(value, bool):
            raise ToolError("参数 %s 必须是整数" % name)
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise ToolError("参数 %s 必须是整数" % name)
        if isinstance(value, float) and not value.is_integer():
            raise ToolError("参数 %s 必须是整数" % name)
        if minimum is not None and maximum is not None and not (minimum <= number <= maximum):
            raise ToolError("参数 %s 需在 %s~%s 之间" % (name, minimum, maximum))
        return number

    @staticmethod
    def _numArg(arguments, name, default, minimum=None, maximum=None):
        value = arguments.get(name)
        if value is None:
            value = default
        if isinstance(value, bool):
            raise ToolError("参数 %s 必须是数字" % name)
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ToolError("参数 %s 必须是数字" % name)
        if minimum is not None and maximum is not None and not (minimum <= number <= maximum):
            raise ToolError("参数 %s 需在 %s~%s 之间" % (name, minimum, maximum))
        return number

    @staticmethod
    def _protocolArg(value):
        if value is None or str(value).strip() == "":
            return None
        name = str(value).strip().lower()
        aliases = {"socks": "socks5", "socks4a": "socks4", "socks5h": "socks5"}
        name = aliases.get(name, name)
        if name not in SUPPORTED_PROTOCOLS:
            raise ToolError("未知协议: %s，可选: %s" % (value, ", ".join(SUPPORTED_PROTOCOLS)))
        return name

    def _resolveStrategy(self, requested=None):
        conf = self._getConf()
        try:
            default = normalizeStrategy(conf.defaultStrategy, default=STRATEGY_RANDOM)
        except UnknownStrategyError:
            default = STRATEGY_RANDOM
        try:
            store = self._getStore()
            effective = store.getRuntimeStrategy(default) if store.enabled else default
            effective = normalizeStrategy(effective, default=default)
        except Exception:
            effective = default
        if requested is not None and str(requested).strip() != "":
            return normalizeStrategy(requested)
        return effective

    @staticmethod
    def _proxyItem(proxy):
        item = dict(proxy.to_dict)
        item["proxy_url"] = proxy.proxy_url
        item["healthy"] = int(proxy.fail_count or 0) == 0
        return item

    # ------------------------------------------------------------------
    # 工具实现
    # ------------------------------------------------------------------
    def _tool_pool_status(self, arguments):
        from monitor import monitorApi
        hours = self._intArg(arguments, "hours", 24, 1, 168)
        proxies = self._getHandler().getAll()
        stats = _summarizeProxies(proxies)
        store = self._getStore()
        conf = self._getConf()
        subscription_file = ""
        try:
            subscription_file = conf.airportSubscriptionFile
        except Exception:
            subscription_file = ""
        result = {
            "version": VERSION,
            "generated_at": int(time.time()),
            "hours": hours,
            "pool": stats,
            "strategy": monitorApi._strategyState(store),
            "airport": {
                "enabled": bool(conf.airportEnabled),
                "subscription_configured": bool(conf.airportSubscriptionUrl or
                                                 (subscription_file and os.path.isfile(subscription_file))),
                "subscription_file_exists": bool(subscription_file and os.path.isfile(subscription_file)),
                "max_nodes": int(conf.airportMaxNodes),
                "nodes_in_pool": stats.get("airport_nodes", 0),
            },
        }
        if store.enabled:
            result["gateway"] = store.getGatewaySummary(hours)
            result["chains"] = store.getChainStats(hours)
            result["config"] = _sanitizeConfig(monitorApi._configSummary(store))
        else:
            result["monitor_enabled"] = False
        return result

    def _tool_pool_count(self, arguments):
        proxies = self._getHandler().getAll()
        protocols = Counter()
        https_support = Counter()
        sources = Counter()
        for proxy in proxies:
            protocols[str(proxy.protocol or "http")] += 1
            https_support["https" if proxy.https else "http"] += 1
            raw = str(proxy.source or "").strip()
            first = raw.split("/")[0] if raw else "unknown"
            sources[first or "unknown"] += 1
        return {
            "count": len(proxies),
            "protocol": dict(protocols.most_common()),
            "https_support": {
                "https": https_support.get("https", 0),
                "http": https_support.get("http", 0),
            },
            "sources": dict(sources.most_common()),
        }

    def _tool_pool_list(self, arguments):
        protocol = self._protocolArg(arguments.get("protocol"))
        source = self._optionalString(arguments, "source")
        https = self._optionalBool(arguments, "https")
        healthy = self._optionalBool(arguments, "healthy")
        last_status = self._optionalBool(arguments, "last_status")
        limit = self._intArg(arguments, "limit", 20, 1, 200)
        offset = self._intArg(arguments, "offset", 0, 0, 1000000)

        items = list(self._getHandler().getAll() or [])
        if protocol:
            items = [item for item in items if str(item.protocol or "http").lower() == protocol]
        if source:
            token = source.lower()
            items = [item for item in items if token in str(item.source or "").lower()]
        if https is not None:
            items = [item for item in items if bool(item.https) == https]
        if healthy is not None:
            items = [item for item in items if (int(item.fail_count or 0) == 0) == healthy]
        if last_status is not None:
            items = [item for item in items if item.last_status is last_status]
        items.sort(key=lambda item: item.proxy)
        total = len(items)
        page = items[offset:offset + limit]
        return {
            "total": total,
            "offset": offset,
            "limit": limit,
            "returned": len(page),
            "items": [self._proxyItem(item) for item in page],
        }

    def _tool_proxy_get(self, arguments):
        protocol = self._protocolArg(arguments.get("protocol"))
        source = self._optionalString(arguments, "source")
        https = self._optionalBool(arguments, "https") is True
        requested = arguments.get("strategy")
        try:
            strategy = self._resolveStrategy(requested)
        except UnknownStrategyError:
            raise ToolError("未知策略: %s，可选: %s" % (requested, ", ".join(SUPPORTED_STRATEGIES)))
        key = "mcp:get:%s" % ("https" if https else "http")
        kwargs = {}
        if protocol:
            kwargs["protocol"] = protocol
        if source:
            kwargs["source"] = source
        proxy = self._getHandler().get(https, strategy=strategy, key=key, **kwargs)
        if not proxy:
            return {
                "found": False,
                "strategy": strategy,
                "message": "代理池中没有符合条件的可用代理",
                "filters": {"protocol": protocol, "source": source, "https": https},
            }
        return {
            "found": True,
            "strategy": strategy,
            "proxy": self._proxyItem(proxy),
        }

    def _tool_proxy_delete(self, arguments):
        address = self._requiredString(arguments, "proxy")
        if ":" not in address or address.startswith(":") or address.endswith(":"):
            raise ToolError("proxy 参数格式应为 host:port，例如 1.2.3.4:8080")
        result = self._getHandler().delete(Proxy(address))
        return {"proxy": address, "deleted": bool(result)}

    def _tool_strategy_get(self, arguments):
        from monitor import monitorApi
        return {"strategy": monitorApi._strategyState(self._getStore())}

    def _tool_strategy_set(self, arguments):
        from monitor import monitorApi
        raw = self._requiredString(arguments, "strategy")
        store = self._getStore()
        if not store.enabled:
            raise ToolError("监控存储未启用（MONITOR_ENABLED=false），无法保存运行时策略")
        if raw.lower() in ("default", "config"):
            value = None
        else:
            try:
                value = normalizeStrategy(raw)
            except UnknownStrategyError:
                raise ToolError("未知策略: %s，可选: %s 或 default" % (
                    raw, ", ".join(SUPPORTED_STRATEGIES)))
        if not store.setRuntimeStrategy(value):
            raise ToolError("保存运行时策略失败")
        return {"strategy": monitorApi._strategyState(store)}

    def _tool_config_get(self, arguments):
        from monitor import monitorApi
        store = self._getStore()
        summary = monitorApi._configSummary(store)
        overrides = sorted(store.getRuntimeConfig().keys()) if store.enabled else []
        return {"config": _sanitizeConfig(summary), "runtime_overrides": overrides}

    def _tool_config_update(self, arguments):
        from monitor import monitorApi
        payload = {}
        if "airport" in arguments and arguments.get("airport") is not None:
            if not isinstance(arguments["airport"], dict):
                raise ToolError("airport 必须是对象")
            payload["airport"] = arguments["airport"]
        if "chain" in arguments and arguments.get("chain") is not None:
            if not isinstance(arguments["chain"], dict):
                raise ToolError("chain 必须是对象")
            payload["chain"] = arguments["chain"]
        if not payload:
            raise ToolError("至少提供 airport 或 chain 配置中的一项")
        try:
            patch = monitorApi._buildConfigOverrides(payload)
        except ValueError as error:
            raise ToolError(str(error))
        if not patch:
            raise ToolError("没有可更新的配置字段（airport/chain 下均为空或字段名不受支持）")
        store = self._getStore()
        if not store.enabled:
            raise ToolError("监控存储未启用（MONITOR_ENABLED=false），无法保存运行时配置")
        overrides = store.getRuntimeConfig()
        overrides.update(patch)
        if not store.setRuntimeConfig(overrides):
            raise ToolError("保存运行时配置失败")
        return {
            "updated": sorted(patch.keys()),
            "config": _sanitizeConfig(monitorApi._configSummary(store)),
            "runtime_overrides": sorted(overrides.keys()),
            "note": "机场节点配置由调度器下一轮采集生效（≤5 分钟）；多级代理链配置网关约 2 秒内热生效并持久化",
        }

    def _tool_config_reset(self, arguments):
        from monitor import monitorApi
        store = self._getStore()
        if not store.enabled:
            raise ToolError("监控存储未启用（MONITOR_ENABLED=false），无法重置运行时配置")
        if not store.clearRuntimeConfig():
            raise ToolError("清除运行时配置失败")
        return {
            "cleared": True,
            "config": _sanitizeConfig(monitorApi._configSummary(store)),
            "runtime_overrides": [],
        }

    def _tool_chain_stats(self, arguments):
        store = self._getStore()
        if not store.enabled:
            raise ToolError("监控存储未启用（MONITOR_ENABLED=false），无法读取代理链统计")
        hours = self._intArg(arguments, "hours", 24, 1, 168)
        top = self._intArg(arguments, "top", 10, 1, 50)
        return {"hours": hours, "top": top, "chains": store.getChainStats(hours, top=top)}

    def _tool_fetch_url(self, arguments):
        conf = self._getConf()
        url = self._requiredString(arguments, "url")
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ToolError("url 必须是 http:// 或 https:// 开头的完整地址")
        method = str(arguments.get("method") or "GET").upper()
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"):
            raise ToolError("不支持的 method: %s" % method)
        headers = arguments.get("headers") or {}
        if not isinstance(headers, dict):
            raise ToolError("headers 必须是对象")
        clean_headers = {}
        for key, value in headers.items():
            if not isinstance(key, str) or not isinstance(value, (str, int, float)):
                raise ToolError("headers 的键和值都必须是字符串")
            clean_headers[key] = str(value)
        body = arguments.get("body")
        if body is not None and not isinstance(body, str):
            raise ToolError("body 必须是字符串")
        timeout = self._numArg(arguments, "timeout", float(conf.mcpFetchTimeout), 1, 120)
        max_bytes = self._intArg(arguments, "max_bytes", int(conf.mcpFetchMaxBytes), 256, 1048576)
        requested_strategy = arguments.get("strategy")
        strategy_override = None
        if requested_strategy not in (None, ""):
            try:
                strategy_override = normalizeStrategy(requested_strategy)
            except UnknownStrategyError:
                raise ToolError("未知策略: %s，可选: %s" % (
                    requested_strategy, ", ".join(SUPPORTED_STRATEGIES)))

        https_needed = parsed.scheme == "https"
        gw_host = str(conf.gatewayHost or "").strip()
        if gw_host in ("", "0.0.0.0", "::", "[::]"):
            gw_host = "127.0.0.1"
        gw_port = int(conf.gatewayPort)
        use_gateway = False
        if conf.gatewayEnabled:
            try:
                probe = socket.create_connection((gw_host, gw_port), timeout=0.6)
                probe.close()
                use_gateway = True
            except OSError:
                use_gateway = False

        proxy = None
        if use_gateway:
            via = "gateway"
            auth = str(conf.gatewayAuth or "")
            credential = ""
            if auth:
                if ":" in auth:
                    user, password = auth.split(":", 1)
                    gateway_user = strategy_override or user
                    credential = "%s:%s@" % (quote(gateway_user, safe=""), quote(password, safe=""))
                else:
                    gateway_user = strategy_override or auth
                    credential = "%s:@" % quote(gateway_user, safe="")
            elif strategy_override:
                # 无网关认证时也可用 Proxy-Authorization 用户名临时指定策略（密码任意）
                credential = "%s:x@" % quote(strategy_override, safe="")
            gateway_url = "http://%s%s:%d" % (credential, gw_host, gw_port)
            proxies = {"http": gateway_url, "https": gateway_url}
            proxy_label = "gateway %s:%d" % (gw_host, gw_port)
        else:
            via = "direct"
            strategy = strategy_override or self._resolveStrategy()
            key = "mcp:fetch:%s" % ("https" if https_needed else "http")
            handler = self._getHandler()
            proxy = handler.get(https_needed, strategy=strategy, key=key)
            if not proxy:
                # 优先支持 HTTPS 的代理没有候选时，放宽限制再选一次
                proxy = handler.get(False, strategy=strategy, key=key)
            if not proxy:
                raise ToolError("网关未运行且代理池中没有可用代理，无法发起请求",
                                code="no_proxy", retryable=True)
            proxy_url = proxy.proxy_url
            proxies = {"http": proxy_url, "https": proxy_url}
            proxy_label = proxy.proxy

        started = time.time()
        response = None
        request_headers = {
            key: value for key, value in clean_headers.items()
            if key.lower() != "x-proxypool-timeout"
        }
        if use_gateway:
            # 让网关在客户端超时前收尾（总时限覆盖重试与多级链，避免调用方无限等待）
            request_headers["X-ProxyPool-Timeout"] = "%.2f" % max(timeout - 0.5, 0.3)
        try:
            response = requests.request(
                method,
                url,
                headers=request_headers,
                data=body.encode("utf-8") if body is not None else None,
                proxies=proxies,
                timeout=timeout,
                stream=True,
                allow_redirects=(method != "HEAD"),
            )
            if (response.status_code == 504
                    and str(response.headers.get("X-ProxyPool-Error", "")).lower()
                    == "gateway-timeout"):
                raise ToolError(
                    "请求超时（timeout=%.1fs）：网关在时限内未能通过代理池完成请求；"
                    "可提高 timeout、降低 GATEWAY_CHAIN_MAX，或先增加更稳定的代理源" % timeout,
                    code="timeout", retryable=True,
                )
            chunks = []
            total = 0
            truncated = False
            if method != "HEAD":
                for chunk in response.iter_content(chunk_size=8192):
                    if not chunk:
                        continue
                    remaining = max_bytes - total
                    if len(chunk) > remaining:
                        chunks.append(chunk[:remaining])
                        total += remaining
                        truncated = True
                        break
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= max_bytes:
                        truncated = True
                        break
            raw_body = b"".join(chunks)
            encoding = response.encoding
            content_type = response.headers.get("Content-Type", "")
            if not encoding or encoding.lower() == "iso-8859-1":
                match = re.search(r"charset=([\w-]+)", content_type, re.I)
                encoding = match.group(1) if match else "utf-8"
            try:
                text = raw_body.decode(encoding, errors="replace")
            except LookupError:
                text = raw_body.decode("utf-8", errors="replace")
            result = {
                "status": response.status_code,
                "url": url,
                "final_url": response.url,
                "via": via,
                "proxy": proxy_label,
                "elapsed_ms": int((time.time() - started) * 1000),
                "truncated": truncated,
                "headers": dict(response.headers),
                "body": text,
            }
            if response.headers.get("X-ProxyPool-WAF"):
                result["waf"] = response.headers.get("X-ProxyPool-WAF")
            return result
        except requests.exceptions.Timeout as error:
            raise ToolError(
                "请求超时（timeout=%.1fs，via=%s）：%s；可提高 timeout、"
                "降低或关闭多级代理链 GATEWAY_CHAIN_MAX，或换用更稳定的代理源" % (
                    timeout, via, str(error)[:300]),
                code="timeout", retryable=True,
            )
        except requests.exceptions.RequestException as error:
            elapsed = time.time() - started
            if via == "gateway" and elapsed >= timeout * 0.85:
                raise ToolError(
                    "请求超时（timeout=%.1fs，via=%s，elapsed=%.1fs）：网关未在时限内返回；"
                    "可提高 timeout 或检查代理池质量。原始错误: %s" % (
                        timeout, via, elapsed, str(error)[:250]),
                    code="timeout", retryable=True,
                )
            raise ToolError("请求失败（via=%s）: %s" % (via, str(error)[:400]),
                            code="upstream_error", retryable=True)
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # WAF 指纹规则
    # ------------------------------------------------------------------
    def _tool_waf_rules_list(self, arguments):
        from monitor import monitorApi
        return monitorApi._wafRulesPayload(self._getStore())

    def _tool_waf_rule_save(self, arguments):
        from monitor import monitorApi
        store = self._getStore()
        if not store.enabled:
            raise ToolError("监控存储未启用（MONITOR_ENABLED=false），无法保存 WAF 指纹规则")
        try:
            saved = monitorApi._saveWafRule(store, arguments)
        except (ValueError, RuntimeError) as error:
            raise ToolError(str(error))
        payload = monitorApi._wafRulesPayload(store)
        return {
            "saved": saved["name"],
            "rule": monitorApi._findWafRuleEntry(payload["rules"], saved["name"]),
            "rules": payload["rules"],
            "counts": payload["counts"],
            "enabled": payload["enabled"],
            "threshold": payload["threshold"],
            "note": "WAF 指纹保存后网关约 2 秒内热生效，无需重启",
        }

    def _tool_waf_rule_delete(self, arguments):
        from monitor import monitorApi
        store = self._getStore()
        if not store.enabled:
            raise ToolError("监控存储未启用（MONITOR_ENABLED=false），无法修改 WAF 指纹规则")
        name = self._requiredString(arguments, "name")
        try:
            result = monitorApi._deleteWafRule(store, name)
        except (ValueError, RuntimeError) as error:
            raise ToolError(str(error))
        payload = monitorApi._wafRulesPayload(store)
        return {
            "name": result["name"],
            "deleted": result["deleted"],
            "restored": result["restored"],
            "rules": payload["rules"],
            "counts": payload["counts"],
            "enabled": payload["enabled"],
            "threshold": payload["threshold"],
            "note": "WAF 指纹修改后网关约 2 秒内热生效，无需重启",
        }

    # ------------------------------------------------------------------
    # 资源
    # ------------------------------------------------------------------
    def _resourcesList(self, params):
        return {"resources": self._resources}

    def _resourcesTemplatesList(self, params):
        return {"resourceTemplates": []}

    def _resourcesRead(self, params):
        import json
        uri = params.get("uri")
        if uri == "proxy-pool://status":
            payload = self._tool_pool_status({})
        elif uri == "proxy-pool://config":
            payload = self._tool_config_get({})
        else:
            raise RpcError(RESOURCE_NOT_FOUND, "Resource not found: %s" % uri,
                           {"uri": uri, "available": [item["uri"] for item in self._resources]})
        return {
            "contents": [{
                "uri": uri,
                "mimeType": "application/json",
                "text": json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            }]
        }

    # ------------------------------------------------------------------
    # 提示
    # ------------------------------------------------------------------
    def _promptsList(self, params):
        return {"prompts": self._prompts}

    def _promptsGet(self, params):
        name = params.get("name")
        if name != "proxy_pool_health_check":
            raise RpcError(INVALID_PARAMS, "Unknown prompt: %s" % name,
                           {"availablePrompts": [item["name"] for item in self._prompts]})
        text = (
            "请调用 pool_status 和 chain_stats 工具，必要时调用 config_get，检查当前代理池健康状态："
            "1）代理总数、实际协议分布、机场节点与免费代理各有多少；"
            "2）当前生效策略、多级代理链及机场节点配置；"
            "3）最近 24 小时网关请求成功率与代理链统计；"
            "4）指出异常或风险并给出具体可执行的建议。"
            "本次仅做只读检查，不要修改配置、不要删除代理。"
        )
        return {
            "description": "代理池健康检查（只读）",
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }
