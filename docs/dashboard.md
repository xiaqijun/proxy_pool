# 监控工作台

监控工作台是一个独立的 React 单页应用，由 API 服务在 `/dashboard/` 路径下提供。它展示代理池、网关和 WAF 指标，并支持在线切换默认代理策略。

## 启动

工作台随 API 服务启动：

```console
python proxyPool.py server
```

访问：

```text
http://127.0.0.1:5010/dashboard/
```

如果使用 `python proxyPool.py all`，API 和网关会同时启动，工作台也能看到网关指标。

## 登录

工作台强制登录，默认账号：

```python
# setting.py
MONITOR_AUTH_USER = "admin"
MONITOR_AUTH_PASSWORD = "change-me"
```

请务必修改默认密码，推荐通过环境变量配置：

```console
MONITOR_AUTH_USER=admin
MONITOR_AUTH_PASSWORD=your-strong-password
```

会话有效期由 `MONITOR_SESSION_TTL` 控制（默认 24 小时）。如果通过 HTTPS 访问，请设置 `MONITOR_COOKIE_SECURE=True`。

工作台使用 Flask 签名 Cookie 保存登录态，Cookie 设置为 `HttpOnly`、`SameSite=Strict`。连续登录失败会触发临时锁定。

## 功能

### 代理池概览

- 代理总数、实际代理协议分布（HTTP / HTTPS / SOCKS4 / SOCKS5，按 `protocol` 字段统计）与 HTTPS 支持数量
- 健康 / 有失败代理数量
- 平均失败次数、平均校验次数
- 来源和地区分布

> 说明：`/overview` 返回的 `pool.http` / `pool.https` 是早期字段，表示**不支持 / 支持 HTTPS** 的代理数（`pool.https` 同时以 `pool.https_supported` 返回）；**实际协议分布**看 `pool.protocols`（如 `{"socks5": 128, "https": 210, "http": 21}`）。工作台「协议分布」卡片与代理列表的「协议」列均使用 `protocol` 字段，「HTTPS 支持」为单独一列。

### 代理列表

- 搜索代理地址、来源、地区
- 按实际代理协议（HTTP/HTTPS/SOCKS4/SOCKS5）、HTTPS 支持、来源、健康状态筛选
- 按地址、失败次数、校验次数、校验时间排序
- 分页
- 删除指定代理

### 实时推送

工作台通过 SSE（Server-Sent Events）接收实时数据：

| 数据 | 推送间隔 |
|------|----------|
| 网关指标 | 1 秒 |
| WAF 事件 | 2 秒 |
| 代理池与策略 | 3 秒 |
| 趋势数据 | 10 秒 |

- 断线时浏览器自动重连；
- SSE 不可用或连接失败时自动回退到轮询（间隔由 `MONITOR_REFRESH_SECONDS` 控制）；
- 反向代理需要关闭响应缓冲，接口已返回 `X-Accel-Buffering: no`；
- SSE 连接会占用一个 WSGI worker，多个并发工作台连接建议使用 gevent/eventlet worker 或独立部署。

### 趋势图

- 代理池总数 / HTTP / HTTPS 趋势（每分钟快照）
- 网关请求、成功、WAF 命中、错误趋势

调度器每分钟记录一次代理池快照；打开工作台时也会补充记录。历史数据保留 `MONITOR_RETENTION_DAYS` 天。

### 网关与 WAF 统计

- 24 小时网关请求量、成功率
- WAF 命中次数、最终拦截次数、重试次数
- 平均/最大延迟
- WAF 类型分布
- 最近 WAF 事件（时间、规则、分数、目标、代理、是否重试/最终拦截）

### WAF 指纹规则管理

工作台「WAF 指纹规则」面板可在线维护 WAF 识别指纹（无需修改 `setting.py`、无需重启）：

- **内置 15 条指纹**：`cloudflare`、`akamai`、`aws_waf`、`imperva`、`sucuri`、`f5_bigip`、`modsecurity`、`barracuda`、`fortiweb`、`aliyun_waf`、`tencent_waf`、`baidu_yunjiasu`、`safedog`、`knownsec`、`generic`；
- **编辑修改**：编辑任意指纹（包括内置指纹）后保存；同名内置规则保存为运行时覆盖（列表标记「已修改」），可点击「恢复默认」回到内置定义。也可单独「停用」一条指纹；
- **新增自定义指纹**：点击「+ 新增指纹」，填写规则名称（字母/数字/下划线/点/连字符，`custom` 为保留名）、显示名称（可选）、启用状态、规则阈值（1~20，留空用全局阈值 `WAF_SCORE_THRESHOLD`）、响应头信号（`name`、可选 `value` 包含值、`score` 1~20，`name` 支持 `x-waf-*` 前缀通配）、关键词信号（不区分大小写，`score` 1~20）、附加状态码（可选）；
- **评分规则**：同一规则内命中的响应头/关键词分值累加（默认每个信号 2 分），达到规则阈值（或全局阈值）即判定命中；状态码仅在已有其他信号命中时额外 +1 分，不能单独触发；每条规则至少需要一个响应头或关键词信号；
- **生效方式**：规则覆盖保存于监控 SQLite 的 `waf_rules_override`；保存、停用、删除或恢复后网关在下一个请求热加载（约 2 秒缓存），无需重启；`WAF_DETECT_ENABLED` 仍由 `setting.py`/环境变量控制；
- **恢复全部默认**：清除所有自定义规则与内置覆盖；
- 与 `setting.py` 的 `WAF_CUSTOM_HEADERS` / `WAF_CUSTOM_KEYWORDS` / `WAF_CUSTOM_STATUS` 旧式环境变量规则兼容共存（命中事件规则名仍为 `custom`）。

### 代理链统计

工作台会把网关请求按上游链路聚合统计（包括单级代理与多级代理链）：

- 链路请求总量、多级请求占比、平均级数
- 按级数分布（单级 / 2 级 / 3 级…）的请求量、成功率、平均延迟
- Top 链路排行（完整链路标签、级数、请求量、成功率、平均延迟）
- 第一级使用情况（哪个机场节点或代理作为第一跳、请求量、成功率）
- 策略与配置面板会展示当前多级代理开关、逐级策略与逐级来源配置

数据来自网关指标中的上游标签（如 `机场节点 > 免费代理`），保留天数与其它指标一致。接口：`GET /dashboard/api/chains?hours=24&top=10`。

### 策略与配置

- 查看当前生效策略、配置默认策略、运行时覆盖
- 在线切换 `random` / `round_robin` / `weighted`
- 恢复配置默认策略
- 查看网关地址、重试、超时、WAF 阈值、请求体重放上限、指标保留天数等配置
- 查看多级代理开关、逐级策略（`GATEWAY_CHAIN_HOP_STRATEGIES`）与逐级来源（`GATEWAY_CHAIN_HOP_SOURCES`）

#### 前端在线配置（机场节点 / 多级代理链）

工作台直接提供可编辑表单，无需再改 `setting.py`：

- **机场节点**：启用开关、订阅地址、最大节点数；保存后调度器在下一轮采集（≤5 分钟）按新配置拉取订阅并启动 sing-box；停用后调度器下一轮会停止 sing-box，旧节点会被校验淘汰；
- **多级代理链**：启用开关、最大级数、随机级数、第一级优先机场节点、逐级策略、逐级来源；保存后网关在下一个请求自动热加载（读取缓存约 2 秒），无需重启网关进程；
- 表单下方提供「恢复配置默认」按钮，清除所有前端保存的运行时覆盖，回落到 `setting.py` / 环境变量默认值（不影响策略切换的运行时覆盖）。

实现说明：

- 运行时覆盖保存在监控 SQLite（`data/monitor.db`）的 `settings` 表，key 为 `runtime_config_override`，重启进程后依然生效；优先级高于 `setting.py` 与环境变量；
- 保存后响应返回最新 `config`，概览/SSE 推送也会更新；调度器与网关各自通过 2 秒进程内缓存读取覆盖，因此机场配置最多延迟到下一轮采集生效，链路配置在下一个请求生效；
- 订阅地址可能包含机场令牌，请保护好 `data/monitor.db` 与工作台账号，不要把数据库文件提交到仓库；
- 当前可通过前端覆盖的配置项：`AIRPORT_ENABLED`、`AIRPORT_SUBSCRIPTION_URL`、`AIRPORT_MAX_NODES`、`GATEWAY_CHAIN_ENABLED`、`GATEWAY_CHAIN_MAX`、`GATEWAY_CHAIN_RANDOM`、`GATEWAY_CHAIN_PREFER_AIRPORT`、`GATEWAY_CHAIN_HOP_STRATEGIES`、`GATEWAY_CHAIN_HOP_SOURCES`。

配置接口（需登录）：

```http
POST /dashboard/api/config
Content-Type: application/json

{
  "airport": {
    "enabled": true,
    "subscription_url": "https://airport.example/api/v1/client/subscribe?token=xxx",
    "max_nodes": 20
  },
  "chain": {
    "enabled": true,
    "max": 2,
    "random": true,
    "prefer_airport": true,
    "hop_strategies": ["round_robin", "random"],
    "hop_sources": ["airport", ""]
  }
}
```

可只提交 `airport` 或 `chain` 部分字段（部分更新）；校验失败返回 400（如订阅地址非 http/https、未知策略、级数越界等）。`POST /dashboard/api/config/reset` 清除运行时配置覆盖。

运行时策略覆盖写入 SQLite，API 和网关进程会在约 2 秒内生效。

## 指标存储

指标使用 SQLite 存储：

```python
MONITOR_DB_PATH = "data/monitor.db"
```

- 默认相对于项目根目录；
- 多进程（API、scheduler、gateway）通过同一个 SQLite 文件共享指标；
- 网关指标按分钟聚合，同时按上游标签（单级代理或 `代理1 > 代理2` 链路）聚合到 `gateway_upstreams` 表，用于代理链统计；
- 使用 WAL 模式，写指标不会阻塞代理转发；
- 监控写入失败会被忽略，不影响代理池和网关主流程；
- Docker 部署时建议把 `data/` 挂载为持久卷。

## 配置

| 配置 | 默认值 | 说明 |
|------|--------|------|
| `MONITOR_ENABLED` | `True` | 是否启用工作台指标 |
| `MONITOR_DB_PATH` | `data/monitor.db` | 指标 SQLite 路径 |
| `MONITOR_AUTH_USER` | `admin` | 登录用户名 |
| `MONITOR_AUTH_PASSWORD` | `change-me` | 登录密码，必须修改 |
| `MONITOR_SESSION_TTL` | `86400` | 会话有效期（秒） |
| `MONITOR_COOKIE_SECURE` | `False` | HTTPS 部署时设为 `True` |
| `MONITOR_RETENTION_DAYS` | `7` | 指标保留天数 |
| `MONITOR_REFRESH_SECONDS` | `5` | 前端轮询间隔（秒） |

## API

工作台数据接口位于 `/dashboard/api/`，除登录接口外均需要登录：

| 接口 | 方法 | 说明 |
|------|------|------|
| `/dashboard/api/session` | GET | 当前登录状态 |
| `/dashboard/api/login` | POST | 登录 |
| `/dashboard/api/logout` | POST | 退出 |
| `/dashboard/api/overview` | GET | 概览（`pool.protocols` 实际协议分布、`pool.https_supported`）、网关/WAF 统计、策略配置 |
| `/dashboard/api/stream` | GET | SSE 实时推送 |
| `/dashboard/api/proxies` | GET | 代理列表、筛选（`q`、`protocol`、`https`、`source`、`status`）、分页；返回 `protocols` 实际协议列表 |
| `/dashboard/api/proxies/delete` | POST | 删除代理 |
| `/dashboard/api/trends` | GET | 代理池和网关趋势 |
| `/dashboard/api/waf` | GET | WAF 规则统计和最近事件 |
| `/dashboard/api/waf/rules` | GET / POST | 获取全部 WAF 指纹规则（含 `enabled`、`threshold`、`counts`）；新增/修改规则（部分字段可省略；同名内置规则保存为覆盖） |
| `/dashboard/api/waf/rules/<name>` | DELETE | 删除自定义指纹；对内置指纹则移除运行时覆盖、恢复默认定义 |
| `/dashboard/api/waf/rules/reset` | POST | 清除全部 WAF 指纹运行时覆盖，恢复内置默认指纹 |
| `/dashboard/api/chains` | GET | 代理链统计（级数分布 / Top 链路 / 第一级使用） |
| `/dashboard/api/config` | GET / POST | 读取配置摘要；保存机场节点/多级代理链运行时配置 |
| `/dashboard/api/config/reset` | POST | 清除前端保存的运行时配置覆盖 |
| `/dashboard/api/strategy` | POST | 设置或重置运行时策略 |
| `/dashboard/api/health` | GET | 工作台存储健康状态 |

## 前端开发与构建

前端源码位于 `dashboard/`：

```console
cd dashboard
npm install
npm run dev      # 开发模式，API 代理到 127.0.0.1:5010
npm run build    # 输出到 ../monitor/static
```

生产环境需要先执行 `npm run build`，然后启动或重启 API 服务。仓库已包含构建产物，直接部署即可。

## 注意

- 工作台登录凭证与现有 API 鉴权相互独立，现有 `/get` 等接口默认仍然公开。
- 如果 API 部署在反向代理后，请确保正确转发 Cookie 和 `X-Forwarded-*` 头。
- 公网环境务必修改默认密码，并在 HTTPS 下启用 `MONITOR_COOKIE_SECURE`。
