<div align="center">
  <img src="docs/assets/logo.svg" width="120" alt="ProxyPool Logo" />
  <h1>ProxyPool</h1>
  <p>机场节点代理池：sing-box 机场节点 + 多级代理链 + HTTPS/SOCKS5 代理采集</p>
  <p>
    <img src="https://img.shields.io/badge/python-3.8%20%7C%203.9%20%7C%203.10%20%7C%203.11-blue.svg" alt="Python" />
    <img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License" />
    <img src="https://img.shields.io/badge/tests-807%20passed-brightgreen.svg" alt="Tests" />
  </p>
</div>

---

## 简介

**ProxyPool** 是一个以**机场订阅节点**为主要出口的代理池：

- 通过 [sing-box](https://sing-box.sagernet.org/) 把机场订阅节点转换成本地 socks5 出口，自动纳入代理池；
- 同时采集公开的 **HTTPS / SOCKS5** 代理源作为补充，自动校验、去重、淘汰失效代理；
- 对外提供**策略化 API**、**稳定代理网关**（WAF 自动换代理、多级代理链、逐级切换）、**监控工作台**、**MCP 服务**（AI Agent 接入）和 **CLI**；
- 网关支持把机场节点与免费代理组合成多级链路（客户端 -> 代理1 -> 代理2 -> 目标），并剥离匿名化请求头，提高访问隐匿性。

> 纯 HTTP 免费代理源已移除，仅保留 HTTPS / SOCKS5 相关源。

## 核心特性

| 特性 | 说明 |
|---|---|
| 机场节点接入 | 支持 sing-box JSON、Clash YAML、base64 节点列表、ss/vmess/trojan/vless/hysteria2 等分享链接，自动生成配置并守护 sing-box 进程 |
| 自动采集 | 每 5 分钟同步机场节点并采集 HTTPS/SOCKS5 免费源，插件式扩展 |
| 自动校验 | 每 2 分钟校验代理可用性，支持 HTTP/HTTPS/SOCKS4/SOCKS5；失效自动剔除，低于阈值自动补采 |
| WAF 指纹管理 | 15 条内置 WAF 指纹；工作台/MCP 可在线新增、修改、停用指纹或覆盖内置规则并恢复默认，网关约 2 秒内热生效 |
| 策略化 API | `random` 随机、`round_robin` 轮询、`weighted` 按成功率加权；支持协议/来源/HTTPS 过滤 |
| 稳定代理网关 | 客户端固定配置一次 `host:port` 即可；WAF 拦截自动换代理重试；支持 SOCKS/TLS 加密代理上游 |
| 网关自动纠错 | 失败出口代理连续 2 次失败即熔断冷却（指数退避、到期探测、成功恢复）；上游代理返回 407/502/503/504 时自动换线路重试；多级链失败后自动降级为单跳（优先机场节点） |
| 不使用本机地址代理 | 默认 `GATEWAY_ALLOW_LOCAL_UPSTREAM=False`：网关与多级链拒绝 `127.0.0.0/8`、`::1`、`localhost`、`0.0.0.0` 等本机入口（包括机场 sing-box 的 `127.0.0.1:210xx`）；宁可返回无可用代理也不回退到本机地址 |
| 多级代理链 | 客户端 -> 代理1 -> 代理2 -> ... -> 目标，级数可固定或随机；**逐级切换**：每级可独立配置策略与来源 |
| 匿名化 | 机场节点优先作为第一级出口；转发时剥离 `X-Forwarded-For`、`Via` 等请求头 |
| 监控工作台 | 代理池/网关/WAF 实时指标、趋势图、在线切换策略、代理列表管理 |
| MCP 服务 | 内置 MCP 服务端（stdio + Streamable HTTP），供 Claude/Cursor/DSH 等 AI 客户端查询代理、切换策略、在线配置 WAF 指纹与经代理发起请求 |
| 多存储后端 | Redis / SSDB 可选；监控指标使用 SQLite |

## 架构

```text
                ┌──────────────────────────┐
 机场订阅 ──────▶│ sing-box（本地 socks5 出口）│──┐
                └──────────────────────────┘  │
                                              ▼
 HTTPS/SOCKS5 免费源 ──▶ 采集 ──▶ 校验 ──▶ Redis/SSDB 代理池
                                              │
                    ┌─────────────────────────┴──────────────────────┐
                    ▼                                                ▼
           策略化 API（5010）                              稳定代理网关（5011）
           /get /all /count ...                          HTTP/HTTPS 客户端
                    │                                                │
                    ▼                                                ▼
             监控工作台 /dashboard/                    代理链：机场节点 -> 代理N -> 目标
```

## 快速开始

### 环境要求

- Python **3.8 ~ 3.11**（Docker 镜像使用 3.10）
- Redis 或 SSDB（用于存储代理池）
- 可选：sing-box（机场节点功能需要，可一键安装）

### 1. 安装依赖

```bash
git clone https://github.com/xiaqijun/proxy_pool.git
cd proxy_pool
pip install -r requirements.txt
```

### 2. 配置数据库

编辑 `setting.py`：

```python
# Redis
DB_CONN = 'redis://:password@127.0.0.1:6379/0'
# 或 SSDB
# DB_CONN = 'ssdb://:password@127.0.0.1:8888'
```

### 3. 安装并配置机场节点（可选但推荐）

```bash
# 下载 sing-box 到 tools/sing-box/（支持 GitHub 及镜像回退）
python proxyPool.py airport --install
```

在 `setting.py` 中填写机场订阅：

```python
AIRPORT_ENABLED = True
AIRPORT_SUBSCRIPTION_URL = "https://your-airport.example/api/v1/client/subscribe?token=xxx"
# 也可以直接使用本地订阅文件：
# AIRPORT_SUBSCRIPTION_URL = ""
# AIRPORT_SUBSCRIPTION_FILE = "data/airport/subscription.txt"

AIRPORT_BASE_PORT = 21001   # 节点本地 socks5 端口起始值
AIRPORT_MAX_NODES = 20      # 单次最多启用节点数
```

校验订阅与节点（启动 sing-box 探测端口后退出）：

```bash
python proxyPool.py airport --check
```

### 4. 启动服务

```bash
python proxyPool.py schedule   # 采集 + 校验调度器（需常驻）
python proxyPool.py server     # API 服务（含监控工作台）
python proxyPool.py gateway    # 稳定代理网关
# 或者在一个进程内同时启动 API 和网关
python proxyPool.py all
```

启动后：

- API：`http://127.0.0.1:5010/get`
- 网关：`http://127.0.0.1:5011`（当作 HTTP 代理使用）
- 工作台：`http://127.0.0.1:5010/dashboard/`（默认账号 `admin` / `change-me`，请务必修改）
- MCP：stdio 用 `python proxyPool.py mcp`；Streamable HTTP 端点为 `http://127.0.0.1:5010/mcp`（详见 [MCP 服务](docs/mcp.md)）

### 5. 验证

```bash
# 从 API 取一个代理
curl "http://127.0.0.1:5010/get/?format=text"
curl "http://127.0.0.1:5010/get/?source=airport&protocol=socks5&strategy=round_robin"

# 通过网关访问（自动选择上游代理）
curl -x http://127.0.0.1:5011 https://httpbin.org/ip
```

## 使用方式

### API

| 端点 | 说明 | 主要参数 |
|---|---|---|
| `/get/` | 按策略获取一个代理 | `type=https`、`strategy=`、`protocol=`、`source=`、`format=text` |
| `/pop/` | 获取并删除一个代理 | `type=https` |
| `/all/` | 列出所有代理 | `type=https`、`protocol=`、`source=` |
| `/count/` | 代理数量统计 | 返回 `http_type` / `protocol` / `source` 分布与 `count` |
| `/delete/` | 删除指定代理 | `?proxy=host:port` |
| `/strategies/` | 列出支持的更换策略 | - |
| `/gateway/` | 查看网关与多级代理配置 | - |
| `/mcp` | MCP Streamable HTTP 端点（JSON-RPC 2.0，POST/GET/DELETE） | 见 [MCP 服务](docs/mcp.md) |

```bash
# 按协议 / 来源 / 策略组合过滤
curl "http://127.0.0.1:5010/get/?protocol=socks5&source=airport&strategy=round_robin"

# 只列出机场节点
curl "http://127.0.0.1:5010/all/?source=airport"
```

```python
import requests

proxy = requests.get("http://127.0.0.1:5010/get/?strategy=weighted").json()
html = requests.get(
    "http://www.example.com",
    proxies={"http": "http://{}".format(proxy["proxy"])},
    timeout=10,
)
```

### 稳定代理网关

客户端只需把 `GATEWAY_HOST:GATEWAY_PORT`（默认 `127.0.0.1:5011`）配置为 HTTP 代理，网关会自动选择并更换上游代理；连接失败或命中 WAF 时自动换代理重试。

```bash
# 普通使用
curl -x http://127.0.0.1:5011 https://httpbin.org/ip

# 同一地址临时切换策略：<策略名>:<密码>@host:port（需配置 GATEWAY_AUTH）
curl -x "http://round_robin:your-password@127.0.0.1:5011" https://httpbin.org/ip
```

常用配置：

```python
GATEWAY_AUTH = "username:password"   # 公网暴露时务必设置
GATEWAY_STRATEGY = "random"          # random / round_robin / weighted
GATEWAY_RETRY = 3                    # 单个请求最多尝试次数
WAF_DETECT_ENABLED = True            # 命中 WAF 自动换代理重试
```

### 多级代理链与逐级切换

```python
GATEWAY_CHAIN_ENABLED = True
GATEWAY_CHAIN_MAX = 2                # 最多经过几级代理
GATEWAY_CHAIN_RANDOM = True          # 在 2~MAX 之间随机级数
GATEWAY_CHAIN_PREFER_AIRPORT = True  # 第一级优先机场节点

# 逐级切换：第1级机场节点中轮询，第2级随机
GATEWAY_CHAIN_HOP_STRATEGIES = ["round_robin", "random"]
# 逐级来源：第1级只用机场节点，第2级不限来源（含免费 HTTPS/SOCKS5 代理）
GATEWAY_CHAIN_HOP_SOURCES = ["airport", ""]

# 转发时剥离的匿名化请求头
GATEWAY_STRIP_HEADERS = ["X-Forwarded-For", "X-Real-IP", "Via", "Forwarded", "..."]
```

- 每一级独立选代理、独立切换；空位（`None`/`-`）或超出列表长度的级数使用默认行为；
- 每次请求重新为每一级选代理，链路中不会重复使用同一个代理；
- 配置了来源的级优先取该来源，取不到自动回退池中任意代理；
- 修改链式配置后需重启网关进程生效。

更多说明见 [多级代理配置](docs/gateway.md) 与 [机场节点与多级代理](docs/airport.md)。

### CLI

```bash
python proxyPool.py --help

python proxyPool.py schedule                    # 启动采集+校验调度器
python proxyPool.py server                      # 启动 API 服务
python proxyPool.py gateway                     # 启动稳定代理网关
python proxyPool.py all                         # 同进程启动 API + 网关
python proxyPool.py fetcher                     # 查看已启用的代理源及协议
python proxyPool.py airport                     # 查看机场节点/订阅/sing-box 状态
python proxyPool.py airport --install           # 安装 sing-box
python proxyPool.py airport --sync              # 刷新订阅并输出节点列表
python proxyPool.py airport --check             # 启动 sing-box 校验节点端口后退出
```

## 代理采集

### 机场节点（sing-box）

调度器每轮会检查订阅缓存与 sing-box 状态，自动为每个节点分配本地 socks5 端口（`127.0.0.1:21001+`），以 `source=airport/<节点名>`、`protocol=socks5` 入池。

- 订阅格式：sing-box JSON、Clash YAML、base64 编码节点列表、换行分隔分享链接；
- 节点协议：Shadowsocks、VMess、VLESS、Trojan、Hysteria2 等（由 sing-box 支持）；
- 订阅默认缓存 12 小时（`AIRPORT_REFRESH_HOURS`），过期自动刷新；
- 日志：`data/airport/sing-box.log`。

### 免费代理源（HTTPS / SOCKS5）

| 源 | 协议 | 说明 |
|---|---|---|
| [Proxifly](fetcher/sources/proxifly.py) | SOCKS5 | GitHub 原始列表，每轮上限 300 |
| [ProxiflyHTTPS](fetcher/sources/proxiflyhttps.py) | HTTPS(TLS) | TLS 加密代理，每轮上限 300 |
| [Proxyspace](fetcher/sources/proxyspace.py) | HTTPS / SOCKS5 | 国家 CN 的 HTTPS/SOCKS5 列表 |
| [Geonode](fetcher/sources/geonode.py) | SOCKS5 | 官方 API SOCKS5 列表 |
| [FreeProxyWorld](fetcher/sources/freeproxyworld.py) | HTTPS | `type=https` 页面，上限 200 |
| [ProxyDB](fetcher/sources/proxydb.py) | HTTPS | HTTPS 代理列表解析 |
| [Spys.me](fetcher/sources/spys.py) | HTTPS | 仅保留带 SSL 标记的条目 |
| [hideip.me](fetcher/sources/zloi.py) | SOCKS5 | GitHub 原始 SOCKS5 列表 |

> 说明：Proxyspace / FreeProxyWorld / ProxyDB / Spys 采集的是“支持 HTTPS 的 HTTP 代理”，按 `http` 协议入库，由校验器标记 HTTPS 可用性；`/get?type=https` 取这些代理。ProxiflyHTTPS 采集的是 TLS 加密代理（`protocol=https`）。

禁用某个源：在 `setting.py` 的 `PROXY_FETCHER_EXCLUDE` 中加入类名，例如 `["ProxiFlyHttpsFetcher"]`。

扩展新源：在 `fetcher/sources/` 新建文件，继承 `BaseFetcher`，声明 `name`/`url`/`enabled`/`protocol` 并实现 `fetch()`，调度器会自动发现。详见 [扩展代理源](docs/extending/fetcher.md)。

## 策略系统

| 策略 | 行为 |
|---|---|
| `random` | 随机选择（默认），未指定策略时走数据库随机快速路径 |
| `round_robin` | 按代理地址稳定排序后轮询，游标按用途隔离 |
| `weighted` | 加权随机：成功率越高、失败次数越少的代理权重越大 |

- API：`setting.py` 的 `PROXY_STRATEGY` 为默认，可用 `?strategy=` 覆盖；
- 网关：`GATEWAY_STRATEGY` 为默认，也可用认证信息 `策略名:password` 临时切换；
- 多级链路：每级还可通过 `GATEWAY_CHAIN_HOP_STRATEGIES` 单独配置；
- 监控工作台支持在线切换，立即对 API 与网关生效。

## MCP 服务

代理池内置 MCP（Model Context Protocol）服务端，AI 客户端可直接使用 15 个工具、2 个资源和 1 个提示模板：

- **传输**：`stdio`（`python proxyPool.py mcp`）或 `Streamable HTTP`（API 服务上的 `http://127.0.0.1:5010/mcp`，也可 `python proxyPool.py mcp --transport http --port 5012` 独立启动）；
- **工具**：`pool_status`、`pool_count`、`pool_list`、`proxy_get`、`proxy_delete`、`strategy_get`、`strategy_set`、`config_get`、`config_update`、`config_reset`、`chain_stats`、`fetch_url`、`waf_rules_list`、`waf_rule_save`、`waf_rule_delete`；
- **配置**：`MCP_ENABLED`、`MCP_AUTH_TOKEN`（HTTP Bearer 鉴权）、`MCP_FETCH_TIMEOUT`、`MCP_FETCH_MAX_BYTES`；
- **安全**：订阅地址在 MCP 输出中脱敏；HTTP 端点默认仅本机访问，对外暴露请设置 `MCP_AUTH_TOKEN`。

客户端配置示例（以 Claude Desktop / Cursor 的 stdio 配置为例）：

```json
{
  "mcpServers": {
    "proxy-pool": {
      "command": "python",
      "args": ["E:\\github\\proxy_pool\\proxyPool.py", "mcp"]
    }
  }
}
```

完整的传输说明、HTTP 会话/鉴权、工具参数与 curl 示例见 [MCP 服务文档](docs/mcp.md)。

## 监控工作台

启动 `server` 后访问 `http://HOST:PORT/dashboard/`：

- 代理池概览与趋势：总数、协议/来源/地区分布、健康度；
- 代理列表：搜索、协议/来源/状态筛选、分页、删除；
- 网关与 WAF 指标：请求量、成功率、延迟、WAF 事件；
- **WAF 指纹管理**：内置 15 条 WAF 指纹，可在线新增/修改自定义指纹、启用/停用、覆盖内置指纹或恢复默认；支持响应头/关键词分值、状态码、规则阈值，保存后网关约 2 秒内热生效；
- **代理链统计**：链路请求、多级占比、平均级数、级数分布、Top 链路、第一级使用情况；
- **在线配置**：机场节点（启用、订阅地址、最大节点数）与多级代理链（启用、级数、逐级策略/来源）可直接在工作台表单中保存生效，无需改 `setting.py`；
- 在线切换策略；SSE 实时推送；
- 指标存储在 `data/monitor.db`（SQLite），默认保留 7 天。

生产环境请修改 `MONITOR_AUTH_PASSWORD`；HTTPS 访问时设置 `MONITOR_COOKIE_SECURE=True`。

## 配置参考

核心配置全部位于 [setting.py](setting.py)，也可通过环境变量覆盖（见 [.env.example](.env.example)）。

| 分类 | 主要配置 |
|---|---|
| 服务 | `HOST`、`PORT` |
| 数据库 | `DB_CONN`、`TABLE_NAME` |
| 采集 | `PROXY_FETCHER_EXCLUDE` |
| 校验 | `HTTP_URL`、`HTTPS_URL`、`VERIFY_TIMEOUT`、`MAX_FAIL_COUNT`、`POOL_SIZE_MIN`、`PROXY_REGION` |
| 策略 | `PROXY_STRATEGY`、`GATEWAY_STRATEGY` |
| 网关 | `GATEWAY_ENABLED`、`GATEWAY_HOST`、`GATEWAY_PORT`、`GATEWAY_AUTH`、`GATEWAY_RETRY`、`GATEWAY_CONNECT_TIMEOUT`、`GATEWAY_HEADER_TIMEOUT` |
| 网关自动纠错 | `GATEWAY_AUTO_CORRECT`、`GATEWAY_HEALTH_FAILURE_THRESHOLD`、`GATEWAY_HEALTH_COOLDOWN`、`GATEWAY_HEALTH_MAX_COOLDOWN` |
| 本机上游策略 | `GATEWAY_ALLOW_LOCAL_UPSTREAM`（默认 `False`，禁止把本机/回环地址当作网关上游） |
| 多级代理 | `GATEWAY_CHAIN_ENABLED`、`GATEWAY_CHAIN_MAX`、`GATEWAY_CHAIN_RANDOM`、`GATEWAY_CHAIN_PREFER_AIRPORT`、`GATEWAY_CHAIN_HOP_STRATEGIES`、`GATEWAY_CHAIN_HOP_SOURCES`、`GATEWAY_STRIP_HEADERS` |
| 机场节点 | `AIRPORT_ENABLED`、`AIRPORT_SUBSCRIPTION_URL`、`AIRPORT_SUBSCRIPTION_FILE`、`AIRPORT_SINGBOX_PATH`、`AIRPORT_BASE_PORT`、`AIRPORT_MAX_NODES`、`AIRPORT_REFRESH_HOURS` 等 |
| WAF | `WAF_DETECT_ENABLED`、`WAF_SCORE_THRESHOLD`、`WAF_CUSTOM_HEADERS`、`WAF_CUSTOM_KEYWORDS`、`WAF_CUSTOM_STATUS` |
| 监控 | `MONITOR_ENABLED`、`MONITOR_DB_PATH`、`MONITOR_AUTH_USER`、`MONITOR_AUTH_PASSWORD`、`MONITOR_RETENTION_DAYS` |
| MCP | `MCP_ENABLED`、`MCP_AUTH_TOKEN`、`MCP_FETCH_TIMEOUT`、`MCP_FETCH_MAX_BYTES` |
| 调度 | `TIMEZONE` |

完整说明见 [配置参考](docs/configuration.md)。

## 部署

### Docker Compose（推荐生产使用）

```bash
cp .env.example .env        # 修改 REDIS_PASSWORD / MONITOR_AUTH_PASSWORD / GATEWAY_AUTH 等
docker compose -f docker-compose.prod.yml up -d --build
```

`docker-compose.prod.yml` 启动 4 个容器：`redis`、`api`（API + 工作台）、`scheduler`（采集+校验）、`gateway`（代理网关）。

- 机场节点容器化：先在项目目录执行 `python proxyPool.py airport --install`，`tools/` 会随构建上下文打入镜像；或挂载自行准备的 sing-box 并设置 `AIRPORT_SINGBOX_PATH`；
- 数据目录 `data/` 为共享卷，订阅缓存、sing-box 配置、监控 SQLite 均在其中。

### 直接运行

```bash
# 使用 supervisor/systemd 等托管以下进程
python proxyPool.py schedule
python proxyPool.py server
python proxyPool.py gateway
```

> 公网部署时务必设置 `GATEWAY_AUTH` 与 `MONITOR_AUTH_PASSWORD`，并按需限制端口访问；详见 [托管部署](docs/deployment.md)。

## 项目结构

```text
├── airport/          # 机场订阅解析、sing-box 配置/进程管理、安装器
├── api/              # Flask API 与监控接口
├── dashboard/        # React + Vite 监控前端
├── db/               # Redis / SSDB 存储
├── fetcher/          # 插件式代理源（HTTPS/SOCKS5）
├── gateway/          # asyncio 代理网关（WAF、多级代理链）
├── handler/          # 配置、日志、代理 CRUD
├── helper/           # 调度、校验、策略、采集入口、WAF 检测
├── monitor/          # 监控 SQLite 与接口
├── mcpServer/        # MCP 服务端（JSON-RPC 分发、工具/资源/提示、stdio/HTTP 传输）
├── tests/            # 单元/API/集成测试
├── docs/             # MkDocs 文档
├── tools/            # 可选工具目录（sing-box，已 gitignore）
├── setting.py        # 全局配置
└── proxyPool.py      # CLI 入口
```

## 开发与测试

```bash
pip install -r requirements-test.txt

pytest tests/unit/ tests/api/     # 单元 + API 测试（无需外部服务）
pytest tests/integration/ -m integration   # 集成测试（需真实 Redis）
pytest                             # 全部测试
```

当前测试规模：**807 个用例通过**（单元 + API）。

## 常见问题

**代理池一直是空的？** 检查 `AIRPORT_ENABLED`、订阅配置与 `python proxyPool.py airport --check` 结果；或确认免费源未被 `PROXY_FETCHER_EXCLUDE` 全部禁用。

**sing-box 启动失败？** 查看 `data/airport/sing-box.log`；确认 `AIRPORT_SINGBOX_PATH` 正确，或重新执行 `python proxyPool.py airport --install`。

**订阅解析出 0 个节点？** 确认订阅格式（sing-box JSON / Clash YAML / base64 / 分享链接），可用 `python proxyPool.py airport --sync` 查看解析结果。

**网关多级代理变慢/失败？** 降低 `GATEWAY_CHAIN_MAX`、关闭 `GATEWAY_CHAIN_RANDOM`，或调大 `GATEWAY_RETRY` / `GATEWAY_CONNECT_TIMEOUT`；也可通过 `GATEWAY_CHAIN_HOP_SOURCES` 让某几级固定使用更稳定的机场节点。

**网关会自己修复失败线路吗？** 会。`GATEWAY_AUTO_CORRECT` 默认开启：同一出口代理连续失败 `GATEWAY_HEALTH_FAILURE_THRESHOLD`（默认 2）次后熔断 `GATEWAY_HEALTH_COOLDOWN`（默认 60 秒），之后每失败一次冷却翻倍，最长 `GATEWAY_HEALTH_MAX_COOLDOWN`（默认 600 秒）；冷却到期自动放行探测，成功后失败计数清零并恢复。HTTP 上游代理返回 `407/502/503/504` 时，若请求可重放则自动换代理重试（不算 WAF 拦截）；多级链建链失败后的下一次尝试自动降级为单跳，配置了 `GATEWAY_CHAIN_PREFER_AIRPORT` 时优先机场节点。运行日志会输出 `Auto-correct: ...`；可用 `/gateway` 返回的 `auto_correct` 查看当前配置。

**为什么开启机场节点后网关仍不使用 `127.0.0.1:210xx`？** 机场节点是 sing-box 的本机入口，而 `GATEWAY_ALLOW_LOCAL_UPSTREAM` 默认 `False`，网关选路（含单跳、多级链、熔断降级）会过滤所有本机/回环地址；即使机场节点在池中也不会被网关使用，没有远端代理时直接返回 502/无可用代理。若确认要使用机场节点作为网关上游，需显式设置 `GATEWAY_ALLOW_LOCAL_UPSTREAM=True` 并重启。

**为什么没有纯 HTTP 代理源？** 纯 HTTP 免费代理质量与匿名性较差，已移除；当前保留 HTTPS / SOCKS5 源。

**请求经常超时怎么办？** 先检查是否只用了免费代理（默认运行时配置中机场节点是关闭的：在工作台「策略与配置」勾选启用并保存订阅；免费代理可用率低且延迟高）。软件侧已做两项治理：

- **地区解析超时刷屏**：默认地区 API 从 `https://api.ip.sb/geoip/{ip}` 换成可达更快的 `https://ipwho.is/{ip}`；仅查公网 IP，成功结果缓存 6 小时，连续失败 3 次自动熔断 `REGION_LOOKUP_COOLDOWN` 秒（默认 300），失败返回空字符串而非 `"error"`；需要其它服务可设置 `REGION_API_URL`。
- **AI/网关请求超时**：MCP `fetch_url` 的 `timeout` 是整次调用的总时限；网关会把时限按重试次数分摊（避免一个死代理耗尽 30s×3），并在客户端超时前返回 `504 Gateway Timeout`（`X-ProxyPool-Error: gateway-timeout`）。MCP 会把超时映射为 `isError=true`、`error_type="timeout"`、`retryable=true` 的结构化错误；可增大 `timeout`、指定 `strategy="weighted"` 优先成功率高的代理，或降低/关闭 `GATEWAY_CHAIN_MAX` 多级链。普通网关客户端也可手动发送请求头 `X-ProxyPool-Timeout: <秒>` 启用同样保护。

## 文档

| 文档 | 说明 |
|---|---|
| [快速开始](docs/getting-started.md) | 安装、配置、启动 |
| [项目结构](docs/project-structure.md) | 目录结构与核心模块 |
| [配置参考](docs/configuration.md) | 全部配置项 |
| [API 使用](docs/api.md) | 接口说明与示例 |
| [稳定代理网关](docs/gateway.md) | 网关与多级代理链 |
| [机场节点与多级代理](docs/airport.md) | 机场订阅与逐级切换 |
| [监控工作台](docs/dashboard.md) | 指标、趋势与在线策略 |
| [MCP 服务](docs/mcp.md) | AI Agent 接入、传输方式与工具列表 |
| [Docker 部署](docs/docker.md) | 容器化部署 |
| [托管部署](docs/deployment.md) | VPS、PaaS、HTTPS 部署 |
| [扩展代理源](docs/extending/fetcher.md) | 自定义采集源 |
| [扩展校验器](docs/extending/validator.md) | 自定义校验规则 |
| [变更日志](docs/changelog.md) | 版本记录 |

## 致谢与许可

- 本项目基于 [jhao104/proxy_pool](https://github.com/jhao104/proxy_pool) 演进而来，感谢原作者及社区贡献者；
- 机场节点能力依赖 [sing-box](https://github.com/SagerNet/sing-box)（GPLv3，本项目仅通过独立进程调用，不包含其代码）；
- 本项目使用 [MIT License](LICENSE) 开源，请遵守相关服务商条款与当地法律法规，勿用于非法用途。
