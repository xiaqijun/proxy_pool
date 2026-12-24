# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     setting.py
   Description :   配置文件
   Author :        JHao
   date：          2019/2/15
-------------------------------------------------
   Change Activity:
                   2019/2/15:
-------------------------------------------------
"""

BANNER = r"""
****************************************************************
*** ______  ********************* ______ *********** _  ********
*** | ___ \_ ******************** | ___ \ ********* | | ********
*** | |_/ / \__ __   __  _ __   _ | |_/ /___ * ___  | | ********
*** |  __/|  _// _ \ \ \/ /| | | ||  __// _ \ / _ \ | | ********
*** | |   | | | (_) | >  < \ |_| || |  | (_) | (_) || |___  ****
*** \_|   |_|  \___/ /_/\_\ \__  |\_|   \___/ \___/ \_____/ ****
****                       __ / /                          *****
************************* /___ / *******************************
*************************       ********************************
****************************************************************
"""

VERSION = "2.6.0"

# ############### server config ###############
HOST = "0.0.0.0"

PORT = 5010

# ############### database config ###################
# db connection uri
# example:
#      Redis: redis://:password@ip:port/db
#      Ssdb:  ssdb://:password@ip:port
DB_CONN = 'redis://:pwdstring@127.0.0.1:6379/0'

# proxy table name
TABLE_NAME = 'use_proxy'


# ############### proxy fetch config ###############
# 自动扫描 fetcher/sources/ 目录，加载所有 enabled=True 的 fetcher
# 代理池同时接入机场节点（见下方 AIRPORT_* 配置）；免费源只保留 HTTPS/SOCKS5 源
# 如需临时禁用某个 fetcher，在下方黑名单中添加其类名（不改源文件）
PROXY_FETCHER_EXCLUDE = []

# ############# proxy validator #################
# 代理验证目标网站
# httpbin.org 的 HTTP(80) 端口在部分网络/机场节点上不稳定，改用稳定可达的地址
HTTP_URL = "http://www.baidu.com"

HTTPS_URL = "https://www.qq.com"

# 代理验证时超时时间
VERIFY_TIMEOUT = 10

# 近PROXY_CHECK_COUNT次校验中允许的最大失败次数,超过则剔除代理
MAX_FAIL_COUNT = 0

# 近PROXY_CHECK_COUNT次校验中允许的最大失败率,超过则剔除代理
# MAX_FAIL_RATE = 0.1

# proxyCheck时代理数量少于POOL_SIZE_MIN触发抓取
POOL_SIZE_MIN = 20

# ############# proxy attributes #################
# 是否启用代理地域属性
PROXY_REGION = True

# 地区解析 API 模板（{ip} 为代理出口 IP 占位符）。
# 默认 ipwho.is（HTTPS，返回 countryCode）；也可改为 http://ip-api.com/json/{ip}?fields=status,countryCode
# 注意：旧地址 https://api.ip.sb/geoip/{ip} 在本网络下响应偏慢，2 秒超时会批量失败
REGION_API_URL = "https://ipwho.is/{ip}"

# 单次地区解析超时（秒）
REGION_LOOKUP_TIMEOUT = 3

# 连续失败 3 次后暂停地区解析的冷却时间（秒）；期间直接跳过地区查询，不拖慢校验、不刷超时日志
REGION_LOOKUP_COOLDOWN = 300

# ############# proxy strategy config #################
# 默认代理更换方式，可选：random / round_robin / weighted
# random:       随机选择
# round_robin:  轮询选择
# weighted:     按校验成功率加权随机
PROXY_STRATEGY = "random"

# ############# gateway config #################
# 稳定代理池网关：客户端把 GATEWAY_HOST:GATEWAY_PORT 当作 HTTP 代理使用，
# 网关会按策略自动选择/更换上游代理。
GATEWAY_ENABLED = True

GATEWAY_HOST = "0.0.0.0"

GATEWAY_PORT = 5011

# 网关默认代理更换方式，取值同 PROXY_STRATEGY
GATEWAY_STRATEGY = "random"

# 网关认证，格式 username:password；留空表示不认证
# 开启认证后，客户端也可用 <策略名>:<password> 作为认证信息临时选择策略，
# 例如 round_robin:password，便于同一个网关地址切换不同更换方式
GATEWAY_AUTH = ""

# 单个请求在选择上游代理失败时最多尝试的次数
GATEWAY_RETRY = 3

# 连接上游代理的超时时间（秒）
GATEWAY_CONNECT_TIMEOUT = 10

# 读取请求头/上游 CONNECT 响应的超时时间（秒）
GATEWAY_HEADER_TIMEOUT = 30

# 网关自动纠错：失败代理熔断剔除、上游网关错误状态自动换线、多级链失败后降级单跳
GATEWAY_AUTO_CORRECT = True

# 同一出口代理连续失败多少次后进入熔断冷却
GATEWAY_HEALTH_FAILURE_THRESHOLD = 2

# 首次熔断冷却时间（秒），冷却结束仍失败则翻倍
GATEWAY_HEALTH_COOLDOWN = 60

# 熔断冷却时间上限（秒）
GATEWAY_HEALTH_MAX_COOLDOWN = 600

# 是否允许网关把本机/回环地址（127.0.0.1、::1、localhost，如机场 sing-box 的本地入口）当作上游代理。
# 默认 False：所有本机地址都不会被选作代理，也不会参与多级链；宁可无代理可用也不回退到本机地址。
GATEWAY_ALLOW_LOCAL_UPSTREAM = False

# ############# gateway chain (multi-hop) config #################
# 多级代理：客户端 -> 机场节点/代理1 -> 代理2 -> ... -> 目标。
# 级数越多匿名性越强，但延迟和失败率也会上升。
GATEWAY_CHAIN_ENABLED = False

# 每请求最多经过的代理级数（1 表示等价于单级代理）
GATEWAY_CHAIN_MAX = 2

# 为 True 时在 2~GATEWAY_CHAIN_MAX 之间随机选择级数，进一步增加匿名性
GATEWAY_CHAIN_RANDOM = True

# 是否优先把机场节点作为第一级（隐藏本机真实出口）
GATEWAY_CHAIN_PREFER_AIRPORT = True

# 逐级切换：为每一级单独指定代理选择策略（按级序号，空/NULL 表示跟随请求策略）
# 例如 ["round_robin", "random"]：第1级轮询、第2级随机、后续级跟随请求策略
# 每级独立按策略切换代理，实现“逐级代理，每级都可切换”
GATEWAY_CHAIN_HOP_STRATEGIES = []

# 逐级切换：为每一级单独指定代理来源过滤（按级序号，空/NULL 表示不限制）
# 例如 ["airport", ""]：第1级只用机场节点、第2级不限制来源（含免费 HTTPS/SOCKS5 代理）
# 指定来源时优先取该来源，取不到自动回退池中任意代理
GATEWAY_CHAIN_HOP_SOURCES = []

# 转发时剥离的请求头（逗号分隔），用于降低被目标站识别真实客户端的风险
GATEWAY_STRIP_HEADERS = [
    "X-Forwarded-For",
    "X-Real-IP",
    "X-Client-IP",
    "Client-IP",
    "True-Client-IP",
    "CF-Connecting-IP",
    "Forwarded",
    "Via",
    "X-Originating-IP",
    "X-Remote-IP",
    "X-Remote-Addr",
]

# ############# airport (机场订阅节点) config #################
# 机场节点用于充当高匿名出口（通常作为多级代理的第一级）。
# 开启后需要提供订阅地址或本地订阅文件，并安装 sing-box（可用
# `python proxyPool.py airport --install` 自动下载）。
AIRPORT_ENABLED = False

# 机场订阅地址（http/https），支持 sing-box JSON、Clash YAML、
# base64 编码的节点列表以及换行分隔的分享链接
AIRPORT_SUBSCRIPTION_URL = ""

# 本地订阅文件；订阅地址为空时从这里读取，抓取到的订阅也会缓存到该路径
AIRPORT_SUBSCRIPTION_FILE = "data/airport/subscription.txt"

# sing-box 可执行文件路径；留空时自动查找 tools/sing-box/sing-box(.exe) 或 PATH
AIRPORT_SINGBOX_PATH = ""

# sing-box 版本（用于 airport --install 下载）
AIRPORT_SINGBOX_VERSION = "1.14.9"

# 生成的 sing-box 配置文件路径
AIRPORT_CONFIG_PATH = "data/airport/sing-box.json"

# 各节点本地监听端口从该端口开始顺序分配（仅监听 127.0.0.1）
AIRPORT_BASE_PORT = 21001

# 单次最多启用的节点数
AIRPORT_MAX_NODES = 20

# 订阅缓存有效期（小时），过期后采集时会自动重新下载
AIRPORT_REFRESH_HOURS = 12

# 启动 sing-box 并等待本地端口就绪的超时时间（秒）
AIRPORT_START_TIMEOUT = 15

# sing-box 日志路径
AIRPORT_LOG_PATH = "data/airport/sing-box.log"

# ############# WAF detect config #################
# 是否在网关转发 HTTP 响应时检测 WAF 拦截；命中后自动换下一个代理重试。
# 注意：HTTPS CONNECT 隧道内容已加密，网关无法检测目标站 WAF。
WAF_DETECT_ENABLED = True

# 指纹命中分数阈值。1=弱指纹也会命中，2=推荐，3=只命中强指纹
WAF_SCORE_THRESHOLD = 2

# 读取响应体前缀用于关键词检测的最大字节数和超时时间
WAF_BODY_PREFIX_SIZE = 32768

WAF_BODY_READ_TIMEOUT = 2

# 请求体小于该字节数时先缓存，WAF 命中后可换代理重放；
# 超过该值或使用 chunked/Expect 的请求只流式转发，不再做 WAF 重试
WAF_MAX_REPLAY_BODY = 1048576

# 自定义规则：
#   响应头：存在即命中；也可以写成 "header-name:value-substring"
#   关键词：响应体（大小写不敏感）包含即命中
#   状态码：命中后直接判定为 WAF
WAF_CUSTOM_HEADERS = []

WAF_CUSTOM_KEYWORDS = []

WAF_CUSTOM_STATUS = []

# ############# monitor config #################
# 监控工作台由 API 服务提供：http://HOST:PORT/dashboard/
MONITOR_ENABLED = True

# 指标 SQLite 文件路径，相对路径基于项目根目录
MONITOR_DB_PATH = "data/monitor.db"

# 强制登录账号；请务必修改默认密码
MONITOR_AUTH_USER = "admin"

MONITOR_AUTH_PASSWORD = "change-me"

# 登录会话有效期（秒）
MONITOR_SESSION_TTL = 86400

# 如果通过 HTTPS 访问工作台，请设置为 True
MONITOR_COOKIE_SECURE = False

# 指标保留天数
MONITOR_RETENTION_DAYS = 7

# SSE 不可用或断线时，前端回退轮询的间隔（秒）
MONITOR_REFRESH_SECONDS = 5

# ############# MCP server config #################
# MCP（Model Context Protocol）服务端：
#   - stdio：python proxyPool.py mcp（本地 AI 客户端直接启动）
#   - Streamable HTTP：随 API 服务挂载在 http://HOST:PORT/mcp
#     也可独立启动 python proxyPool.py mcp --transport http --port 5012
MCP_ENABLED = True

# HTTP 端点的 Bearer 访问令牌；为空表示不校验（建议仅监听本机/内网）。
# 客户端请求头：Authorization: Bearer <MCP_AUTH_TOKEN>
MCP_AUTH_TOKEN = ""

# fetch_url 工具默认超时（秒）与响应体最大读取字节数
MCP_FETCH_TIMEOUT = 30

MCP_FETCH_MAX_BYTES = 65536

# ############# scheduler config #################

# Set the timezone for the scheduler forcely (optional)
# If it is running on a VM, and
#   "ValueError: Timezone offset does not match system offset"
#   was raised during scheduling.
# Please uncomment the following line and set a timezone for the scheduler.
# Otherwise it will detect the timezone from the system automatically.

TIMEZONE = "Asia/Shanghai"
