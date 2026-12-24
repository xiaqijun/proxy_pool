# 机场节点与多级代理

项目支持把**机场（付费代理订阅）节点**接入代理池作为稳定出口，同时保留 HTTPS/SOCKS5 免费代理源；两者可共同入池，并在网关中组合成**多级代理链**，从而：

- 隐藏运行代理池机器的真实 IP（机场节点作为第一级出口）；
- 每个请求经过 2~N 级代理，目标站只能看到最后一级代理的 IP；
- 机场节点保证稳定性，免费 HTTPS/SOCKS5 代理降低对单一机场的依赖。

## 工作原理

```text
                        ┌─────────────────────────────┐
客户端 ──> 网关(5011) ──> │ 第1级：机场节点A(sing-box 本地 socks5) │
                        │ 第2级：免费 HTTPS/SOCKS5 代理（可选）   │
                        └─────────────────────────────┘ ──> 目标站
```

1. `schedule` 进程读取机场订阅，把节点转换成 sing-box 配置并启动 sing-box；
2. 每个节点在 `127.0.0.1:21001+` 上暴露一个本地 SOCKS/mixed 入口；
3. 这些本地入口作为 `socks5` 代理写入代理池，来源标记为 `airport/<节点名>`；
4. 网关启用多级代理后，优先把机场节点作为第一级，后续级数从池中（含免费代理）选择。

> **注意（本机地址策略）**：自 `GATEWAY_ALLOW_LOCAL_UPSTREAM`（默认 `False`）起，网关默认不会把 `127.0.0.1:210xx` 这样的本机 sing-box 入口当作上游代理，即使机场节点已入池也会被过滤；仅当显式设置 `GATEWAY_ALLOW_LOCAL_UPSTREAM=true` 并重启后才允许机场节点参与网关单跳/多级链。默认配置不启用机场节点。

采集、校验、存储、API 与多级转发均复用已有的代理链路，机场节点对上层来说就是普通的 socks5 代理。

## 安装 sing-box

机场节点的协议（Shadowsocks / VMess / VLESS / Trojan / Hysteria2 等）由 [sing-box](https://sing-box.sagernet.org/) 负责转换成本地 SOCKS 代理。项目提供一键安装：

```console
python proxyPool.py airport --install
```

默认从 GitHub 下载（自动尝试 `github.com`、`gh-proxy.com`、`ghproxy.net` 镜像），解压到 `tools/sing-box/`。也可以自行安装后通过 `AIRPORT_SINGBOX_PATH` 指定路径。

> `tools/` 目录已在 `.gitignore` 中忽略，二进制不会提交到仓库。

## 配置订阅

在 `setting.py` 中配置机场订阅（也可以用环境变量）：

```python
AIRPORT_ENABLED = True

# 机场订阅地址，支持 sing-box JSON / Clash YAML / base64 节点列表 / 分享链接列表
AIRPORT_SUBSCRIPTION_URL = "https://your-airport.example/api/v1/client/subscribe?token=xxx"

# 订阅地址为空时读取本地文件；抓取到的订阅也会缓存到这里
AIRPORT_SUBSCRIPTION_FILE = "data/airport/subscription.txt"

# sing-box 路径，留空自动查找 tools/sing-box/ 或 PATH
AIRPORT_SINGBOX_PATH = ""

# 单个节点本地监听端口起始值，节点数为 N 时占用 [BASE_PORT, BASE_PORT+N)
AIRPORT_BASE_PORT = 21001

# 最多启用的节点数
AIRPORT_MAX_NODES = 20

# 订阅缓存有效期（小时）
AIRPORT_REFRESH_HOURS = 12
```

启动调度器后，每一轮采集都会检查 sing-box 是否运行、订阅是否过期，并把机场节点加入代理池：

```console
# 查看配置 / 安装状态
python proxyPool.py airport

# 强制刷新订阅并启动 sing-box 校验节点端口（命令退出后会停止 sing-box）
python proxyPool.py airport --check

# 只刷新订阅缓存并输出节点列表
python proxyPool.py airport --sync
```

调度器正常运行时 `sing-box` 由调度器进程保持，不需要额外常驻进程。

## 多级代理（网关）

在 `setting.py` 中开启网关多级代理：

```python
# 客户端 -> 代理1 -> 代理2 -> ... -> 目标
GATEWAY_CHAIN_ENABLED = True

# 最多经过几级代理（1 等价于原来的单级代理）
GATEWAY_CHAIN_MAX = 2

# 在 2~GATEWAY_CHAIN_MAX 之间随机取级数，增加匿名性
GATEWAY_CHAIN_RANDOM = True

# 第一级优先使用机场节点
GATEWAY_CHAIN_PREFER_AIRPORT = True

# 转发时剥离的请求头，避免目标站识别真实客户端
GATEWAY_STRIP_HEADERS = [
    "X-Forwarded-For", "X-Real-IP", "X-Client-IP", "Client-IP",
    "True-Client-IP", "CF-Connecting-IP", "Forwarded", "Via",
    "X-Originating-IP", "X-Remote-IP", "X-Remote-Addr",
]
```

开启后，客户端仍然只需要把网关当普通 HTTP 代理使用，多级链路对客户端透明：

```console
# 请求会经过「机场节点 -> 免费代理」两级链路
curl -x http://127.0.0.1:5011 https://httpbin.org/ip

# 普通 HTTP 请求同样走多级链路（支持 WAF 命中后换链重试）
curl -x http://127.0.0.1:5011 http://httpbin.org/ip
```

级数、链路选择与失败重试：

- 每个请求独立选择链路，失败（连接失败 / WAF 拦截）会自动换一条链重试，最多 `GATEWAY_RETRY` 次；
- 链中每一级都会加入排除列表，同一条链不会重复使用同一个代理；
- 机场节点不可用时自动回退到池中免费 HTTPS/SOCKS5 代理，不会导致网关不可用；
- 逐级切换：可通过 `GATEWAY_CHAIN_HOP_STRATEGIES` / `GATEWAY_CHAIN_HOP_SOURCES` 为每一级单独指定策略和来源（例如第1级机场节点轮询、第2级随机），详见 [配置参考](configuration.md)；
- 日志与监控中的上游记为 `代理1 > 代理2` 形式，便于排查。

## API 使用机场节点

机场节点入库后，可以通过 `source` 参数只取机场节点（来源子串匹配）：

```console
# 只从机场节点中挑一个（socks5）
curl "http://127.0.0.1:5010/get/?source=airport&format=text"

# 只列出来源为机场的代理
curl "http://127.0.0.1:5010/all/?source=airport"
```

## 匿名性说明

- 机场节点入池后，代理池自己访问验证目标时也不再暴露本机 IP；
- 多级链路让目标站只能看到最后一级节点，链路中任何一级都不知道完整链路；
- 请求头剥离可以避免 `X-Forwarded-For`、`Via` 等头部泄漏客户端信息；
- 但请注意：机场节点由第三方运营，**不能保证绝对匿名**，不要用于违法用途；HTTPS 内容在最后一级节点处解密可见（CONNECT 隧道对节点可见 SNI）。

## 常见问题

**sing-box 启动失败？** 运行 `python proxyPool.py airport --check` 查看订阅解析与端口探测结果，日志在 `data/airport/sing-box.log`。

**订阅解析出 0 个节点？** 确认订阅格式：支持 sing-box JSON、Clash YAML、base64 节点列表与直接分享链接；可以在 `--sync` 输出的节点列表中确认解析结果。

**网关多级代理导致部分请求变慢/失败？** 某个机场节点不可用时会拖慢请求，可降低 `GATEWAY_CHAIN_MAX`、关闭 `GATEWAY_CHAIN_RANDOM`，或调整 `GATEWAY_RETRY` / `GATEWAY_CONNECT_TIMEOUT`。

**想只用单级机场节点？** 设置 `GATEWAY_CHAIN_ENABLED = False`（或 `GATEWAY_CHAIN_MAX = 1`）即可；也可以直接用 `?source=airport` 从 API 取节点自身使用。

## Docker 部署

sing-box 二进制默认不随仓库提交（`tools/` 在 `.gitignore` 中）。容器化部署时有两种方式：

1. **构建镜像前安装**：在项目目录执行 `python proxyPool.py airport --install`，再 `docker compose -f docker-compose.prod.yml up -d --build`，`tools/sing-box/` 会随构建上下文打进镜像（调度器容器的 `/app/tools/sing-box/sing-box`）。
2. **挂载二进制**：自行准备 sing-box，挂载到容器内并设置 `AIRPORT_SINGBOX_PATH` 指向该路径。

`data/` 目录已作为共享卷挂载，订阅缓存与 sing-box 配置（`/app/data/airport/`）会在容器间共享；`AIRPORT_ENABLED` 等配置可直接写在 `.env` 中，`docker-compose.prod.yml` 已透传。
