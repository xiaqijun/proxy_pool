
ProxyPool 爬虫代理IP池
=======
[![Tests](https://github.com/jhao104/proxy_pool/actions/workflows/test.yml/badge.svg)](https://github.com/jhao104/proxy_pool/actions/workflows/test.yml)
[![codecov](https://codecov.io/gh/jhao104/proxy_pool/graph/badge.svg?token=8WHGkrQA6E)](https://codecov.io/gh/jhao104/proxy_pool)
[![](https://img.shields.io/badge/Powered%20by-@j_hao104-green.svg)](http://www.spiderpy.cn/blog/)
[![Packagist](https://img.shields.io/packagist/l/doctrine/orm.svg)](https://github.com/jhao104/proxy_pool/blob/master/LICENSE)
[![GitHub contributors](https://img.shields.io/github/contributors/jhao104/proxy_pool.svg)](https://github.com/jhao104/proxy_pool/graphs/contributors)
[![](https://img.shields.io/badge/language-Python-green.svg)](https://github.com/jhao104/proxy_pool)

    ______                        ______             _
    | ___ \_                      | ___ \           | |
    | |_/ / \__ __   __  _ __   _ | |_/ /___   ___  | |
    |  __/|  _// _ \ \ \/ /| | | ||  __// _ \ / _ \ | |
    | |   | | | (_) | >  < \ |_| || |  | (_) | (_) || |___
    \_|   |_|  \___/ /_/\_\ \__  |\_|   \___/ \___/ \_____\
                           __ / /
                          /___ /

### ProxyPool

基于机场订阅节点的代理IP池项目：定时同步机场节点（由 sing-box 转换成本地 socks5 出口），同时采集 **HTTPS / SOCKS5** 免费代理源作为补充，自动验证入库并持续校验保证可用性。提供策略化 API、稳定代理网关和 CLI 三种使用方式，支持随机、轮询、加权三种代理更换方式；网关内置 WAF 检测，命中后自动切换上游，并支持**多级代理链**（客户端 -> 机场节点A -> 代理B -> 目标）与匿名化请求头剥离。代理支持 HTTP/HTTPS/SOCKS4/SOCKS5 协议（SOCKS 校验依赖 PySocks，已包含在 `requirements.txt` 中）。纯 HTTP 免费代理源已移除。

* 文档: [document](https://jhao104.github.io/proxy_pool/)

* 支持版本: 
[![](https://img.shields.io/badge/Python-3.8-blue.svg)](https://docs.python.org/3.8/)
[![](https://img.shields.io/badge/Python-3.9-blue.svg)](https://docs.python.org/3.9/)
[![](https://img.shields.io/badge/Python-3.10-blue.svg)](https://docs.python.org/3.10/)
[![](https://img.shields.io/badge/Python-3.11-blue.svg)](https://docs.python.org/3.11/)

* 测试地址: http://demo.spiderpy.cn (勿压谢谢)

* 付费代理推荐: [亮数据 Bright Data](https://get.brightdata.com/github_jh)（前身 Luminati）.全球代理与网络抓取行业头部领导者。覆盖 195+ 国家的 1.5亿+ 真人住宅IP，亲测成功率极高，轻松突破反爬封锁。需要高质量代理IP的可以注册后联系中文客服。[申请免费试用](https://get.brightdata.com/github_jh) (PS:用不明白的同学可以参考这个[使用教程](https://www.cnblogs.com/jhao/p/15611785.html))。

&emsp;&emsp; 想自建爬虫？接入 [Bright Data MCP Server](https://get.brightdata.com/cd3yy5)，让 Claude、Cursor、Windsurf 等 AI 助手直接实时抓取网页——自动破解验证码、绕过地区限制。[Scraper Studio](https://get.brightdata.com/cd3yy5) 支持 AI 一键生成或 JS 代码定制，全托管基础设施运行，无需自购代理、无需搭服务器，分钟级上线。所有产品底层均由同一套顶级代理网络驱动。

&emsp;&emsp; API 产品现享7折 + 免费试用额度，注册后可联系中文客服快速上手。(用不明白的同学可参考使用教程，或注册后直接使用互动 AI 智能助手)
👉 [https://get.brightdata.com/cd3yy5](https://get.brightdata.com/cd3yy5)


### 运行项目

##### 下载代码:

* git clone

```bash
git clone https://github.com/jhao104/proxy_pool.git
```

* releases

```bash
https://github.com/jhao104/proxy_pool/releases 下载对应zip文件
```

##### 安装依赖:

```bash
pip install -r requirements.txt
```

##### 更新配置:


```python
# setting.py 为项目配置文件

# 配置API服务

HOST = "0.0.0.0"               # IP
PORT = 5010                    # 监听端口


# 配置数据库

DB_CONN = 'redis://:pwd@127.0.0.1:8888/0'


# 配置代理源（可选，默认只启用 HTTPS/SOCKS5 源）
# 自动扫描 fetcher/sources/ 目录下所有 enabled=True 的代理源
# 如需禁用某些代理源，在黑名单中添加其类名即可
# PROXY_FETCHER_EXCLUDE = ["ProxiFlyHttpsFetcher"]

# 配置代理更换方式（可选）
# random: 随机 / round_robin: 轮询 / weighted: 按成功率加权
PROXY_STRATEGY = "random"

# 配置稳定代理网关（可选）
GATEWAY_HOST = "0.0.0.0"
GATEWAY_PORT = 5011
GATEWAY_STRATEGY = "random"
GATEWAY_AUTH = ""          # 如 "user:password"，留空表示不认证

# WAF 检测（网关转发 HTTP 响应时生效）
WAF_DETECT_ENABLED = True
WAF_SCORE_THRESHOLD = 2
WAF_CUSTOM_HEADERS = []    # 如 ["x-my-waf: blocked"]
WAF_CUSTOM_KEYWORDS = []   # 如 ["custom block page"]
WAF_CUSTOM_STATUS = []     # 如 [418]

# 机场节点（可选，先执行 python proxyPool.py airport --install）
AIRPORT_ENABLED = False
AIRPORT_SUBSCRIPTION_URL = ""     # 机场订阅地址，也支持本地订阅文件
AIRPORT_BASE_PORT = 21001         # 节点本地 socks5 端口起始值

# 网关多级代理（可选，提高匿名性；客户端 -> 代理1 -> 代理2 -> 目标）
GATEWAY_CHAIN_ENABLED = False
GATEWAY_CHAIN_MAX = 2
GATEWAY_CHAIN_RANDOM = True
GATEWAY_CHAIN_PREFER_AIRPORT = True

# 监控工作台
MONITOR_ENABLED = True
MONITOR_DB_PATH = "data/monitor.db"
MONITOR_AUTH_USER = "admin"
MONITOR_AUTH_PASSWORD = "change-me"   # 请务必修改
MONITOR_RETENTION_DAYS = 7
MONITOR_REFRESH_SECONDS = 5   # SSE 断线时的回退轮询间隔
```

#### 启动项目:

```bash
# 如果已经具备运行条件, 可用通过proxyPool.py启动。
# 程序分为: schedule 调度程序、server Api服务 和 gateway 稳定代理网关

# 启动调度程序
python proxyPool.py schedule

# 启动webApi服务
python proxyPool.py server

# 启动稳定代理网关（可选，客户端直接把网关当代理用）
python proxyPool.py gateway

# 或者在一个进程内同时启动 API 和网关
python proxyPool.py all

# 机场节点管理（安装 sing-box / 刷新订阅 / 校验节点）
python proxyPool.py airport --install
python proxyPool.py airport --check

```

### Docker Image

```bash
docker pull jhao104/proxy_pool

docker run \
  --env DB_CONN=redis://:password@ip:port/0 \
  --env MONITOR_AUTH_PASSWORD=your-strong-password \
  -v $(pwd)/data:/app/data \
  -p 5010:5010 -p 5011:5011 \
  jhao104/proxy_pool:latest
```
### docker-compose

项目目录下运行: 
``` bash
docker-compose up -d
```

生产环境推荐使用独立服务编排（API、调度器、网关、Redis 分离）：

```bash
cp .env.example .env
# 修改 Redis、工作台、网关密码
docker compose -f docker-compose.prod.yml up -d --build
```

详见 [托管部署](docs/deployment.md)。

> Vercel / Netlify / Cloudflare Pages 等纯静态或 Serverless 平台无法运行调度器、网关、Redis 和长期 SSE，不能部署完整项目。共享虚拟主机同样不支持。

### 使用

* Api

启动web服务后, 默认配置下会开启 http://127.0.0.1:5010 的api接口服务:

| api | method | Description | params|
| ----| ---- | ---- | ----|
| / | GET | api介绍 | None |
| /get | GET | 按策略获取一个代理 | 可选：`?type=https`、`?strategy=random / round_robin / weighted`、`?protocol=http / https / socks4 / socks5`、`?source=airport`、`?format=text` |
| /pop | GET | 获取并删除一个代理| 可选参数: `?type=https` 过滤支持https的代理|
| /all | GET | 获取所有代理 |可选参数: `?type=https` 过滤支持https的代理、`?protocol=` 过滤代理协议、`?source=` 过滤代理来源（如机场节点）|
| /count | GET | 查看代理数量 |None|
| /delete | GET | 删除代理  |`?proxy=host:ip`|
| /strategies | GET | 查看支持的更换方式 |None|
| /gateway | GET | 查看网关配置 |None|


* 更换方式

| 策略 | 说明 |
| ---- | ---- |
| `random` | 每次请求随机选择一个代理，默认方式 |
| `round_robin` | 按代理地址稳定排序后顺序轮询 |
| `weighted` | 按历史校验成功率加权随机，质量越高的代理越容易被选中 |

```bash
# 随机
curl "http://127.0.0.1:5010/get/"
# 轮询
curl "http://127.0.0.1:5010/get/?strategy=round_robin"
# 加权随机，只要地址文本
curl "http://127.0.0.1:5010/get/?strategy=weighted&format=text"
```

* 代理协议

代理池支持 `http`、`https`、`socks4`、`socks5` 四种上游代理协议。`/get`、`/all` 返回的代理 JSON 中 `protocol` 字段标明协议类型，并可通过 `?protocol=` 过滤：

```bash
# 只获取 SOCKS5 代理
curl "http://127.0.0.1:5010/get/?protocol=socks5"
# 只获取 HTTP 代理
curl "http://127.0.0.1:5010/all/?protocol=http"
# 协议统计
curl "http://127.0.0.1:5010/count/"
```

使用 SOCKS 代理时需要 PySocks（`requirements.txt` 已包含），代理地址使用 `socks5h://host:port`（远端 DNS）或 `socks4a://host:port`：

```python
proxies = {
    "http": "socks5h://1.2.3.4:1080",
    "https": "socks5h://1.2.3.4:1080",
}
```

* 稳定代理网关

网关提供一个固定的代理地址，客户端只要配置一次，后续由网关自动更换上游代理；支持普通 HTTP 请求和 HTTPS CONNECT 隧道，上游代理支持 HTTP/HTTPS/SOCKS4/SOCKS5（SOCKS5 用户名密码认证同样支持）。

```bash
# 启动网关，默认监听 0.0.0.0:5011
python proxyPool.py gateway

# HTTP 请求
curl -x http://127.0.0.1:5011 http://httpbin.org/ip

# HTTPS 请求（CONNECT 隧道）
curl -x http://127.0.0.1:5011 https://httpbin.org/ip
```

网关默认使用 `GATEWAY_STRATEGY` 指定的策略。还可以用“策略名:密码”作为代理认证信息，在同一个网关地址上临时切换更换方式；未开启认证时密码可任意填写：

```bash
# GATEWAY_AUTH = "user:password"
curl -x http://round_robin:password@127.0.0.1:5011 http://httpbin.org/ip
curl -x http://weighted:password@127.0.0.1:5011 http://httpbin.org/ip
```

* WAF 自动检测

网关会对普通 HTTP 响应做 WAF 指纹检测。命中 Cloudflare、Akamai、AWS WAF、Imperva、Sucuri、F5、ModSecurity、阿里云、腾讯云、百度云加速、安全狗等常见 WAF 后，会自动换下一个代理重试：

```bash
# 无需额外参数，命中 WAF 后自动切换上游代理
curl -x http://127.0.0.1:5011 http://example.com/
```

如果所有代理都被 WAF 拦截，网关会把最后一次 WAF 响应返回给客户端，并附加：

- `X-ProxyPool-WAF`：命中的 WAF 类型，例如 `cloudflare`
- `X-ProxyPool-WAF-Score`：命中分数

可通过 `WAF_CUSTOM_HEADERS`、`WAF_CUSTOM_KEYWORDS`、`WAF_CUSTOM_STATUS` 增加自定义规则，或通过 `WAF_DETECT_ENABLED = False` 关闭检测。

> HTTPS 使用 CONNECT 隧道，内容已加密，网关无法检测目标站 WAF；WAF 检测仅对普通 HTTP 转发生效。chunked、超大请求体或带 `Expect: 100-continue` 的请求只流式转发，不做 WAF 重试。

> 网关上游支持 HTTP/HTTPS/SOCKS4/SOCKS5 代理，客户端始终把网关当作 HTTP 代理使用；每个请求使用独立的上游连接，不支持 WebSocket 等长连接协议。

* 机场节点与多级代理

机场节点可作为稳定的第一级出口；网关也可以把机场节点与采集到的 HTTPS/SOCKS5 免费代理混合串成多级代理链：

```bash
# 1. 安装 sing-box（默认下载到 tools/sing-box/，不入库）
python proxyPool.py airport --install

# 2. setting.py 配置订阅
AIRPORT_ENABLED = True
AIRPORT_SUBSCRIPTION_URL = "https://your-airport.example/subscribe?token=xxx"

# 3. 校验订阅与节点（启动 sing-box 探测本地端口后退出）
python proxyPool.py airport --check

# 4. 开启网关多级代理（客户端 -> 机场节点/免费代理 -> 免费代理 -> 目标）
GATEWAY_CHAIN_ENABLED = True
GATEWAY_CHAIN_MAX = 2
GATEWAY_CHAIN_PREFER_AIRPORT = True

# 逐级切换：每一级可单独指定策略/来源（第1级机场轮询，第2级随机）
GATEWAY_CHAIN_HOP_STRATEGIES = ["round_robin", "random"]
GATEWAY_CHAIN_HOP_SOURCES = ["airport", ""]
```

原理：sing-box 把订阅节点转换成本地 socks5 入口（`127.0.0.1:21001+`）入池（source=`airport/节点名`），网关按策略把「机场节点 + HTTPS/SOCKS5 免费代理」串成多级链路，目标站只能看到最后一级代理；转发时自动剥离 `X-Forwarded-For`、`Via` 等匿名化相关请求头。详见 [机场节点与多级代理](docs/airport.md)。

* 监控工作台

启动 `server` 后访问：

```text
http://127.0.0.1:5010/dashboard/
```

工作台包含：

- 代理池概览与趋势：总数、HTTP/HTTPS、健康度、来源/地区分布
- 代理列表：搜索、协议/来源/状态筛选、排序、分页、删除
- 网关与 WAF 统计：请求量、成功率、延迟、WAF 类型分布、最近事件
- 策略与配置：查看配置，在线切换 `random` / `round_robin` / `weighted`
- SSE 实时推送：网关指标 1 秒、WAF 2 秒、代理池 3 秒、趋势 10 秒；断线自动重连，失败回退轮询

默认登录账号为 `admin`，密码为 `change-me`，请通过 `MONITOR_AUTH_PASSWORD` 修改。指标存储在 `data/monitor.db`（SQLite），多进程共享，默认保留 7 天。

> 工作台前端位于 `dashboard/`，构建产物在 `monitor/static/`。修改前端后执行 `cd dashboard && npm install && npm run build`。


* 爬虫使用

　　如果要在爬虫代码中使用的话， 可以将此api封装成函数直接使用，例如：

```python
import requests

def get_proxy():
    return requests.get("http://127.0.0.1:5010/get/").json()

def delete_proxy(proxy):
    requests.get("http://127.0.0.1:5010/delete/?proxy={}".format(proxy))

# your spider code

def getHtml():
    # ....
    retry_count = 5
    proxy = get_proxy().get("proxy")
    while retry_count > 0:
        try:
            html = requests.get('http://www.example.com', proxies={"http": "http://{}".format(proxy)})
            # 使用代理访问
            return html
        except Exception:
            retry_count -= 1
    # 删除代理池中代理
    delete_proxy(proxy)
    return None
```

### 扩展代理

　　代理池默认只保留 **HTTPS / SOCKS5** 免费代理源，纯 HTTP 源已移除。仍可通过插件方式扩展代理源：

* 1、在 `fetcher/sources/` 目录下新建 `.py` 文件，继承 `BaseFetcher` 基类，声明 `name`/`url`/`enabled`/`protocol` 属性（`protocol` 取 `http`/`https`/`socks4`/`socks5`），实现 `fetch()` 方法以生成器(yield)形式返回 `host:port` 字符串，或 `(host:port, protocol)` 二元组（同一源混合协议时使用），例如：

```python
from fetcher.baseFetcher import BaseFetcher
from util.webRequest import WebRequest

class MySocks5Fetcher(BaseFetcher):
    """我的 SOCKS5 代理源"""

    name = "mysocks5"
    url = "https://www.example.com/"
    enabled = True
    protocol = "socks5"

    def fetch(self):
        r = WebRequest().get("https://www.example.com/api/socks5")
        for item in r.text.splitlines():
            yield item.strip()
```

* 2、添加好后，`schedule` 进程下次抓取时会自动扫描 `fetcher/sources/` 目录并启用新代理源，无需修改配置。

　　可用 `python proxyPool.py fetcher` 命令查看当前启用的代理源及其协议。

　　如需临时禁用某个代理源，在 [setting.py](setting.py) 的 `PROXY_FETCHER_EXCLUDE` 黑名单中添加其类名（如 `"MySocks5Fetcher"`）即可。

### 免费代理源

　　为避免纯 HTTP 代理质量与匿名性问题，当前仅保留 HTTPS / SOCKS5 相关的免费代理源（排名不分先后）：

  | 代理名称 | 协议 | 地址 | 代码 |
  |------|------|------|------|
  | Proxifly | SOCKS5 | [地址](https://proxifly.dev) | [`proxifly.py`](/fetcher/sources/proxifly.py) |
  | ProxiflyHTTPS | HTTPS | [地址](https://proxifly.dev) | [`proxiflyhttps.py`](/fetcher/sources/proxiflyhttps.py) |
  | Proxyspace | HTTPS / SOCKS5 | [地址](https://proxyspace.pro) | [`proxyspace.py`](/fetcher/sources/proxyspace.py) |
  | Geonode | SOCKS5 | [地址](https://geonode.com) | [`geonode.py`](/fetcher/sources/geonode.py) |
  | FreeProxyWorld | HTTPS | [地址](https://www.freeproxy.world) | [`freeproxyworld.py`](/fetcher/sources/freeproxyworld.py) |
  | ProxyDB | HTTPS | [地址](https://proxydb.net) | [`proxydb.py`](/fetcher/sources/proxydb.py) |
  | Spys.me | HTTPS | [地址](https://spys.me) | [`spys.py`](/fetcher/sources/spys.py) |
  | hideip.me | SOCKS5 | [地址](https://github.com/zloi-user/hideip.me) | [`zloi.py`](/fetcher/sources/zloi.py) |

  说明：HTTPS 源采集的是「支持 HTTPS(SSL) 的代理」，按 `http` 协议入库并由校验器标记 HTTPS 可用性；ProxiflyHTTPS 采集的是 TLS 加密代理（`protocol=https`）。

### 问题反馈

　　任何问题欢迎在[Issues](https://github.com/jhao104/proxy_pool/issues) 中反馈，同时也可以到我的[博客](http://www.spiderpy.cn/blog/message)中留言。

　　你的反馈会让此项目变得更加完美。

### 贡献代码

　　本项目仅作为基本的通用的代理池架构，不接收特有功能(当然,不限于特别好的idea)。

　　本项目依然不够完善，如果发现bug或有新的功能添加，请在[Issues](https://github.com/jhao104/proxy_pool/issues)中提交bug(或新功能)描述，我会尽力改进，使她更加完美。

　　这里感谢以下contributor的无私奉献：

　　[@kangnwh](https://github.com/kangnwh) | [@bobobo80](https://github.com/bobobo80) | [@halleywj](https://github.com/halleywj) | [@newlyedward](https://github.com/newlyedward) | [@wang-ye](https://github.com/wang-ye) | [@gladmo](https://github.com/gladmo) | [@bernieyangmh](https://github.com/bernieyangmh) | [@PythonYXY](https://github.com/PythonYXY) | [@zuijiawoniu](https://github.com/zuijiawoniu) | [@netAir](https://github.com/netAir) | [@scil](https://github.com/scil) | [@tangrela](https://github.com/tangrela) | [@highroom](https://github.com/highroom) | [@luocaodan](https://github.com/luocaodan) | [@vc5](https://github.com/vc5) | [@1again](https://github.com/1again) | [@obaiyan](https://github.com/obaiyan) | [@zsbh](https://github.com/zsbh) | [@jiannanya](https://github.com/jiannanya) | [@Jerry12228](https://github.com/Jerry12228) | [@zeyudada](https://github.com/zeyudada)


### Release Notes

   [changelog](https://jhao104.github.io/proxy_pool/changelog/)

<a href="https://hellogithub.com/repository/92a066e658d147cc8bd8397a1cb88183" target="_blank"><img src="https://api.hellogithub.com/v1/widgets/recommend.svg?rid=92a066e658d147cc8bd8397a1cb88183&claim_uid=DR60NequsjP54Lc" alt="Featured｜HelloGitHub" style="width: 250px; height: 54px;" width="250" height="54" /></a>
