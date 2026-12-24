# CLAUDE.md

本文件为 Claude Code (claude.ai/code) 在本仓库中工作时提供指导。

## 技术栈
Python (3.8–3.11)、Flask (API)、Redis/SSDB (代理存储)、SQLite (监控指标)、APScheduler (调度)、React + Vite (监控工作台)。Python 依赖版本固定记录在 `requirements.txt` 中，前端依赖见 `dashboard/package.json`。

## 常用命令
- 安装依赖：`pip install -r requirements.txt`
- 运行代理爬取/验证调度器：`python proxyPool.py schedule`
- 运行 API 服务器：`python proxyPool.py server`
- 查看启用的代理源（含协议）：`python proxyPool.py fetcher`
- 机场节点管理：`python proxyPool.py airport --install/--check/--sync`（安装 sing-box / 校验节点 / 刷新订阅）
- 启动 MCP 服务：`python proxyPool.py mcp`（stdio）；`python proxyPool.py mcp --transport http --port 5012`（独立 Streamable HTTP；随 API 服务挂载于 `/mcp`）
- 构建监控工作台：`cd dashboard && npm install && npm run build`
- 开发监控工作台：`cd dashboard && npm run dev`
- 生产部署：`cp .env.example .env && docker compose -f docker-compose.prod.yml up -d --build`
- 运行单元测试：`pytest tests/unit/`
- 运行 API 测试：`pytest tests/api/`
- 运行集成测试（需真实 Redis）：`pytest tests/integration/ -m integration`
- 运行全部测试：`pytest`
- 查看覆盖率：`pytest --cov=. --cov-report=term-missing`

## 测试

### 目录结构
```
tests/
├── conftest.py              # 共享 fixtures（app、client、fake_redis、proxy_obj、reset_singleton）
├── unit/                    # 纯逻辑，零外部依赖
│   ├── test_proxy.py        # Proxy 类：构造、序列化、setter、add_source
│   ├── test_db_client.py    # DbClient.parseDbConn URI 解析
│   ├── test_config.py       # ConfigHandler 环境变量覆盖
│   ├── test_validator.py    # formatValidator 正则匹配
│   ├── test_base_fetcher.py # BaseFetcher 基类（protocol 属性/解析方法）
│   ├── test_strategy.py     # 随机/轮询/加权策略与权重计算
│   ├── test_waf.py          # WAF 指纹、评分、自定义规则、压缩/chunked 解码
│   ├── test_gateway.py      # 网关头部解析、认证、策略解析
│   ├── test_gateway_forward.py # 网关 HTTP/HTTPS/WAF 真实转发（本地假上游）
│   ├── test_gateway_socks.py # 网关 SOCKS4/SOCKS5 上游转发（本地假 SOCKS 服务）
│   ├── test_gateway_chain.py # 网关多级代理链与匿名化请求头（本地假代理）
│   ├── test_airport_subscription.py # 机场订阅解析（ss/vmess/trojan/vless/hysteria2/base64/Clash）
│   ├── test_airport_manager.py # sing-box 配置生成、进程与端口管理
│   ├── test_airport_installer.py # sing-box 下载安装
│   ├── test_monitor_store.py # 监控 SQLite 快照/网关指标/代理链统计/WAF/策略
│   ├── test_waf_rules.py    # WAF 指纹模型、校验、运行时覆盖与检测
│   ├── test_gateway_waf_runtime.py # 网关 WAF 指纹热加载
│   ├── test_gateway_deadline.py # 网关单请求总时限与自适应超时
│   ├── test_gateway_auto_correct.py # 网关自动纠错：熔断/退避/半开探测/选路过滤
│   ├── test_local_upstream_guard.py # 禁止本机/回环地址作为网关上游与池选路过滤
│   ├── test_region.py       # 地区解析缓存/熔断/私有 IP 跳过
│   ├── test_mcp_server.py   # MCP 协议分发、工具/资源/提示、fetch_url、stdio
│   ├── test_fetcher_sources.py # 各 HTTPS/SOCKS5 代理源 fetch 逻辑
│   └── test_fetch.py        # 采集入口（机场节点同步 + 插件源归一化/发现）
├── api/                     # Flask 测试客户端，mock ProxyHandler
│   ├── test_proxy_api.py    # /get /pop /all /count /delete /strategies /gateway 全路由
│   └── test_monitor_api.py  # 工作台登录、概览、代理列表、策略、趋势等
│   └── test_mcp_api.py      # MCP Streamable HTTP 会话/鉴权/工具调用
└── integration/             # 需要真实 Redis，标记 @pytest.mark.integration
    ├── test_redis_client.py # RedisClient 完整 CRUD
    └── test_ssdb_client.py  # SsdbClient 完整 CRUD
```

### 测试分层
- **unit/**：不依赖外部服务，用 `unittest.mock` 或 `fakeredis` 模拟，CI 必跑
- **api/**：使用 Flask `app.test_client()`，mock 掉 `ProxyHandler`，不依赖数据库
- **integration/**：需要真实 Redis，通过 `@pytest.mark.integration` 标记，按需执行

### 测试依赖
`pytest`、`pytest-cov`、`fakeredis`（纯 Python Redis 模拟，无需真实服务）

### 关键约定
- 测试函数命名：`test_` 前缀 + 下划线命名（`test_get_with_https`）
- 每个测试前自动重置 `Singleton._inst`，避免单例泄漏
- 集成测试与单元测试共存：单元测试用 fakeredis 跑，集成测试标记后按需执行

## 高层架构
机场节点代理池项目，同步机场订阅节点（sing-box 本地 socks5 出口）并采集 HTTPS/SOCKS5 免费代理源，验证代理可用性、持久化存储到 Redis/SSDB，并通过 Flask RESTful API 与 MCP 服务提供代理能力。

### 核心组件
- **采集器** (`helper/fetch.py`)：调度器每轮创建 `Fetcher`，先调用 `AirportManager.sync()` 同步机场节点（本地 socks5 入口，`source="airport/<节点名>"`），再通过 `_discover_fetchers` 自动扫描 `fetcher/sources/` 加载 HTTPS/SOCKS5 插件源并多线程采集；采集结果统一交给校验队列。`setting.py` 的 `AIRPORT_ENABLED` 控制机场节点，`PROXY_FETCHER_EXCLUDE` 按类名禁用免费源。
- **爬取器** (`fetcher/`)：插件架构。`baseFetcher.py` 定义 `BaseFetcher` 基类（提供 `parseProxiesFromText`/`yieldUniqueProxies` 共享方法，约定 `name`/`url`/`enabled`/`protocol` 属性和 `fetch()` 方法）。每个代理源在 `sources/` 目录下独立文件，继承 `BaseFetcher`。`protocol` 支持 `http`/`https`/`socks4`/`socks5`，`fetch()` 可 yield `host:port` 或 `(host:port, protocol)` 二元组。当前仅保留 HTTPS/SOCKS5 源，纯 HTTP 源已移除。
- **机场节点** (`airport/`)：`subscription.py` 解析机场订阅（sing-box JSON / Clash YAML / base64 节点列表 / ss·vmess·trojan·vless·hysteria2 分享链接）；`manager.py` 生成 sing-box 配置、为每个节点分配本地 socks5 端口（`127.0.0.1:21001+`）并管理 sing-box 进程与订阅缓存；`installer.py` 负责下载安装 sing-box（`python proxyPool.py airport --install`）。机场节点以 `protocol=socks5`、`source=airport/<节点名>` 加入代理池，作为多级代理的第一级出口。
- **数据库层** (`db/`)：抽象 `dbClient` 接口，包含 Redis (`redisClient.py`) 和 SSDB (`ssdbClient.py`) 两种实现。通过 `setting.py` 中的 `DB_CONN` 配置连接（格式：`redis://:pwd@ip:port/db` 或 `ssdb://:pwd@ip:port`）。
- **调度器** (`helper/scheduler.py`)：基于 APScheduler 的定时任务，驱动机场节点同步并触发验证。时区通过 `setting.py` 中的 `TIMEZONE` 配置。
- **验证器** (`helper/validator.py`)：使用 `HTTP_URL` (http://www.baidu.com) 和 `HTTPS_URL` (https://www.qq.com) 测试代理，超时时间由 `VERIFY_TIMEOUT` 指定（默认 10 秒）。支持 HTTP/HTTPS/SOCKS4/SOCKS5 代理（SOCKS 依赖 PySocks，`requirements.txt` 已包含）。超过 `MAX_FAIL_COUNT` 的代理会被移除。当代理池数量低于 `POOL_SIZE_MIN`（默认 20）时触发重新爬取。
- **地区解析** (`helper/region.py`)：`RegionResolver`（Singleton）在原始校验成功后为公网代理解析国家码。默认 API `REGION_API_URL=https://ipwho.is/{ip}`（`REGION_LOOKUP_TIMEOUT=3`）；跳过内网/回环/保留地址；成功结果按 IP 缓存 6 小时；连续 3 次失败熔断 `REGION_LOOKUP_COOLDOWN=300` 秒，期间直接返回空字符串且不刷超时日志。`DoValidator.regionGetter` 调用 `getRegionResolver().resolve(ip)`（旧实现调用 `api.ip.sb` 并 2 秒超时，曾产生大量 `Read timed out` 日志）。
- **代理策略** (`helper/strategy.py`)：提供 `random`（随机）、`round_robin`（轮询）、`weighted`（按成功率加权）三种代理选择方式。`StrategyManager` 为单例；轮询游标保存在进程内，通过 key 隔离不同用途。
- **API** (`api/proxyApi.py`)：Flask 接口，包含以下端点：
  - `/get`：按策略获取一个代理（`?type=https` 筛选 HTTPS；`?strategy=random|round_robin|weighted` 指定更换方式；`?protocol=http|https|socks4|socks5` 按代理协议筛选；`?source=airport` 按来源筛选机场节点；`?format=text` 返回纯文本）
  - `/pop`：获取并删除一个代理
  - `/all`：列出所有代理
  - `/count`：代理数量统计
  - `/delete`：通过 `?proxy=host:port` 删除指定代理
  - `/strategies`：列出支持的更换方式
  - `/gateway`：查看网关配置
  - 服务运行在 `HOST:PORT`（默认 `0.0.0.0:5010`），配置来自 `setting.py`。
- **代理网关** (`gateway/proxyGateway.py`)：基于 asyncio 的稳定代理入口，客户端把 `GATEWAY_HOST:GATEWAY_PORT`（默认 `0.0.0.0:5011`）当 HTTP 代理使用。上游支持 HTTP/HTTPS/SOCKS4/SOCKS5 代理：普通请求转发绝对 URI，HTTPS 通过 CONNECT 隧道，SOCKS 上游先完成握手（SOCKS5 支持用户名密码认证）；每个请求按 `GATEWAY_STRATEGY` 选择上游代理，连接失败或 WAF 拦截时最多重试 `GATEWAY_RETRY` 次。开启 `GATEWAY_CHAIN_ENABLED` 后支持多级代理链（客户端 -> 代理1 -> 代理2 -> ... -> 目标，级数 `GATEWAY_CHAIN_MAX`，可随机、可优先机场节点），按 `GATEWAY_STRIP_HEADERS` 剥离匿名化相关请求头。可选 `GATEWAY_AUTH` Basic 认证，并允许用 `策略名:password` 作为认证信息临时切换策略。**单请求总时限**：内部请求头 `X-ProxyPool-Timeout`（秒，0.2~300，转发前移除）经 ContextVar（`_REQUEST_DEADLINE/_REQUEST_BUDGET/_REQUEST_STATE`）约束本次连接；`_headerTimeout()` 按总预算/重试次数分摊单次握手超时（至少 2s、不超过剩余时间），`_connectTimeout()` 不超过剩余时间；到时限且未开始响应时返回 `504 Gateway Timeout` + `X-ProxyPool-Error: gateway-timeout` 并 `recordGateway` 失败指标，已开始响应（如 CONNECT 已建立）则关闭连接。MCP `fetch_url` 自动附带该头（`max(timeout-0.5s, 0.3s)`）。
- **WAF 检测** (`helper/waf.py`)：对普通 HTTP 响应做指纹评分检测，内置 15 条指纹（Cloudflare、Akamai、AWS WAF、Imperva、Sucuri、F5、ModSecurity、Barracuda、FortiWeb、阿里云、腾讯云、百度云加速、安全狗、知道创宇、generic），并支持自定义响应头/关键词/状态码。`WafRule` 支持 `title`/`enabled`/`threshold`；运行时覆盖结构 `{"builtin": {name: rule}, "custom": [rule]}` 通过 `normalizeWafRule` / `effectiveWafRuleEntries` / `buildWafRules` 校验与生效，规则命中分值为信号累加（默认每个信号 2 分、1~20），达到规则阈值（未设则用全局 `WAF_SCORE_THRESHOLD`）即命中，状态码仅加分不单独触发。命中后网关自动切换代理；所有代理都被拦截时返回最后一次 WAF 响应并附加 `X-ProxyPool-WAF` 头。HTTPS CONNECT 隧道不可检测。
- **网关自动纠错** (`gateway/proxyGateway.py`)：`GATEWAY_AUTO_CORRECT` 默认开启。`_health`（加锁）按最终出口代理记录连续失败；`_markProxyFailure` 达阈值后熔断，冷却初始 `GATEWAY_HEALTH_COOLDOWN` 并指数退避到 `GATEWAY_HEALTH_MAX_COOLDOWN`，`_markProxySuccess` 清零恢复；`selectProxy` 通过 `_quarantinedAddresses()` 把熔断代理加入 exclude，全部被熔断时忽略健康过滤半开探测。可重放的 HTTP 请求遇到上游 `UPSTREAM_BAD_STATUSES=(407,502,503,504)` 自动换线重试并跳过 WAF 检测；`handleHttp` / `handleConnect` 中多级链连接失败或上游异常状态后 `fallback_single` 置真，下一次尝试用 `_fallbackSingleChain` 单跳（`chain_prefer_airport` 优先机场来源）。`retries` 指标统计 WAF + 自动纠错重试次数；日志前缀 `Auto-correct:`。边界：响应已开始 / CONNECT 已建立后无法换线，客户端断开不计失败。
- **本机地址上游保护** (`helper/address.py` + `gateway/proxyGateway.py`)：`isLocalProxyAddress()` 识别 `127.0.0.0/8`、`::1`、IPv4-mapped 回环、`0.0.0.0`/`::`、`localhost`/`*.localhost`（支持 `auth@host:port`、`[::1]:port`，不做 DNS）。`GATEWAY_ALLOW_LOCAL_UPSTREAM` 默认 `False`；`ProxyHandler.get(..., exclude_local=True)` 跳过本机地址并绕过随机快捷路径，网关 `_selectProxyRaw` 传 `exclude_local=not allow_local_upstream` 并在返回后再校验（丢弃本机重选，最多 5 次，不命中则 None，宁可 502 也不回退本机）；单跳、多级链每级、熔断降级均生效。机场节点 `127.0.0.1:210xx` 因此默认被 gateway 忽略；`GET /gateway` 返回 `allow_local_upstream`。
- **监控工作台** (`monitor/`)：`monitorStore.py` 使用 SQLite 存储代理池快照、网关指标（含按上游/链路聚合的 `gateway_upstreams`）、WAF 事件、运行时策略、运行时配置覆盖（`runtime_config_override`）与 WAF 指纹覆盖（`waf_rules_override`）；`monitorApi.py` 提供 `/dashboard/` 页面和 `/dashboard/api/*` 登录保护接口（含 `/api/chains` 代理链统计、`POST /api/config` 与 `/api/config/reset` 在线配置、`/api/waf/rules` 及其 `<name>`/`reset` 的 WAF 指纹增改删接口）。`dashboard/` 是 React + Vite 前端（`ConfigPanel` 可编辑机场订阅与多级代理链配置；`WafRulesPanel` 可新增/修改/停用/恢复 WAF 指纹），构建到 `monitor/static/`。支持概览/趋势、代理列表筛选分页删除、网关/WAF 与代理链统计、在线配置、WAF 指纹管理与策略切换、SSE 实时推送。调度器每分钟记录代理池快照。`ConfigHandler` 的 `airportEnabled/airportSubscriptionUrl/airportMaxNodes/gatewayChain*` 属性动态读取运行时覆盖，优先级高于 setting/环境变量。网关在请求入口调用 `_applyRuntimeWafConfig`，在规则覆盖变化时约 2 秒内热加载 WAF 指纹，无需重启。
- **MCP 服务** (`mcpServer/`)：零新增依赖的 MCP 服务端。`core.py` 实现 JSON-RPC 2.0 分发（`initialize`、`ping`、`tools/list`、`tools/call`、`resources/list/read`、`prompts/list/get` 等）与 15 个工具：`pool_status`/`pool_count`/`pool_list`/`proxy_get`/`proxy_delete`/`strategy_get`/`strategy_set`/`config_get`/`config_update`/`config_reset`/`chain_stats`/`fetch_url`/`waf_rules_list`/`waf_rule_save`/`waf_rule_delete`；支持协议版本 `2025-06-18`/`2025-03-26`/`2024-11-05`。`stdioTransport.py` 提供 stdio（stdout 只输出 JSON-RPC，日志走 stderr/LogHandler）；`httpTransport.py` 提供 Streamable HTTP `POST/GET/DELETE /mcp`（`Mcp-Session-Id` 会话、可选 `MCP_AUTH_TOKEN` Bearer 鉴权、Origin 仅允许 localhost、2MB 请求体上限），由 `api.proxyApi` 通过 `initMcpApp` 挂载，也可 `python proxyPool.py mcp --transport http` 独立启动（`/health`）。工具直接复用 `ProxyHandler`、`MonitorStore` 与 `monitorApi` 的 `_buildConfigOverrides/_configSummary/_wafRulesPayload/_saveWafRule/_deleteWafRule`，与工作台/API/网关共享运行时配置、WAF 指纹和策略；配置输出中订阅地址 query 脱敏。`fetch_url` 优先走网关（自动重试/WAF/多级链），网关不可用时回退直接代理，响应体受 `MCP_FETCH_MAX_BYTES` 限制；`timeout` 为整次调用总时限，经网关时自动附带 `X-ProxyPool-Timeout`（`timeout-0.5s`），`strategy` 经网关通过 `Proxy-Authorization` 用户名临时切换；`ToolError` 支持 `code/retryable`，工具错误结构含 `error_type`（`timeout`/`no_proxy`/`upstream_error`/`invalid_argument`/`internal_error`）与 `retryable`。文档见 `docs/mcp.md`。
- **命令行入口** (`proxyPool.py`)：基于 click 的命令行工具，包含 `schedule`、`server`、`gateway`、`all`、`fetcher`、`airport` 子命令。`fetcher` 列出启用的代理源及协议；`airport` 子命令用于安装 sing-box（`--install`）、校验机场节点（`--check`）和刷新订阅（`--sync`）。

### 扩展代理源
1. 在 `fetcher/sources/` 目录下新建 `.py` 文件，继承 `BaseFetcher`，声明 `name`/`url`/`enabled`/`protocol` 属性（`protocol` 取 `http`/`https`/`socks4`/`socks5`），实现 `fetch()` 方法 yield 出 `host:port` 字符串，或 `(host:port, protocol)` 二元组（同一源混合协议时）。
2. 调度器下一轮采集自动发现并启用，无需修改配置。可用 `python proxyPool.py fetcher` 查看启用列表。纯 HTTP 源已移除，新增建议为 HTTPS/SOCKS5 源。

## 关键配置
所有运行时配置均在 `setting.py` 中：
- `HOST`/`PORT`：API 绑定的地址和端口
- `DB_CONN`：数据库连接字符串
- `PROXY_FETCHER_EXCLUDE`：代理源黑名单（按类名禁用 HTTPS/SOCKS5 免费源）
- `HTTP_URL`/`HTTPS_URL`：验证目标 URL
- `VERIFY_TIMEOUT`：验证超时时间（默认 10 秒）
- `MAX_FAIL_COUNT`：代理被移除前允许的最大失败次数
- `POOL_SIZE_MIN`：触发重新爬取的最小代理池数量阈值
- `PROXY_REGION`：是否启用代理地区属性（默认 `True`）
- `REGION_API_URL`/`REGION_LOOKUP_TIMEOUT`/`REGION_LOOKUP_COOLDOWN`：地区解析 API 模板（默认 `https://ipwho.is/{ip}`）、单次超时（3 秒）、连续失败 3 次后的熔断冷却（300 秒）
- `PROXY_STRATEGY`：默认代理更换方式（`random`/`round_robin`/`weighted`）
- `GATEWAY_ENABLED`：`all` 命令是否同时启动网关（默认 `True`）
- `GATEWAY_HOST`/`GATEWAY_PORT`：网关监听地址和端口（默认 `0.0.0.0:5011`）
- `GATEWAY_STRATEGY`：网关默认代理更换方式
- `GATEWAY_AUTH`：网关 Basic 认证（`username:password`，留空不认证）
- `GATEWAY_RETRY`：网关连接上游失败或命中 WAF 时的最大尝试次数
- `GATEWAY_CONNECT_TIMEOUT`/`GATEWAY_HEADER_TIMEOUT`：网关连接/读取头部超时
- `GATEWAY_AUTO_CORRECT`/`GATEWAY_HEALTH_FAILURE_THRESHOLD`/`GATEWAY_HEALTH_COOLDOWN`/`GATEWAY_HEALTH_MAX_COOLDOWN`：自动纠错开关、连续失败阈值、初始冷却与指数退避上限（默认 `True`/2/60/600）
- `GATEWAY_ALLOW_LOCAL_UPSTREAM`：是否允许网关把本机/回环地址（含机场 sing-box 本地入口 `127.0.0.1:210xx`）当作上游代理；默认 `False`（禁止，宁可无代理可用也不回退本机）
- `GATEWAY_CHAIN_ENABLED`/`GATEWAY_CHAIN_MAX`/`GATEWAY_CHAIN_RANDOM`/`GATEWAY_CHAIN_PREFER_AIRPORT`：网关多级代理链配置
- `GATEWAY_CHAIN_HOP_STRATEGIES`/`GATEWAY_CHAIN_HOP_SOURCES`：逐级切换，按级序号为每级单独指定策略/来源过滤（空位表示默认）
- `GATEWAY_STRIP_HEADERS`：转发时剥离的匿名化相关请求头
- `AIRPORT_ENABLED`：是否启用机场节点接入
- `AIRPORT_SUBSCRIPTION_URL`/`AIRPORT_SUBSCRIPTION_FILE`：机场订阅地址/本地订阅文件
- `AIRPORT_SINGBOX_PATH`/`AIRPORT_SINGBOX_VERSION`：sing-box 路径/安装版本
- `AIRPORT_CONFIG_PATH`/`AIRPORT_BASE_PORT`/`AIRPORT_MAX_NODES`：sing-box 配置路径、本地端口起始值、最大节点数
- `AIRPORT_REFRESH_HOURS`/`AIRPORT_START_TIMEOUT`/`AIRPORT_LOG_PATH`：订阅刷新周期、启动超时、日志路径
- `WAF_DETECT_ENABLED`：网关是否检测 WAF（默认 `True`）
- `WAF_SCORE_THRESHOLD`：WAF 指纹命中分数阈值（默认 `2`）
- `WAF_BODY_PREFIX_SIZE`/`WAF_BODY_READ_TIMEOUT`：响应体前缀读取大小/超时
- `WAF_MAX_REPLAY_BODY`：WAF 重试时允许缓存并重放的请求体上限
- `WAF_CUSTOM_HEADERS`/`WAF_CUSTOM_KEYWORDS`/`WAF_CUSTOM_STATUS`：自定义 WAF 规则
- `MONITOR_ENABLED`：是否启用监控工作台
- `MONITOR_DB_PATH`：监控指标 SQLite 路径（默认 `data/monitor.db`）
- `MONITOR_AUTH_USER`/`MONITOR_AUTH_PASSWORD`：工作台强制登录账号密码
- `MONITOR_SESSION_TTL`/`MONITOR_COOKIE_SECURE`：会话有效期和 HTTPS Cookie 策略
- `MONITOR_RETENTION_DAYS`/`MONITOR_REFRESH_SECONDS`：指标保留天数和前端刷新间隔
- `MCP_ENABLED`：是否在 API 服务挂载 `/mcp`（默认 `True`）
- `MCP_AUTH_TOKEN`：MCP HTTP 端点 Bearer 令牌（为空不校验，公网暴露时必须设置）
- `MCP_FETCH_TIMEOUT`/`MCP_FETCH_MAX_BYTES`：MCP `fetch_url` 默认超时/最大读取字节数
- `TIMEZONE`：调度器时区（默认 `Asia/Shanghai`）

## 代码风格与命名规范
- **文件头**：每个 `.py` 文件必须包含以下标准头部：
  ```python
  # -*- coding: utf-8 -*-
  """
  -------------------------------------------------
     File Name：     fileName.py
     Description :   文件功能描述
     Author :        JHao
     date：          yyyy/mm/dd
  -------------------------------------------------
     Change Activity:
                     yyyy/mm/dd: 修改内容简述 (修改时添加此行)
  -------------------------------------------------
  """
  __author__ = 'JHao'
  ```
- **缩进**：4 个空格（Python 标准）
- **文件命名**：驼峰命名，如 `proxyFetcher.py`、`dbClient.py`、`redisClient.py`、`webRequest.py`
- **类命名**：帕斯卡命名，如 `ProxyFetcher`、`RedisClient`、`SsdbClient`、`ProxyValidator`
- **方法命名**：混合风格——数据库/业务方法使用驼峰命名（`getAll`、`getCount`、`changeTable`、`getLocalProxies`），属性和辅助方法使用下划线命名（`user_agent`、`fail_count`、`check_count`）
- **常量**（在 `setting.py` 中）：大写下划线命名（`DB_CONN`、`AIRPORT_ENABLED`、`HTTP_URL`、`MAX_FAIL_COUNT`）
- **变量**：下划线命名（`proxy_obj`、`proxy_str`、`https`）
- **注释/文档字符串**：源文件头部和行内注释通常使用中文（普通话）
- **单例模式**：使用自定义 `Singleton` 元类（`util/singleton.py`）结合 `six.withMetaclass` 实现

## 注意事项
- 运行测试前需先安装测试依赖：`pip install pytest pytest-cov fakeredis`
- 单元测试和 API 测试不依赖外部服务，可直接运行；集成测试需启动 Redis
- 机场节点需要 sing-box：首次使用先执行 `python proxyPool.py airport --install` 下载到 `tools/sing-box/`（该目录不入库）；未启用 `AIRPORT_ENABLED` 时仍可使用 HTTPS/SOCKS5 免费代理源
