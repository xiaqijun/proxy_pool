---
hide:
  - navigation
  - toc
---

<div class="tx-hero" markdown>

# ProxyPool

**Python 代理IP池** — 同步机场订阅节点、采集 HTTPS/SOCKS5 免费代理，自动验证、持久化存储，通过策略化 API 或稳定代理网关提供服务。

[:octicons-mark-github-16: GitHub](https://github.com/jhao104/proxy_pool){ .md-button }
[:octicons-rocket-16: 快速开始](getting-started.md){ .md-button .md-button--primary }

</div>

<div class="tx-features" markdown>

<div class="tx-feature" markdown>

### :material-cloud-download: 机场订阅接入

从机场订阅同步节点，由 sing-box 转换成本地 socks5 出口，定时自动刷新与验证。

</div>

<div class="tx-feature" markdown>

### :material-access-point-network: HTTPS / SOCKS5 采集

保留 HTTPS 与 SOCKS5 免费代理源插件，可自定义扩展；纯 HTTP 源已移除。

</div>

<div class="tx-feature" markdown>

### :material-shield-check: 自动验证

HTTP/HTTPS 可用性自动校验，剔除失效代理，保证代理质量。

</div>

<div class="tx-feature" markdown>

### :material-database: 持久存储

Redis/SSDB 持久化存储，支持集群部署，数据不丢失。

</div>

<div class="tx-feature" markdown>

### :material-swap-horizontal: 多种更换方式

支持随机、轮询、加权三种代理更换方式，API 和稳定代理网关均可使用。

</div>

<div class="tx-feature" markdown>

### :material-access-point: 稳定代理地址

内置 HTTP 代理网关，客户端只需配置一次地址，网关自动更换上游代理，并自动识别 WAF 拦截后重试。

</div>

<div class="tx-feature" markdown>

### :material-shield-account: 机场节点与多级代理

支持导入机场订阅（sing-box 本地出口），网关可将多个机场节点串成多级链路，并剥离匿名化相关请求头。

</div>

<div class="tx-feature" markdown>

### :material-view-dashboard: 监控工作台

独立 React 工作台，SSE 实时推送代理池、网关、WAF 指标和趋势，支持在线策略切换、在线配置与 WAF 指纹规则管理。

</div>

<div class="tx-feature" markdown>

### :material-robot-outline: MCP 服务

内置 MCP（Model Context Protocol）服务端，支持 stdio 与 Streamable HTTP，提供 15 个工具，AI Agent 可直接查询/管理代理池、切换策略、在线配置与增改 WAF 指纹。

</div>

<div class="tx-feature" markdown>

### :material-api: RESTful API

提供 `/get`、`/pop`、`/all`、`/count`、`/delete` 等接口，开箱即用。

</div>

<div class="tx-feature" markdown>

### :material-clock-fast: 定时调度

APScheduler 驱动，自动维护代理池数量，无需人工干预。

</div>

<div class="tx-feature" markdown>

### :material-docker: Docker 部署

一条命令启动，支持 docker-compose，自带 Redis 服务。

</div>

</div>

---

## 快速开始

```bash
# 克隆项目
git clone https://github.com/jhao104/proxy_pool.git
cd proxy_pool

# 安装依赖
pip install -r requirements.txt

# 启动调度程序（采集和验证代理）
python proxyPool.py schedule

# 启动 API 服务
python proxyPool.py server

# 启动稳定代理网关
python proxyPool.py gateway
```

监控工作台：`http://127.0.0.1:5010/dashboard/`。

启动后访问 `http://127.0.0.1:5010/get` 即可获取一个代理；也可以把 `http://127.0.0.1:5011` 配置为 HTTP 代理，由网关自动更换上游代理。

## API 示例

```python
import requests

# 获取代理，可指定 random / round_robin / weighted
proxy = requests.get("http://127.0.0.1:5010/get/?strategy=round_robin").json()

# 使用代理
html = requests.get(
    "http://www.example.com",
    proxies={"http": f"http://{proxy['proxy']}"}
)
```

## 文档导航

| 章节 | 说明 |
|------|------|
| [快速开始](getting-started.md) | 安装、配置、启动项目 |
| [项目结构](project-structure.md) | 目录结构与核心模块说明 |
| [配置参考](configuration.md) | `setting.py` 全部配置项详解 |
| [API 使用](api.md) | RESTful API 端点与调用示例 |
| [稳定代理网关](gateway.md) | 固定代理地址、自动更换上游代理、多级代理链 |
| [机场节点与多级代理](airport.md) | 接入机场订阅节点、多级代理链与匿名性配置 |
| [监控工作台](dashboard.md) | 代理池、网关、WAF 监控与在线策略配置 |
| [Docker 部署](docker.md) | Docker / docker-compose 部署方式 |
| [托管部署](deployment.md) | VPS、PaaS、反向代理和 HTTPS 部署说明 |
| [扩展代理源](extending/fetcher.md) | 自定义 HTTPS/SOCKS5 代理采集方法 |
| [扩展校验器](extending/validator.md) | 自定义代理校验规则 |
| [变更日志](changelog.md) | 版本发布记录 |
