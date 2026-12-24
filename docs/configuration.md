# 配置参考

配置文件 `setting.py` 位于项目的主目录下，配置主要分为以下几类：**服务配置**、**代理更换策略**、**代理网关**、**多级代理**、**机场节点**、**WAF 检测**、**监控工作台**、**数据库配置**、**采集配置**、**校验配置**、**调度配置**。

> **前端运行时覆盖**：`AIRPORT_ENABLED`、`AIRPORT_SUBSCRIPTION_URL`、`AIRPORT_MAX_NODES` 以及全部 `GATEWAY_CHAIN_*` 配置可以在监控工作台的「策略与配置」面板中直接修改。前端保存的值存入监控 SQLite（`runtime_config_override`），优先级高于 `setting.py` 和环境变量；`GATEWAY_CHAIN_*` 修改后网关热生效，机场配置修改后调度器在下一轮采集按新配置执行。点击「恢复配置默认」可清除覆盖。详见 [监控工作台](dashboard.md)。

## 服务配置

### `HOST`

API 服务监听的 IP。本机访问设置为 `127.0.0.1`，开启远程访问设置为 `0.0.0.0`。

- 默认值：`"0.0.0.0"`

### `PORT`

API 服务监听的端口。

- 默认值：`5010`

## 代理更换策略

### `PROXY_STRATEGY`

API `/get` 接口的默认代理更换方式，也可通过请求参数 `strategy` 临时覆盖。

- `random`：随机选择
- `round_robin`：轮询选择
- `weighted`：按校验成功率加权随机

- 默认值：`"random"`

## 代理网关

### `GATEWAY_ENABLED`

使用 `python proxyPool.py all` 启动时是否同时启动代理网关。

- 默认值：`True`

### `GATEWAY_HOST` / `GATEWAY_PORT`

代理网关监听的地址和端口。客户端将该地址配置为 HTTP 代理即可。

- 默认值：`"0.0.0.0"` / `5011`

### `GATEWAY_STRATEGY`

网关默认使用的代理更换方式，取值同 `PROXY_STRATEGY`。

- 默认值：`"random"`

### `GATEWAY_AUTH`

网关认证信息，格式 `username:password`。留空表示不认证。

开启认证后，客户端还可以用 `策略名:password` 作为认证信息，在同一个网关地址上临时切换更换方式，例如 `round_robin:password`。

- 默认值：`""`

### `GATEWAY_RETRY`

单个请求在选择上游代理失败时的最大尝试次数。网关只会在“连接上游失败”时重试，不会重复发送已经发送过的请求体。

- 默认值：`3`

### `GATEWAY_CONNECT_TIMEOUT`

连接上游代理的超时时间，单位秒。

- 默认值：`10`

### `GATEWAY_HEADER_TIMEOUT`

读取客户端请求头、上游 CONNECT 响应的超时时间，单位秒。

- 默认值：`30`

### `GATEWAY_AUTO_CORRECT`

网关自动纠错总开关：失败出口代理熔断冷却、上游代理返回 `407/502/503/504` 时自动换线重试、多级链失败后降级单跳。设为 `False` 可恢复旧行为（不熔断、错误状态直接透传、链失败仍按原级数重试）。详见 [网关文档 - 自动纠错](gateway.md#自动纠错gateway_auto_correct)。

- 默认值：`True`

### `GATEWAY_HEALTH_FAILURE_THRESHOLD`

同一出口代理连续失败多少次后进入熔断冷却（最小 1）。

- 默认值：`2`

### `GATEWAY_HEALTH_COOLDOWN`

首次熔断冷却时间（秒）；冷却到期仍失败则每次翻倍；设为 `0` 关闭熔断（其余自动纠错仍生效）。

- 默认值：`60`

### `GATEWAY_HEALTH_MAX_COOLDOWN`

熔断冷却退避的时间上限（秒），不会小于 `GATEWAY_HEALTH_COOLDOWN`。

- 默认值：`600`

### `GATEWAY_ALLOW_LOCAL_UPSTREAM`

是否允许网关把本机/回环地址（`127.0.0.0/8`、`::1`、`localhost`、`0.0.0.0`、`::` 等）当作上游代理。默认 `False`：网关单跳、多级链、熔断降级都会过滤本机地址，宁可无代理可用（502）也不回退使用本机；机场节点 `127.0.0.1:210xx` 也会被过滤。设为 `True` 才允许（使用机场节点时需要）。

- 默认值：`False`

## 多级代理（网关）

开启后网关会为每个请求选择一条代理链：客户端 -> 代理1 -> 代理2 -> ... -> 目标，提高匿名性。

### `GATEWAY_CHAIN_ENABLED`

是否启用多级代理链。

- 默认值：`False`

### `GATEWAY_CHAIN_MAX`

每个请求最多经过的代理级数。`1` 等价于原来的单级代理行为。

- 默认值：`2`

### `GATEWAY_CHAIN_RANDOM`

是否在 `2 ~ GATEWAY_CHAIN_MAX` 之间随机选择级数，进一步增加匿名性。

- 默认值：`True`

### `GATEWAY_CHAIN_PREFER_AIRPORT`

是否优先把机场节点作为链路第一级，隐藏本机真实出口。

- 默认值：`True`

### `GATEWAY_CHAIN_HOP_STRATEGIES`

逐级切换：按级序号为每一级单独指定代理选择策略，实现“逐级代理，每级都可切换”。列表元素为 `random` / `round_robin` / `weighted`；空位（`None`/`-`）或超出列表长度的级数跟随请求策略。

```python
GATEWAY_CHAIN_HOP_STRATEGIES = ["round_robin", "random"]  # 第1级轮询、第2级随机
```

- 默认值：`[]`（所有级都用请求策略）

### `GATEWAY_CHAIN_HOP_SOURCES`

逐级切换：按级序号为每一级单独指定代理来源过滤，实现“某一级只用机场节点、另一级不限来源”。空位（`None`/`-`/`any`）或超出列表长度的级数不限制来源；配置来源时优先取该来源，取不到自动回退池中任意代理。

```python
GATEWAY_CHAIN_HOP_SOURCES = ["airport", ""]  # 第1级机场节点、第2级不限来源
```

- 默认值：`[]`

> 两个逐级列表的长度不必等于 `GATEWAY_CHAIN_MAX`，未覆盖的级数使用默认行为；修改后需重启网关进程生效。

### `GATEWAY_STRIP_HEADERS`

转发请求时剥离的请求头列表，避免 `X-Forwarded-For`、`Via` 等头部泄漏客户端信息。

- 默认值：`["X-Forwarded-For", "X-Real-IP", "X-Client-IP", "Client-IP", "True-Client-IP", "CF-Connecting-IP", "Forwarded", "Via", "X-Originating-IP", "X-Remote-IP", "X-Remote-Addr"]`

## 机场节点

机场（付费代理订阅）节点由 sing-box 转换成本地 socks5 代理后加入代理池，详见 [机场节点与多级代理](airport.md)。

### `AIRPORT_ENABLED`

是否启用机场节点接入。

- 默认值：`False`

### `AIRPORT_SUBSCRIPTION_URL` / `AIRPORT_SUBSCRIPTION_FILE`

机场订阅地址与本地订阅文件。支持 sing-box JSON、Clash YAML、base64 节点列表与分享链接列表；订阅地址非空时自动下载并缓存到本地文件。

- 默认值：`""` / `"data/airport/subscription.txt"`

### `AIRPORT_SINGBOX_PATH`

sing-box 可执行文件路径。留空时自动查找 `tools/sing-box/` 与 `PATH`。

- 默认值：`""`

### `AIRPORT_SINGBOX_VERSION`

`python proxyPool.py airport --install` 下载的 sing-box 版本。

- 默认值：`"1.14.9"`

### `AIRPORT_CONFIG_PATH`

生成的 sing-box 配置文件路径。

- 默认值：`"data/airport/sing-box.json"`

### `AIRPORT_BASE_PORT`

各节点本地监听端口起始值（只监听 `127.0.0.1`），节点数为 N 时占用 `[BASE_PORT, BASE_PORT+N)`。

- 默认值：`21001`

### `AIRPORT_MAX_NODES`

单次最多启用的节点数。

- 默认值：`20`

### `AIRPORT_REFRESH_HOURS`

订阅缓存有效期（小时），过期后采集时会自动重新下载。

- 默认值：`12`

### `AIRPORT_START_TIMEOUT`

启动 sing-box 并等待本地端口就绪的超时时间，单位秒。

- 默认值：`15`

### `AIRPORT_LOG_PATH`

sing-box 运行日志路径。

- 默认值：`"data/airport/sing-box.log"`

## WAF 检测

> 运行时指纹覆盖：工作台「WAF 指纹规则」面板与 MCP 工具 `waf_rule_save` / `waf_rule_delete` 可以新增、修改、停用和恢复 WAF 指纹，覆盖保存在监控 SQLite 的 `waf_rules_override`，优先于内置定义（`helper/waf.py` 中的 `BUILTIN_RULES`）；网关在请求入口约 2 秒内热加载，无需重启。下面仍列出来自 `setting.py` / 环境变量的静态 WAF 配置，其中 `WAF_CUSTOM_*` 旧式自定义规则继续生效并与运行时指纹共存。

以下配置只影响网关的普通 HTTP 转发。HTTPS CONNECT 隧道内容已加密，无法检测目标站 WAF。

### `WAF_DETECT_ENABLED`

是否开启 WAF 指纹检测。命中后网关会自动换下一个代理重试。

- 默认值：`True`

### `WAF_SCORE_THRESHOLD`

指纹命中分数阈值。分数越高越不容易误判：

- `1`：弱指纹也会命中，例如仅 `Server: cloudflare`；
- `2`：推荐值，弱指纹需要配合可疑状态码或其他指纹；
- `3`：只命中强指纹。

- 默认值：`2`

### `WAF_BODY_PREFIX_SIZE`

读取响应体前缀用于关键词检测的最大字节数。设为 `0` 可关闭响应体关键词检测，仅使用响应头和状态码。

- 默认值：`32768`

### `WAF_BODY_READ_TIMEOUT`

读取响应体前缀的超时时间，单位秒。超时后继续正常转发响应。

- 默认值：`2`

### `WAF_MAX_REPLAY_BODY`

WAF 命中后允许缓存并重放的请求体上限，单位字节。超过该值、使用 chunked 或带 `Expect: 100-continue` 的请求只流式转发，不做 WAF 重试。

- 默认值：`1048576`（1MB）

### `WAF_CUSTOM_HEADERS`

自定义 WAF 响应头规则。列表元素可以是：

- `"header-name"`：响应头存在即命中；
- `"header-name:value-substring"`：响应头值包含指定子串时命中。

```python
WAF_CUSTOM_HEADERS = ["x-my-waf", "x-company-waf: blocked"]
```

- 默认值：`[]`

### `WAF_CUSTOM_KEYWORDS`

自定义响应体关键词，大小写不敏感。

```python
WAF_CUSTOM_KEYWORDS = ["custom block page", "自定义拦截页面"]
```

- 默认值：`[]`

### `WAF_CUSTOM_STATUS`

直接判定为 WAF 的状态码列表。

```python
WAF_CUSTOM_STATUS = [418]
```

- 默认值：`[]`

## 监控工作台

### `MONITOR_ENABLED`

是否启用监控工作台指标。关闭后工作台数据接口返回 503，代理池和网关仍正常工作。

- 默认值：`True`

### `MONITOR_DB_PATH`

监控指标 SQLite 文件路径。相对路径基于项目根目录。

- 默认值：`"data/monitor.db"`

### `MONITOR_AUTH_USER` / `MONITOR_AUTH_PASSWORD`

工作台登录账号和密码。工作台强制登录，请务必修改默认密码。

```python
MONITOR_AUTH_USER = "admin"
MONITOR_AUTH_PASSWORD = "change-me"
```

- 默认值：`"admin"` / `"change-me"`

### `MONITOR_SESSION_TTL`

登录会话有效期，单位秒。

- 默认值：`86400`

### `MONITOR_COOKIE_SECURE`

是否只通过 HTTPS 发送登录 Cookie。通过 HTTPS 访问工作台时建议设为 `True`。

- 默认值：`False`

### `MONITOR_RETENTION_DAYS`

趋势、网关指标和 WAF 事件的保留天数。

- 默认值：`7`

### `MONITOR_REFRESH_SECONDS`

工作台 SSE 不可用或断线时，前端回退轮询的间隔，单位秒。SSE 正常连接时按固定节奏推送：网关指标 1 秒、WAF 2 秒、代理池 3 秒、趋势 10 秒。

- 默认值：`5`

## MCP 服务

MCP（Model Context Protocol）服务端让 AI 客户端直接查询/管理代理池、切换策略、在线配置和经代理发起请求。详细说明见 [MCP 服务](mcp.md)。

### `MCP_ENABLED`

是否在 API 服务上挂载 Streamable HTTP 端点 `/mcp`。关闭后该端点返回 404；`python proxyPool.py mcp` 的 stdio 模式不依赖此开关。

- 默认值：`True`

### `MCP_AUTH_TOKEN`

MCP HTTP 端点的 Bearer 访问令牌。非空时客户端必须发送 `Authorization: Bearer <token>`；为空不校验（建议仅本机或内网使用）。

- 默认值：`""`

### `MCP_FETCH_TIMEOUT`

MCP `fetch_url` 工具发起请求的默认超时时间，单位秒（工具参数 `timeout` 可覆盖，范围 1~120）。

- 默认值：`30`

### `MCP_FETCH_MAX_BYTES`

MCP `fetch_url` 工具默认最多读取的响应体字节数（工具参数 `max_bytes` 可覆盖）。超出会截断并返回 `truncated: true`。

- 默认值：`65536`

## 数据库配置

### `DB_CONN`

存放代理 IP 的数据库 URI，配置格式为：

```
db_type://[[user]:[pwd]]@ip:port/[db]
```

目前支持的 `db_type`：`redis`、`ssdb`。

配置示例：

```python
# Redis
DB_CONN = 'redis://@127.0.0.1:6379'
DB_CONN = 'redis://:123456@127.0.0.1:6379'
DB_CONN = 'redis://:123456@127.0.0.1:6379/15'

# SSDB
DB_CONN = 'ssdb://@127.0.0.1:8888'
DB_CONN = 'ssdb://:123456@127.0.0.1:8888'
```

### `TABLE_NAME`

存放代理的数据载体名称。SSDB 和 Redis 的存放结构为 hash。

- 默认值：`"use_proxy"`

## 采集配置

代理采集采用插件架构，调度器自动扫描 `fetcher/sources/` 目录，加载所有 `enabled=True` 的代理源。新增代理源只需在 `sources/` 下创建文件（声明 `protocol`），无需修改配置。当前仅保留 HTTPS/SOCKS5 代理源，纯 HTTP 源已移除；机场节点采集见 [机场节点](#机场节点)。

查看当前启用的代理源及协议：

```bash
python proxyPool.py fetcher
```

### `PROXY_FETCHER_EXCLUDE`

代理源黑名单。列表中的类名对应的代理源不会被加载，即使 `enabled=True`。适用于临时禁用某个代理源而不修改其源文件。

```python
PROXY_FETCHER_EXCLUDE = [
    # "ProxiFlyHttpsFetcher",   # 临时禁用 Proxifly HTTPS 源
]
```

## 校验配置

### `HTTP_URL`

用于检验代理是否可用的地址（校验器会发起 HEAD 请求并要求返回 200）。默认使用稳定的 `http://www.baidu.com`；`http://httpbin.org` 的 HTTP(80) 端口在部分网络/机场节点上不稳定，容易导致节点校验超时。

- 默认值：`"http://www.baidu.com"`

### `HTTPS_URL`

用于检验代理是否支持 HTTPS 的地址。

- 默认值：`"https://www.qq.com"`

### `VERIFY_TIMEOUT`

检验代理的超时时间，单位秒。使用代理访问 `HTTP_URL` / `HTTPS_URL` 耗时超过 `VERIFY_TIMEOUT` 时，视为代理不可用。

- 默认值：`10`

### `MAX_FAIL_COUNT`

检验代理允许的最大失败次数。超过则剔除代理。

- 默认值：`0`（即失败一次即删除）

### `POOL_SIZE_MIN`

代理检测定时任务运行前，若代理数量小于 `POOL_SIZE_MIN`，则先运行抓取程序。

- 默认值：`20`

## 代理属性

### `PROXY_REGION`

是否启用代理地域属性。开启后会尝试解析代理 IP 的地理位置信息。

- 默认值：`True`

地区解析由 `helper/region.py` 的 `RegionResolver` 完成：仅查询公网 IP（内网/回环地址跳过），成功结果按 IP 缓存 6 小时，失败返回空字符串（不写入 `"error"`），连续失败 3 次自动熔断冷却；失败日志只在外网查询熔断时输出一次告警，不会为每个代理刷超时错误。

### `REGION_API_URL`

地区解析 API 模板，`{ip}` 为占位符。默认 `ipwho.is`（HTTPS，读取 `countryCode`，兼容 `country_code` / `countryCode` 字段）；旧默认 `https://api.ip.sb/geoip/{ip}` 在部分网络下响应接近/超过 2 秒，会批量超时，已弃用。示例：`http://ip-api.com/json/{ip}?fields=status,countryCode`。

- 默认值：`"https://ipwho.is/{ip}"`

### `REGION_LOOKUP_TIMEOUT`

单次地区解析请求超时时间（秒）。

- 默认值：`3`

### `REGION_LOOKUP_COOLDOWN`

连续 3 次地区解析失败后暂停外网查询的冷却时间（秒）；冷却期间直接跳过地区查询，不阻塞代理校验、不刷超时日志。

- 默认值：`300`

## 调度配置

### `TIMEZONE`

调度器的时区设置。如果在虚拟机上运行时出现 `ValueError: Timezone offset does not match system offset` 错误，请设置该配置项。

- 默认值：`"Asia/Shanghai"`
