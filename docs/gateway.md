# 稳定代理网关

代理网关提供一个固定的代理地址。客户端只需要配置一次，后续请求由网关按策略自动选择、更换上游代理，适合不想在业务代码里反复调用 `/get` 的场景。

## 启动

```console
# 单独启动网关
python proxyPool.py gateway

# 同时启动 API 和网关
python proxyPool.py all
```

默认监听 `0.0.0.0:5011`，可通过 `GATEWAY_HOST` / `GATEWAY_PORT` 修改。生产环境建议把网关作为独立进程启动；`all` 命令会把网关放在 API 进程的后台线程中，适合本地或简单部署。

## 客户端配置

把网关地址配置为 HTTP 代理即可。

```console
# HTTP
curl -x http://127.0.0.1:5011 http://httpbin.org/ip

# HTTPS（CONNECT 隧道）
curl -x http://127.0.0.1:5011 https://httpbin.org/ip
```

Python `requests`：

```python
import requests

proxies = {
    "http": "http://127.0.0.1:5011",
    "https": "http://127.0.0.1:5011",
}
print(requests.get("https://httpbin.org/ip", proxies=proxies, timeout=10).text)
```

浏览器或系统代理：HTTP 代理和 HTTPS 代理都填写 `127.0.0.1:5011`。

## 上游代理类型

网关会根据代理池中每个代理的 `protocol` 字段自动选择上游通信方式，客户端始终把网关当作 HTTP 代理使用，无需感知上游协议：

| 协议 | 说明 |
|------|------|
| `http` | 普通 HTTP 代理（默认），支持 HTTP 转发与 HTTPS CONNECT |
| `https` | TLS 加密的 HTTP 代理 |
| `socks4` | SOCKS4/SOCKS4a，支持域名目标 |
| `socks5` | SOCKS5，支持域名目标与用户名/密码认证（代理地址形如 `user:pass@host:port`） |

SOCKS 上游会先完成握手再转发数据：HTTPS 请求握手完成后直接建立隧道，普通 HTTP 请求则以 origin-form 方式发送；握手失败会自动切换下一个代理重试。

## 多级代理

开启多级代理后，网关会为每个请求选择一条代理链：客户端 -> 代理1 -> 代理2 -> ... -> 目标。目标站只能看到最后一级代理的 IP，链路中每一级也只知道自己上下游，从而提升匿名性。

```python
# setting.py
GATEWAY_CHAIN_ENABLED = True
GATEWAY_CHAIN_MAX = 2          # 最多两级
GATEWAY_CHAIN_RANDOM = True    # 在 2~MAX 之间随机
GATEWAY_CHAIN_PREFER_AIRPORT = True   # 第一级优先机场节点
```

- 客户端仍然只需要把网关当普通 HTTP 代理使用，链路对客户端透明；
- 链路中任意一级失败或命中 WAF 时会自动换一条链重试，受 `GATEWAY_RETRY` 限制；
- 同一条链不会重复使用同一个代理；可用节点不足时自动降级为更短的链路；
- 日志与监控中的上游记为 `代理1 > 代理2`；监控工作台会统计级数分布、Top 链路与第一级使用情况；
- 级数越多延迟和失败率越高，建议从 `GATEWAY_CHAIN_MAX = 2` 开始。

### 逐级切换（每级独立策略/来源）

多级代理中每一级都可以单独配置“怎么切换”和“从哪个池里选”，互不影响：

```python
# 第1级：机场节点中轮询；第2级：任意代理中随机；第3级：加权
GATEWAY_CHAIN_ENABLED = True
GATEWAY_CHAIN_MAX = 3
GATEWAY_CHAIN_HOP_STRATEGIES = ["round_robin", "random", "weighted"]

# 逐级来源：第1、2级只用机场节点，第3级不限来源（含免费 HTTPS/SOCKS5 代理）
GATEWAY_CHAIN_HOP_SOURCES = ["airport", "airport", ""]
```

规则：

- 列表按级序号对应（第 1 级为下标 0），空位 `None`/`-` 表示该级使用默认：策略跟随请求策略（`GATEWAY_STRATEGY` 或认证头覆盖），来源跟随 `GATEWAY_CHAIN_PREFER_AIRPORT`（仅第一级默认优先机场节点）；
- 每个请求都会重新为每一级选代理，因此每一级都在“切换”；
- 配置了来源的级优先取该来源，取不到自动回退池中任意代理，保证链路不会因来源为空而中断；
- 两个列表可只写前几级，超出长度的级数使用默认行为；修改配置需重启网关进程生效。

客户端无需任何改动，仍然把网关当普通 HTTP 代理使用即可。

### 匿名化请求头

网关转发请求时默认剥离以下请求头，避免目标站识别真实客户端：

`X-Forwarded-For`、`X-Real-IP`、`X-Client-IP`、`Client-IP`、`True-Client-IP`、`CF-Connecting-IP`、`Forwarded`、`Via`、`X-Originating-IP`、`X-Remote-IP`、`X-Remote-Addr`

可通过 `GATEWAY_STRIP_HEADERS` 增删该列表。

## 更换方式

网关默认使用 `GATEWAY_STRATEGY` 指定的方式：

| 策略 | 说明 |
|------|------|
| `random` | 每次请求随机选择 |
| `round_robin` | 按代理地址稳定排序后轮询 |
| `weighted` | 按校验成功率加权随机 |

### 同一个网关切换策略

开启 `GATEWAY_AUTH` 后，可以用“策略名:密码”作为代理认证信息：

```python
# setting.py
GATEWAY_AUTH = "user:password"
```

```console
curl -x http://round_robin:password@127.0.0.1:5011 http://httpbin.org/ip
curl -x http://weighted:password@127.0.0.1:5011 http://httpbin.org/ip
```

普通认证 `user:password` 仍然可用，此时使用默认策略。

未开启 `GATEWAY_AUTH` 时，也可以直接把策略名作为代理用户名（密码任意）来切换：

```console
curl -x http://round_robin:any@127.0.0.1:5011 http://httpbin.org/ip
```

## 认证

`GATEWAY_AUTH` 留空表示不认证。网关监听在 `0.0.0.0` 且未配置认证时，启动日志会输出安全警告。建议在公网环境务必配置认证，或只监听 `127.0.0.1`。

## WAF 自动检测

网关转发普通 HTTP 响应时会读取响应头、状态码和响应体前缀，识别 WAF 拦截页；命中后自动换下一个代理重试。

### 内置指纹

- Cloudflare
- Akamai
- AWS WAF
- Imperva / Incapsula
- Sucuri
- F5 BIG-IP ASM
- ModSecurity
- Barracuda
- FortiWeb
- 阿里云 WAF
- 腾讯云 WAF
- 百度云加速
- 安全狗
- 创宇盾
- 通用 WAF 拦截页关键词

检测采用评分机制：强指纹（如 `CF-Mitigated: challenge`）可直接命中，弱指纹（如 `Server: cloudflare`）需要配合可疑状态码或其他指纹。默认阈值为 `WAF_SCORE_THRESHOLD = 2`。

### 命中后的行为

- 请求体较小且可重放时，自动换下一个代理重试，最多 `GATEWAY_RETRY` 次；
- 所有代理都被 WAF 拦截时，返回最后一次 WAF 响应，并附加 `X-ProxyPool-WAF`、`X-ProxyPool-WAF-Score` 响应头；
- 连接失败和 WAF 命中都会切换到下一个代理，最多 `GATEWAY_RETRY` 次；
- 不会把已发送的请求体重复提交给同一个上游代理。

### 请求体限制

为了在 WAF 命中后重放请求，网关会缓存不超过 `WAF_MAX_REPLAY_BODY` 的请求体。以下情况只流式转发，不做 WAF 重试：

- `Transfer-Encoding: chunked`
- 请求体超过 `WAF_MAX_REPLAY_BODY`
- 带 `Expect: 100-continue`

### 自定义规则

```python
# setting.py

# 响应头存在即命中；也可以写 "header-name:value-substring"
WAF_CUSTOM_HEADERS = [
    "x-my-waf",
    "x-company-waf: blocked",
]

# 响应体关键词，大小写不敏感
WAF_CUSTOM_KEYWORDS = [
    "custom block page",
    "自定义拦截页面",
]

# 这些状态码直接判定为 WAF
WAF_CUSTOM_STATUS = [418]
```

也可以通过环境变量配置，多个值用逗号分隔：

```console
WAF_CUSTOM_HEADERS="x-my-waf,x-company-waf: blocked"
WAF_CUSTOM_KEYWORDS="custom block page,自定义拦截页面"
WAF_CUSTOM_STATUS="418,403"
```

### 配置项

| 配置 | 默认值 | 说明 |
|------|--------|------|
| `WAF_DETECT_ENABLED` | `True` | 是否开启网关 WAF 检测 |
| `WAF_SCORE_THRESHOLD` | `2` | 指纹命中分数阈值 |
| `WAF_BODY_PREFIX_SIZE` | `32768` | 读取响应体前缀的最大字节数 |
| `WAF_BODY_READ_TIMEOUT` | `2` | 读取响应体前缀的超时秒数 |
| `WAF_MAX_REPLAY_BODY` | `1048576` | 可缓存并重放的请求体上限 |
| `WAF_CUSTOM_HEADERS` | `[]` | 自定义响应头规则 |
| `WAF_CUSTOM_KEYWORDS` | `[]` | 自定义响应体关键词 |
| `WAF_CUSTOM_STATUS` | `[]` | 直接判定为 WAF 的状态码 |

### WAF 检测限制

- HTTPS 通过 CONNECT 隧道转发，内容已加密，网关无法检测目标站 WAF；
- 只读取响应体前缀，关键词跨越前缀边界或使用 br 等不支持的压缩编码时可能漏检；
- 通用关键词可能对正常 403 页面产生误判，可通过提高 `WAF_SCORE_THRESHOLD` 或关闭 `WAF_DETECT_ENABLED` 调整；
- 开启 WAF 检测后，网关会在转发前读取响应体前缀，可能增加首包延迟；`text/event-stream` 等流式响应会跳过响应体检测；
- WAF 检测只影响网关 HTTP 转发，不会修改代理池数据。

## 重试

当连接上游代理失败时，网关会自动选择下一个代理重试，最多 `GATEWAY_RETRY` 次。WAF 命中后的重试也受该次数限制。已经发送过请求体后不会重试，避免重复提交数据。

## 自动纠错（`GATEWAY_AUTO_CORRECT`）

网关默认开启自动纠错（`GATEWAY_AUTO_CORRECT=true`），无需客户端修改；它由运行时健康表、错误响应换线和多级链降级组成：

### 1. 失败出口熔断与自动恢复

- 网关以本次请求的**最终出口代理**（单跳即该代理；多级链为最后一跳）为健康统计单位；连接失败、响应头/握手超时、响应无效、上游返回异常状态等都会计一次失败。
- 同一出口连续失败达到 `GATEWAY_HEALTH_FAILURE_THRESHOLD`（默认 `2`）次后进入熔断，首次冷却 `GATEWAY_HEALTH_COOLDOWN`（默认 `60` 秒）；冷却结束后仍失败，则冷却时间翻倍，最长 `GATEWAY_HEALTH_MAX_COOLDOWN`（默认 `600` 秒）。
- 熔断期间选路自动跳过该代理；若整个池子的候选都在熔断冷却中，网关会忽略熔断做半开探测，避免整池被误判“无可用代理”而无法恢复。
- 冷却到期后代理重新参与选路；一旦成功，连续失败计数与冷却时间立即清零（日志 `Auto-correct: <proxy> recovered`）。
- 熔断与退避只发生在网关进程内存中，不修改 Redis 代理池、不删除代理；网关重启或调度器校验后按最新池数据重新开始。

### 2. 上游网关错误状态自动换线

对可重放请求（GET/HEAD/空请求体，或在 WAF 请求体缓存上限内已完整缓存的请求体），上游代理返回 `407 / 502 / 503 / 504` 时，网关不再把该错误直接透传给客户端，而是在剩余重试预算内换另一个代理/链重试，并跳过对这类错误页的 WAF 检测。最终成功时指标的 `retries` 会包含自动换线次数；重试耗尽才返回最后一次上游响应（`success=false`）。

不可重放的流式请求体（`Transfer-Encoding: chunked`、`Expect: 100-continue` 或超过 `WAF_MAX_REPLAY_BODY`）不会因收到 5xx 而重发，避免重复提交。

### 3. 多级链失败自动降级单跳

开启多级代理链后，如果某次选出的多跳链在建立隧道/连接阶段失败（或在 HTTP 转发中返回上述代理错误状态），本次请求的下一次尝试会**降级为单跳**，不会继续在坏的多级组合上消耗全部重试预算。若 `GATEWAY_CHAIN_PREFER_AIRPORT=true`，降级单跳时优先选机场节点，否则从剩余可用代理中选择。下一轮新请求仍按当前配置重新尝试多级链。

### 配置项

| 配置 | 默认值 | 说明 |
|------|--------|------|
| `GATEWAY_AUTO_CORRECT` | `True` | 自动纠错总开关；设为 `false` 恢复旧行为（不熔断、5xx 直接透传、链失败仍按原级数重试） |
| `GATEWAY_HEALTH_FAILURE_THRESHOLD` | `2` | 连续失败多少次后熔断，最小 1 |
| `GATEWAY_HEALTH_COOLDOWN` | `60` | 首次熔断冷却秒数，设为 0 关闭熔断（状态换线与单跳降级仍生效） |
| `GATEWAY_HEALTH_MAX_COOLDOWN` | `600` | 指数退避冷却上限秒数，不会小于初始冷却 |

`GET /gateway` 的 `auto_correct` 字段返回当前生效的开关、阈值、冷却、降级与自动重试状态码 `[407, 502, 503, 504]`。

### 边界

- 自动纠错只在尚未向客户端开始写响应时换线；HTTPS CONNECT 一旦返回 `200 Connection Established`，隧道内目标站响应慢/断流无法透明重试（客户端可使用 `X-ProxyPool-Timeout` 或 MCP `fetch_url` 的总时限保护）。
- 响应已经开始发送后不会重试；客户端主动断开导致的错误不会记为代理失败。
- 多级链失败时健康计数记在最后一跳（出口）；第一跳失败也可能使出口被计一次失败，这是保守启发式，成功后会立即恢复。

## 不使用本机地址上游（`GATEWAY_ALLOW_LOCAL_UPSTREAM`）

`GATEWAY_ALLOW_LOCAL_UPSTREAM` 默认 `False`。网关选路（单跳、多级链每一级、熔断后的单跳降级）都会过滤以下本机/回环地址，**宁可返回无可用代理（HTTP 502）也不回退使用本机地址**：

- IPv4 `127.0.0.0/8`、IPv6 `::1`、IPv4-mapped `::ffff:127.0.0.0/104`；
- 未指定地址 `0.0.0.0` / `::`；
- 主机名 `localhost`、`*.localhost`（不做 DNS 解析）。

机场节点（sing-box 本地入口）正是 `127.0.0.1:21001~21020`，因此即使机场节点在池中或 `GATEWAY_CHAIN_PREFER_AIRPORT=true`，网关也不会选用它们；`selectProxy` 会向 `ProxyHandler.get` 传 `exclude_local=True` 过滤，并在返回后再次校验，杜绝本机地址进入单跳或多级链。

如需重新允许机场节点作为网关上游，显式设置：

```dotenv
GATEWAY_ALLOW_LOCAL_UPSTREAM=true
```

并重启服务。`GET /gateway` 的 `allow_local_upstream` 字段显示当前是否放行。注意：此策略只作用于网关选路，不修改 Redis 中已有代理；本机默认配置已关闭机场节点同步（`AIRPORT_ENABLED=False`，运行时无机场覆盖）且池中无 `127.0.0.1` 条目。

## 单次请求总时限（防止长时间挂起）

客户端可在代理请求中附带内部请求头 `X-ProxyPool-Timeout: <秒>`（范围 0.2~300）为该次请求设置总时限；它**仅由网关读取**，转发前被移除，不会泄露给上游代理或目标站。MCP `fetch_url` 会自动附带该头（值为 `timeout - 0.5s`）。

- **分摊单次尝试超时**：带总时限时，等待上游响应头/握手的单次超时 = `min(GATEWAY_HEADER_TIMEOUT, 总时限 × 0.9 / GATEWAY_RETRY)`，且不超过剩余总时间；连接超时（`GATEWAY_CONNECT_TIMEOUT`）也不超过剩余时间。因此一个沉默的死代理不会吃掉全部预算，仍能给后续重试机会。
- **超时响应**：到达总时限且尚未向客户端写出响应时，网关返回 `504 Gateway Timeout`，并带响应头 `X-ProxyPool-Error: gateway-timeout`，同时记入网关指标（`status=504`、`success=false`）。若已开始返回响应（例如 CONNECT 隧道已建立），网关会直接关闭连接。
- **普通客户端**：不加该请求头时保持原有行为，仅受 `GATEWAY_CONNECT_TIMEOUT` / `GATEWAY_HEADER_TIMEOUT` 与重试次数控制。

## 限制

- 上游支持 HTTP/HTTPS/SOCKS4/SOCKS5 代理，客户端始终把网关当作 HTTP 代理使用。
- 普通 HTTP 请求使用独立上游连接，HTTPS 通过 CONNECT 隧道转发。
- 不支持 WebSocket 等需要长期保持的上层协议。
- 网关不会修改代理池内容；代理的采集和验证仍由 `schedule` 进程负责。

## Docker

容器默认同时启动 API（`5010`）和网关（`5011`）：

```console
docker run \
  --env DB_CONN=redis://:password@ip:port/0 \
  --env GATEWAY_STRATEGY=weighted \
  --env GATEWAY_AUTH=user:password \
  -p 5010:5010 -p 5011:5011 \
  jhao104/proxy_pool:latest
```
