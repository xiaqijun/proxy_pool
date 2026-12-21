# MCP 服务（AI Agent 接入）

ProxyPool 内置 **MCP（Model Context Protocol）服务端**，让 Claude Desktop、Claude Code、Cursor、DSH 等支持 MCP 的 AI 客户端直接查询、管理代理池并在线修改配置。

- 协议：JSON-RPC 2.0；支持协议版本 `2025-06-18`、`2025-03-26`、`2024-11-05`（客户端请求其他版本时回落到 `2025-06-18`）
- 传输：
  - **stdio**（推荐本地客户端使用）：`python proxyPool.py mcp`
  - **Streamable HTTP**：随 API 服务挂载在 `http://HOST:PORT/mcp`（默认 `http://127.0.0.1:5010/mcp`）；也可独立启动
- 依赖：仅使用现有 Flask / requests / Redis 客户端，**无需安装额外包**
- 提供：15 个工具、2 个资源、1 个提示模板

## 1. stdio 方式（本地 AI 客户端）

### 手动验证

```powershell
cd E:\github\proxy_pool
python proxyPool.py mcp
```

stdio 模式下 **stdout 只输出 JSON-RPC 协议消息**（无 banner、无日志）；日志写入 stderr / `log/`。客户端关闭 stdin 或进程收到中断后退出。

### 客户端配置示例

把下面的 `command` 换成你的 Python 可执行文件（建议绝对路径），`args` 指向仓库内的 `proxyPool.py`。需要环境变量（例如自定义 `MONITOR_DB_PATH`、`REDIS` 连接等）时放进 `env` 对象。

```json
{
  "mcpServers": {
    "proxy-pool": {
      "command": "python",
      "args": ["E:\\github\\proxy_pool\\proxyPool.py", "mcp"],
      "env": {
        "PYTHONUTF8": "1"
      }
    }
  }
}
```

- **Claude Desktop**：写入 `claude_desktop_config.json`（Windows 位于 `%APPDATA%\Claude\claude_desktop_config.json`），重启客户端。
- **Cursor**：写入项目 `.cursor/mcp.json` 或全局 `~/.cursor/mcp.json`。
- **Claude Code**：`claude mcp add proxy-pool -- python E:\github\proxy_pool\proxyPool.py mcp`
- **DSH / 其他 MCP 客户端**：选择 stdio 类型，command 填 Python 路径，args 填 `["E:\\github\\proxy_pool\\proxyPool.py", "mcp"]`。如果客户端支持配置 `cwd`，设为项目根目录最稳。

> 注意：`command` 使用 `python` 时必须是装有本项目依赖（`requirements.txt`）的解释器；Windows 下如遇中文输出乱码，可在 `env` 中加 `PYTHONUTF8=1`。

## 2. Streamable HTTP 方式

### 随 API 服务启动（默认）

`python proxyPool.py server` 或 `python proxyPool.py all` 启动后：

- MCP 端点：`POST/GET/DELETE http://HOST:PORT/mcp`（默认 `http://127.0.0.1:5010/mcp`）
- 根接口 `GET /` 会返回 `"mcp": "/mcp"`
- 由 `MCP_ENABLED` 控制是否启用（默认 `True`，设为 `false` 时返回 404）

### 独立启动（仅 MCP）

```powershell
python proxyPool.py mcp --transport http --host 127.0.0.1 --port 5012
# 端点：http://127.0.0.1:5012/mcp
# 健康检查：GET http://127.0.0.1:5012/health
```

独立进程同样直接读写 Redis 与监控 SQLite，可与 API/调度器进程并行运行。默认只监听 `127.0.0.1`；暴露到其它机器时请设置 `MCP_AUTH_TOKEN`。

### 客户端配置示例

在客户端中新增 **Streamable HTTP** 类型的 MCP 服务器，URL 填 `http://127.0.0.1:5010/mcp`。不同客户端配置键名略有差异，常见写法：

```json
{
  "mcpServers": {
    "proxy-pool": {
      "type": "http",
      "url": "http://127.0.0.1:5010/mcp"
    }
  }
}
```

### 协议要点

- **会话**：`initialize` 请求成功后响应头返回 `Mcp-Session-Id`；之后的请求需带 `Mcp-Session-Id` 请求头。会话 24 小时过期；`DELETE /mcp` + `Mcp-Session-Id` 主动结束会话；未知会话返回 404。
- **通知**：`notifications/initialized` 等无 `id` 消息返回 `202 Accepted` 空响应。
- **响应**：本服务以 `application/json` 直接返回 JSON-RPC 响应；`GET /mcp` 不提供 SSE 推送流（返回 405，`Allow: POST, DELETE`）。客户端应优先使用 POST 请求/响应模式。
- **请求头**：建议带上 `Content-Type: application/json`、`Accept: application/json, text/event-stream`。如带 `MCP-Protocol-Version`，必须是上述受支持版本之一。
- **鉴权**：设置 `MCP_AUTH_TOKEN` 后，所有 `/mcp` 请求须带 `Authorization: Bearer <token>`，否则返回 401；未设置时不校验（仅建议本机/内网使用）。
- **Origin 校验**：如果浏览器发送 `Origin` 头，仅接受 `localhost` / `127.0.0.1` / `::1`，其它来源返回 403（防 DNS rebinding）。
- **请求体上限**：2MB；批量 JSON-RPC（数组）支持，但客户端一般用单条。

### curl 快速验证

```powershell
# 1) initialize（保存响应头里的 Mcp-Session-Id）
$resp = curl.exe -sS -D - -X POST http://127.0.0.1:5010/mcp `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{\"protocolVersion\":\"2025-06-18\",\"capabilities\":{},\"clientInfo\":{\"name\":\"curl\",\"version\":\"1.0\"}}}'
$sid = ($resp | Select-String -Pattern 'Mcp-Session-Id:\s*(\S+)').Matches.Groups[1].Value

# 2) 列出工具
curl.exe -sS -X POST http://127.0.0.1:5010/mcp `
  -H "Content-Type: application/json" `
  -H "Mcp-Session-Id: $sid" `
  -d '{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list\"}'

# 3) 调用 pool_status
curl.exe -sS -X POST http://127.0.0.1:5010/mcp `
  -H "Content-Type: application/json" `
  -H "Mcp-Session-Id: $sid" `
  -d '{\"jsonrpc\":\"2.0\",\"id\":3,\"method\":\"tools/call\",\"params\":{\"name\":\"pool_status\",\"arguments\":{}}}'
```

如果设置了 `MCP_AUTH_TOKEN`，每个请求加 `-H "Authorization: Bearer <token>"`。

## 3. 工具列表

| 工具 | 说明 | 主要参数 |
|---|---|---|
| `pool_status` | 代理池概况：总数、实际协议分布、HTTPS 支持数、来源/地区、机场节点数、当前策略、网关/代理链统计与脱敏配置 | `hours`（1~168，默认 24） |
| `pool_count` | 数量分布：总数、实际协议、HTTPS 支持、一级来源 | 无 |
| `pool_list` | 列出代理及元数据（地址、协议、`https`、来源、地区、健康度、`proxy_url`） | `protocol`、`source`、`https`、`healthy`、`last_status`、`limit`（默认 20，≤200）、`offset` |
| `proxy_get` | 按策略获取一个可用代理（不删除），返回 `host:port`、`proxy_url`（如 `socks5h://127.0.0.1:21001`）与元数据 | `strategy`（默认当前生效策略）、`protocol`、`source`、`https` |
| `proxy_delete` | 从池中删除指定代理 | `proxy`（`host:port`，必填） |
| `strategy_get` | 读取当前策略、配置默认策略、运行时覆盖与可选策略 | 无 |
| `strategy_set` | 设置运行时默认策略（对 API、网关默认策略与 `proxy_get` 生效并持久化）；`default` 恢复配置默认 | `strategy`：`random`/`round_robin`/`weighted`/`default` |
| `config_get` | 读取当前配置摘要与运行时覆盖（订阅地址脱敏） | 无 |
| `config_update` | 保存机场节点 / 多级代理链运行时配置（与工作台共用 SQLite，持久化） | `airport`：`enabled`、`subscription_url`、`max_nodes`；`chain`：`enabled`、`max`、`random`、`prefer_airport`、`hop_strategies`、`hop_sources` |
| `config_reset` | 清除运行时配置覆盖，恢复 `setting.py`/环境变量默认值（不影响策略覆盖） | 无 |
| `chain_stats` | 网关多级代理链统计：请求、成功率、平均级数、级数分布、Top 链路、第一级 | `hours`（1~168）、`top`（1~50） |
| `fetch_url` | 通过网关（优先）或池内代理发起 HTTP 请求，返回状态、响应头、响应体（默认上限 64KB，超出 `truncated=true`）、耗时；`timeout` 为整次调用总时限，失败返回结构化错误 | `url`（必填）、`method`、`headers`、`body`、`timeout`（总时限，默认 30s）、`max_bytes`、`strategy`（经网关/直连均生效） |
| `waf_rules_list` | 列出当前生效的 WAF 指纹规则（内置/已修改内置/自定义）及全局阈值、统计 | 无 |
| `waf_rule_save` | 新增自定义 WAF 指纹或修改已有指纹（与内置规则同名时为覆盖）；可只提交要修改字段 | `name`（必填）、`title`、`enabled`、`headers` [{`name`,`value`,`score`}]、`keywords` [{`value`,`score`}]、`status_codes`、`threshold`（1~20 或省略） |
| `waf_rule_delete` | 删除自定义 WAF 指纹；对内置指纹则移除修改、恢复默认定义 | `name`（必填） |

工具统一返回 MCP `CallToolResult`：

- `content[0].text`：格式化 JSON 文本；
- `structuredContent`：同结构对象，便于程序化读取；
- 业务错误（如无可用代理、参数校验失败）返回 `isError: true`，不会中断会话；
- 业务错误结果的 `structuredContent` 含 `error_type` 与 `retryable`，便于 Agent 决策：`error_type` 取 `invalid_argument` / `timeout` / `no_proxy` / `upstream_error` / `internal_error`；超时、无代理、上游连接失败时 `retryable=true`（可增大 `timeout`、指定 `strategy="weighted"` 或稍后重试）；
- 未知工具/未知方法等协议错误返回 JSON-RPC error（`-32602` / `-32601` 等）。

### 配置修改的生效时机

- **机场节点**（`airport.enabled` / `subscription_url` / `max_nodes`）：保存到监控 SQLite 的 `runtime_config_override`，优先级高于 `setting.py` 与环境变量；调度器在下一轮采集（≤5 分钟）生效，停用时会停止 sing-box。
- **多级代理链**（`chain.*`）：网关在下一个请求热加载（约 2 秒缓存），无需重启。
- 完整订阅地址只保存在 SQLite 中；MCP 输出（`config_get`、`config_update`、资源 `proxy-pool://config`）会把 query 部分脱敏为 `?***`，并给出 `subscription_url_configured`。
- `strategy_set` 与工作台的策略切换共用 `strategy_override`，对 `/get`、网关默认策略和后续 `proxy_get` 生效。

### `fetch_url` 行为

1. 若 `GATEWAY_ENABLED=true` 且网关端口可连接，则通过 `http://<GATEWAY_HOST>:<GATEWAY_PORT>` 发起请求，自动享受网关的代理选择、重试、WAF 检测与多级代理链；如配置了 `GATEWAY_AUTH`，会使用该 Basic 认证连接网关。若指定 `strategy`，会通过 `Proxy-Authorization` 用户名临时切换网关的策略（`weighted` 按校验成功率加权，通常比 `random` 更适合不稳定免费代理）。
2. 否则回退为直接从代理池取一个代理（按 `strategy` 或当前生效策略；HTTPS 目标优先支持 HTTPS 的代理），通过该代理请求。
3. **总时限**：`timeout`（秒，默认 `MCP_FETCH_TIMEOUT=30`，可设 1~120）是整次调用的总预算。经网关时自动附带 `X-ProxyPool-Timeout: <timeout-0.5s>`，网关按重试次数分摊单次尝试的响应头/握手超时，并在超时前返回 `504 Gateway Timeout`（`X-ProxyPool-Error: gateway-timeout`）；MCP 将其转换为 `isError=true`、`error_type="timeout"`、`retryable=true` 的工具结果，同时覆盖直接连接的 `ReadTimeout`。
4. 仅支持 `http://` / `https://` 目标；响应体默认最多 64KB（`MCP_FETCH_MAX_BYTES`，可在参数中调整到 1MB 以内）；只返回文本解码后的 body；`X-ProxyPool-Timeout` 为网关内部请求头，不会转发给上游代理或目标站。
5. 网关/代理不可用、超时或目标地址非法时返回 `isError: true` 及原因与结构化 `error_type`。

**Agent 使用建议**：先用 `pool_status` 看健康代理数与当前策略；请求外部 URL 时把 `timeout` 设为 15~25s，优先用 `strategy: "weighted"`；若频繁超时，检查机场订阅是否已启用、免费代理占比是否过高，并降低 `GATEWAY_CHAIN_MAX`（3 级链会显著放大延迟）；收到 `error_type="timeout"` 后再适度增大 `timeout` 重试一次，避免无限重试。

### WAF 指纹规则

- 内置指纹共 15 条（`cloudflare`、`akamai`、`aws_waf`、`imperva`、`sucuri`、`f5_bigip`、`modsecurity`、`barracuda`、`fortiweb`、`aliyun_waf`、`tencent_waf`、`baidu_yunjiasu`、`safedog`、`knownsec`、`generic`）；使用内置规则名保存即作为该规则的运行时覆盖（未提交字段保留当前值）；
- 能添加的信号：响应头（`name` 必填，支持 `x-waf-*` 这样的 `*` 后缀前缀匹配；`value` 可选，不区分大小写；`score` 1~20，默认 2）、关键词（不区分大小写，自动解压 gzip/deflate 与 chunked；`score` 1~20，默认 2）、状态码（100~599；仅在其他信号命中时额外 +1 分，不能单独判定）；每条规则至少需要一个响应头或关键词信号；
- 命中判定：同一规则内所有命中的响应头/关键词分值累加，达到该规则 `threshold`（未设置时使用全局 `WAF_SCORE_THRESHOLD`）即判定命中；`enabled=false` 的规则跳过；规则名允许字母/数字/下划线/点/连字符（`custom` 为保留名）；
- 规则覆盖保存于监控 SQLite 的 `waf_rules_override`（与工作台共享）；保存/删除后网关在下一个请求热加载（读取缓存约 2 秒），无需重启；网关的 `WAF_DETECT_ENABLED` 仍由 `setting.py` 控制；
- 可用 `waf_rules_list` 查看当前规则与 `counts`（`builtin`/`overridden`/`custom`）；`waf_rule_delete` 删除自定义规则或恢复内置默认；MCP 不提供"恢复全部默认"工具，可在工作台一键重置；
- 与旧的环境变量规则（`WAF_CUSTOM_HEADERS` / `WAF_CUSTOM_KEYWORDS` / `WAF_CUSTOM_STATUS`，命中记为 `custom`）兼容共存。

## 4. 资源与提示

| 资源 URI | 说明 |
|---|---|
| `proxy-pool://status` | 与 `pool_status` 相同结构的 JSON（24h 统计） |
| `proxy-pool://config` | 与 `config_get` 相同结构的 JSON（订阅地址脱敏） |

| 提示 | 说明 |
|---|---|
| `proxy_pool_health_check` | 引导模型以只读方式调用 `pool_status`、`chain_stats`、`config_get`，检查代理池与链路健康并给出建议 |

## 5. 配置项

所有配置都在 `setting.py`，可用同名环境变量覆盖（见 [.env.example](../.env.example)）：

| 配置 | 默认值 | 说明 |
|---|---|---|
| `MCP_ENABLED` | `True` | 是否在 API 服务挂载 `/mcp`；`false` 时端点返回 404（stdio 不依赖该开关） |
| `MCP_AUTH_TOKEN` | `""` | HTTP 端点 Bearer 令牌；为空不校验。公网/局域网暴露时请设置 |
| `MCP_FETCH_TIMEOUT` | `30` | `fetch_url` 默认超时（秒） |
| `MCP_FETCH_MAX_BYTES` | `65536` | `fetch_url` 默认最大读取响应体字节数 |

## 6. 兼容性与安全建议

- **stdio 优先**：本地 AI 客户端建议直接用 stdio，不暴露网络端口。
- **HTTP 暴露**：绑定 `127.0.0.1` 或设置 `MCP_AUTH_TOKEN`；`MCP` 工具与工作台是管理面能力（含删除代理、修改配置、经代理发起请求），不要无认证暴露到公网。
- **协议覆盖范围**：仅实现工具/资源/提示与初始化握手，未实现 `sampling`、`roots`、`elicitation`、进度通知、工具列表变更通知、资源订阅、服务端 SSE 推送和会话恢复；协议版本以 `initialize` 协商结果为准。
- **与工作台互通**：MCP、工作台、API、网关共享同一 Redis 代理池与监控 SQLite；运行时配置、策略覆盖与 WAF 指纹覆盖实时互通。
- **多进程/多 worker**：Streamable HTTP 会话保存在当前进程内存；若 API 以多 worker（gunicorn）部署，客户端应保持同一会话命中同一 worker（通常单客户端连续请求即可；负载均衡下需要会话粘性，或直接使用 stdio）。
- **测试**：`tests/unit/test_mcp_server.py`、`tests/api/test_mcp_api.py`。
