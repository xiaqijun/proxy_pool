# 变更日志

## 未发布

1. 新增代理源 **Proxyspace**; (2026-11-06)
   - 按国家提供 txt 列表，默认抓取中国大陆 HTTP/HTTPS 代理
2. 新增代理源 **Proxyhub**; (2026-11-06)
   - 抓取中国大陆代理列表前 5 页
3. 新增代理源 **FreeProxyWorld**; (2026-11-06)
   - 按国家过滤，默认抓取中国大陆代理列表前 3 页
4. 新增代理源 **蜜蜂代理**; (2026-11-06)
5. 修复 **Proxifly** 采集：jsDelivr 对全量 `all/data.json` 返回 403（超 20MB 上限），改用按国家拆分的 CN 数据文件; (2026-11-06)
6. 优化 **89代理** 采集：优先使用官方 API（单次 40 → 100 条），失败回退列表页解析; (2026-11-06)
7. 修复 `tests/api/test_proxy_api.py` 中 `mock.not_called` 断言写法； (2026-11-06)
8. 移除失效代理源 **开心代理 (kxdaili)**、**稻壳代理 (docip)**、**66代理 (daili66)**、**站大爷 (zdaye)**：站点免费列表已下线 / 被 WAF 拦截 / 域名失效，无法继续采集; (2026-11-06)
9. **支持 SOCKS4/SOCKS5 代理**; (2026-11-06)
   - `Proxy` 新增 `protocol` 字段（`http` / `https` / `socks4` / `socks5`），旧数据默认按 `http` 处理
   - 校验器支持 SOCKS 代理（依赖 PySocks，`requirements.txt` 增加 `requests[socks]` / `PySocks`）
   - API `/get`、`/all` 支持 `?protocol=` 过滤，`/count` 增加协议分布统计，返回结果包含 `protocol` 字段
   - 网关支持 SOCKS4/SOCKS5 上游：SOCKS 握手（含 SOCKS5 用户名密码认证）、CONNECT 隧道与普通 HTTP 转发（origin-form）
   - 采集器 `BaseFetcher` 新增 `protocol` 属性，调度器采集时写入代理协议
10. 新增代理源 **ProxiflyHTTPS**、**ProxyDB**、**Spys.me**、**hideip.me SOCKS4**; (2026-11-06)
    - 直接采集 HTTPS(TLS) 代理、HTTPS(CONNECT) 列表与 SOCKS4 列表
11. 扩展现有代理源支持 SOCKS/HTTPS 子集; (2026-11-06)
    - **Proxyspace**：新增中国大陆 SOCKS4/SOCKS5 与全球 HTTPS 列表
    - **Proxifly**：CN 数据文件额外采集 SOCKS4/SOCKS5
    - **Geonode**：新增 SOCKS4/SOCKS5 列表
    - **SCDN**：新增 HTTPS 与 SOCKS5 列表
    - **FreeProxyWorld**：新增 HTTPS 代理页
    - 采集器支持 yield `(host:port, protocol)` 二元组，实现同一源混合协议
12. **支持机场节点接入**; (2026-12-11)
    - 新增 `airport/` 模块：订阅解析（sing-box JSON、Clash YAML、base64 节点列表、ss/vmess/trojan/vless/hysteria2 分享链接）
    - sing-box 管理器：自动生成配置、分配本地 socks5 端口、进程守护与订阅缓存
    - 新增 `python proxyPool.py airport --install/--check/--sync` 子命令：安装 sing-box、校验节点、刷新订阅
    - 机场节点以 `protocol=socks5`、`source=airport/<节点名>` 入库，支持 `/get?source=airport` 过滤
13. **网关多级代理链与匿名化**; (2026-12-11)
    - 新增 `GATEWAY_CHAIN_ENABLED` / `GATEWAY_CHAIN_MAX` / `GATEWAY_CHAIN_RANDOM` / `GATEWAY_CHAIN_PREFER_AIRPORT` 配置
    - 支持 HTTP/SOCKS 上游任意组合的嵌套转发（CONNECT 隧道与普通 HTTP），失败或命中 WAF 时自动换链重试
    - 转发时按 `GATEWAY_STRIP_HEADERS` 剥离 `X-Forwarded-For`、`Via` 等匿名化相关请求头
    - `requirements.txt` 增加 PyYAML（用于解析 Clash 订阅）
14. **移除纯 HTTP 免费代理源，保留 HTTPS/SOCKS5 源**; (2026-12-11)
    - 删除纯 HTTP 代理源（快代理、云代理、89代理、谷德、蜜蜂、Proxyhub、RoundProxies 等）
    - 保留并重写 HTTPS/SOCKS5 源：Proxifly(SOCKS5)、ProxiflyHTTPS、Proxyspace、Geonode、FreeProxyWorld、ProxyDB、Spys.me、hideip.me(SOCKS5)
    - 采集器新增 `protocol` 属性和 `(host:port, protocol)` 二元组支持；HTTPS 源按 http 入库并由校验器标记 HTTPS 可用性
    - `proxyPool.py fetcher` 现在会显示每个源的协议
15. **多级代理逐级切换**; (2026-12-11)
    - 新增 `GATEWAY_CHAIN_HOP_STRATEGIES`：按级序号为每一级单独指定选择策略（如第1级轮询、第2级随机）
    - 新增 `GATEWAY_CHAIN_HOP_SOURCES`：按级序号为每一级单独指定来源过滤（如第1级只用机场节点、第2级不限来源）
    - 未覆盖的级数使用默认行为；来源取不到时自动回退，链路不会中断；`/gateway` 接口返回 `chain` 配置详情
16. **监控工作台新增代理链统计**; (2026-12-11)
    - 新增 `gateway_upstreams` 指标表：按分钟 + 上游链路标签聚合请求量/成功率/延迟/拦截
    - 工作台新增「代理链统计」面板：链路请求、多级占比、平均级数、级数分布、Top 链路、第一级使用情况
    - 新增 `GET /dashboard/api/chains` 接口；`/dashboard/api/overview` 与 SSE `gateway` 事件同步携带链路统计
    - 策略与配置面板展示多级代理开关、逐级策略与逐级来源配置
17. **监控工作台支持在线配置**; (2026-12-11)
    - 工作台「策略与配置」面板新增可编辑表单：机场节点（启用、订阅地址、最大节点数）与多级代理链（启用、最大级数、随机级数、机场优先、逐级策略、逐级来源）
    - 新增运行时配置覆盖（SQLite `runtime_config_override`）：优先级高于 `setting.py`/环境变量，重启后保留，可一键恢复默认
    - 新增 `POST /dashboard/api/config`（部分更新 + 参数校验）与 `POST /dashboard/api/config/reset`；`GET /dashboard/api/config` 返回 `airport`、`chain`、`runtime_overrides`
    - 网关在请求入口热加载链路配置（约 2 秒缓存），无需重启；机场配置变更后调度器下一轮采集生效，禁用机场节点时自动停止 sing-box
    - `ConfigHandler` 相关配置改为动态读取（支持运行时覆盖）；`MonitorStore.getRuntimeConfig/setRuntimeConfig/clearRuntimeConfig`
    - 补充存储、配置、网关与 API 测试；重新构建工作台静态资源
18. **修复机场节点校验全部失败**; (2026-12-15)
    - 默认 HTTP 校验目标由 `http://httpbin.org` 调整为 `http://www.baidu.com`（httpbin 的 80 端口经部分机场出口不稳定，导致节点校验超时）
    - `.gitignore` 增加 `log/` 目录（运行日志不入库）
19. **修复工作台协议分布只显示 HTTP/HTTPS**; (2026-12-15)
    - 根因：概览统计把 `https`（是否支持 HTTPS 的布尔值）当作协议分布；实际协议 `protocol`（socks5 等）未统计
    - `/dashboard/api/overview` 的 `pool` 新增 `protocols` 实际协议分布与 `https_supported`；保留 `http`/`https` 兼容字段（含义为不支持/支持 HTTPS）
    - `/dashboard/api/proxies` 新增 `protocol` 筛选与返回 `protocols` 列表；保留 `https` 兼容筛选
    - 工作台概览卡片改为「协议分布」（按实际协议统计），代理列表「协议」列显示 socks4/socks5/http/https 并新增「HTTPS 支持」列，筛选改为实际协议筛选
    - 补充 API 测试并重新构建前端静态资源
20. **新增 MCP 服务端（Model Context Protocol）**; (2026-12-21)
    - 新增 `mcpServer/`：零新增依赖、JSON-RPC 2.0 的 MCP 服务端，支持协议版本 `2025-06-18` / `2025-03-26` / `2024-11-05`
    - 传输：stdio（`python proxyPool.py mcp`，stdout 仅协议消息）；Streamable HTTP 端点 `/mcp` 挂载到 API 服务（`POST/GET/DELETE`，`Mcp-Session-Id` 会话、2MB 限制），也可 `python proxyPool.py mcp --transport http [--host --port]` 独立启动（`/health`）
    - 12 个工具：`pool_status`、`pool_count`、`pool_list`、`proxy_get`、`proxy_delete`、`strategy_get`、`strategy_set`、`config_get`、`config_update`、`config_reset`、`chain_stats`、`fetch_url`
    - 2 个资源（`proxy-pool://status`、`proxy-pool://config`）与 1 个提示（`proxy_pool_health_check`）；工具返回 `content` + `structuredContent`
    - 复用 `ProxyHandler`、`MonitorStore` 与工作台运行时配置/策略接口；配置输出中订阅地址脱敏；`fetch_url` 优先网关（重试/WAF/多级链），不可用时回退池内直连代理
    - HTTP 鉴权 `MCP_AUTH_TOKEN`（Bearer）、Origin 仅允许 localhost；新增 `MCP_ENABLED`、`MCP_FETCH_TIMEOUT`、`MCP_FETCH_MAX_BYTES` 配置
    - 新增 `tests/unit/test_mcp_server.py` 与 `tests/api/test_mcp_api.py`（总计 700 用例通过）；新增 `docs/mcp.md` 与客户端配置示例
21. **WAF 识别指纹支持在线添加与修改**; (2026-12-21)
    - 工作台新增「WAF 指纹规则」面板：内置 15 条指纹可编辑/停用/恢复默认，支持新增自定义指纹、配置响应头/关键词信号与分值、状态码、规则阈值，支持一键恢复全部默认
    - `helper/waf.py`：`WafRule` 新增 `title`/`enabled`/`threshold`；新增 `normalizeWafRule`、`effectiveWafRuleEntries`、`buildWafRules` 与默认中文标题；支持按规则阈值独立判定、禁用规则跳过
    - 运行时覆盖存于监控 SQLite `waf_rules_override`（MonitorStore `getWafRulesOverride/setWafRulesOverride/clearWafRulesOverride`）；网关在请求入口热加载（约 2 秒），无需重启
    - 新增工作台接口：`GET/POST /dashboard/api/waf/rules`、`DELETE /dashboard/api/waf/rules/<name>`、`POST /dashboard/api/waf/rules/reset`；`/dashboard/api/overview` 的 `config.waf.fingerprints` 返回指纹数量
    - MCP 新增 `waf_rules_list`、`waf_rule_save`、`waf_rule_delete` 三个工具（共 15 个；支持部分字段修改与内置规则恢复默认）
    - 新增 `tests/unit/test_waf_rules.py`、`tests/unit/test_gateway_waf_runtime.py` 及 MonitorStore/Monitor API/MCP 测试（总计 747 用例通过）；重新构建前端静态资源并更新文档
22. **治理请求超时（地区解析熔断 + 网关单请求总时限）**; (2026-12-21)
    - 根因：① 调度器对每个公网代理查询 `https://api.ip.sb/geoip/{ip}`，2 秒超时且响应偏慢，实测占全部超时日志 746/747 条（约 99.9%），拖慢校验并刷屏；② MCP `fetch_url` 走网关时，30s `GATEWAY_HEADER_TIMEOUT` × `GATEWAY_RETRY=3` 的沉默死代理可阻塞 90s，超过调用方 30s 时限；③ 多级链/免费代理进一步放大延迟
    - 新增 `helper/region.py` `RegionResolver`：默认改用 `https://ipwho.is/{ip}`（3s 超时），仅查公网 IP、成功按 IP 缓存 6 小时、连续失败 3 次熔断 `REGION_LOOKUP_COOLDOWN` 秒、失败返回空字符串；新增配置 `REGION_API_URL` / `REGION_LOOKUP_TIMEOUT` / `REGION_LOOKUP_COOLDOWN`；`DoValidator.regionGetter` 改用解析器
    - 网关新增单请求总时限：内部请求头 `X-ProxyPool-Timeout`（转发前移除），读取响应头/上游握手的单次超时按总预算与重试次数分摊（`min(GATEWAY_HEADER_TIMEOUT, 总时限×0.9/重试次数)`），总超时返回 `504 Gateway Timeout` + `X-ProxyPool-Error: gateway-timeout` 并记录指标；已开始响应则直接关闭连接
    - MCP `fetch_url`：`timeout` 作为整次调用总时限（自动附带 `X-ProxyPool-Timeout: timeout-0.5s`），`strategy` 经网关时通过 `Proxy-Authorization` 临时切换（如 `weighted`）；超时/上游失败返回结构化 `error_type`（`timeout` / `no_proxy` / `upstream_error` 等）与 `retryable`
    - 新增 `tests/unit/test_region.py`、`test_gateway_deadline.py`，扩充网关转发、MCP、配置测试（总计 768 用例通过）；更新 README、MCP/网关/配置文档与 `.env.example`
23. **网关自动纠错**; (2026-12-24)
    - 运行时代理健康表：同一出口代理连续失败达到阈值后熔断并跳过选路，冷却时间从 60s 起指数退避至 600s，到期自动探测，成功后清零恢复；全部候选熔断时允许半开探测避免整池假死
    - 上游网关错误状态自动换线：可重放请求遇到代理返回 `407/502/503/504` 时不直接透传，自动换代理/链重试并跳过 WAF 误判，指标 `retries` 包含自动重试次数
    - 多级链失败自动降级单跳：建链失败或上游错误状态后下一次尝试改用单跳（`GATEWAY_CHAIN_PREFER_AIRPORT=true` 时优先机场节点），不再把重试预算耗在坏组合上
    - 新增配置 `GATEWAY_AUTO_CORRECT`（默认 true）、`GATEWAY_HEALTH_FAILURE_THRESHOLD`（2）、`GATEWAY_HEALTH_COOLDOWN`（60）、`GATEWAY_HEALTH_MAX_COOLDOWN`（600）；`GET /gateway` 返回 `auto_correct` 配置；日志输出 `Auto-correct: ...` 便于排查
    - 新增 `tests/unit/test_gateway_auto_correct.py`，扩充 HTTP/CONNECT 转发、多级链、配置与 API 测试（总计 781 用例通过）；更新 README、`docs/gateway.md`、`docs/configuration.md`、`.env.example`
24. **禁止把本机地址用作网关上游代理**; (2026-12-24)
    - 新增 `helper/address.py`：识别 `127.0.0.0/8`、`::1`、IPv4-mapped 回环、`0.0.0.0`/`::`、`localhost`/`*.localhost`（含认证信息与 IPv6 方括号格式，不做 DNS 解析）
    - 新增 `GATEWAY_ALLOW_LOCAL_UPSTREAM`（默认 `False`）：网关单跳、多级链每一级、熔断降级都拒绝本机/回环地址；`ProxyHandler.get(..., exclude_local=True)` 过滤后再选路，网关返回后再次校验并丢弃本机地址，宁可无可用代理（502）也不回退本机；`GET /gateway` 返回 `allow_local_upstream`
    - 当前运行池已确认 0 个本机地址、机场节点未启用、sing-box 未运行；保留 `GATEWAY_ALLOW_LOCAL_UPSTREAM=True` 作为显式启用机场本地入口的开关
    - 新增 `tests/unit/test_local_upstream_guard.py`（地址识别参数化、网关拒绝/显式放行、多级链不含本机、ProxyHandler 过滤），扩充 config/API 测试（总计 807 用例通过）；更新 README、`docs/gateway.md`、`docs/configuration.md`、`docs/airport.md`、`.env.example`

## 2.6.0 (2026-10-26)

1. **新增 React 监控工作台**; (2026-10-26)
   - 访问 `/dashboard/` 查看代理池概览、代理列表、网关/WAF 统计和配置
   - 支持搜索、协议/来源/状态筛选、分页和删除代理
   - 支持实时轮询刷新和手动刷新
   - 支持在线切换默认代理策略，运行时覆盖 API 和网关（2 秒内生效）
   - 使用 SQLite 存储趋势、网关指标和 WAF 事件，多进程共享
   - 强制登录，支持 `MONITOR_AUTH_USER` / `MONITOR_AUTH_PASSWORD` 配置
2. 调度器新增每分钟代理池快照任务，用于工作台趋势图。
3. 监控工作台支持 SSE 实时推送：网关指标 1 秒、WAF 2 秒、代理池 3 秒、趋势 10 秒；断线自动重连并回退轮询。

## 2.5.0 (2026-10-26)

1. 新增代理源 **谷德代理**; (2026-05-14)
2. 引入tox自动化测试, **放弃Python 3.7以下版本支持**; (2026-05-14)
3. 新增统一服务管理脚本 ``proxy_pool.sh``, 支持start/stop/restart/status命令; (2026-05-26)
4. 优化CI配置, 避免PR时重复触发测试; (2026-05-26)
5. 迁移文档从 Sphinx/ReadTheDocs 到 MkDocs Material/GitHub Pages; (2026-05-27)
6. **重写测试套件**: 使用pytest重构全部测试, 覆盖unit/api/integration三层; (2026-05-28)
7. **重构代理采集模块**: 将 `proxyFetcher.py` 拆分为独立文件 + `BaseFetcher` 基类插件架构，支持自动扫描和运行时热更新; (2026-05-31)
   - 每个代理源独立文件（`fetcher/sources/`），继承 `BaseFetcher` 基类
   - 自动扫描启用的代理源，无需在配置中列举
   - 新增 `PROXY_FETCHER_EXCLUDE` 黑名单配置
   - 新增 `proxyPool.py fetcher` 命令查看启用的代理源
8. 新增代理源 **Proxifly**; (2026-06-01)
9. 移除失效代理源 **FreeProxyList**; (2026-06-02)
10. 新增代理源 **66代理 (daili66)**; (2026-06-08)
11. 移除失效代理源 **66代理 (ip66)**; (2026-06-08)
12. 新增代理源 **RoundProxies**; (2026-06-09)
13. 移除失效代理源 **免费代理库 (jiangxianli)**; (2026-06-09)
14. **新增自动化代理池地址能力**; (2026-10-26)
    - `/get` 支持 `random` / `round_robin` / `weighted` 三种代理更换方式，兼容原有调用方式
    - 新增稳定代理网关 `gateway/proxyGateway.py`，客户端只需配置一次网关地址，网关自动更换上游代理
    - 网关支持 HTTP 转发与 HTTPS CONNECT 隧道，支持可选 Basic 认证
    - 新增 `proxyPool.py gateway` 和 `proxyPool.py all` 命令
    - 新增 `/strategies`、`/gateway` 接口及 `format=text` 输出
15. **网关新增 WAF 自动检测**; (2026-10-26)
    - 内置 Cloudflare、Akamai、AWS WAF、Imperva、Sucuri、F5、ModSecurity、阿里云、腾讯云、百度云加速、安全狗等指纹
    - 采用评分机制，命中后自动换下一个代理重试
    - 所有代理都被拦截时返回最后一次 WAF 响应并附加 `X-ProxyPool-WAF` 头
    - 支持自定义响应头、响应体关键词和状态码规则
    - 支持缓存并重放小请求体；chunked/超大请求体只流式转发



## 2.4.2 (2024-01-18)

1. 代理格式检查支持需认证的代理格式 `username:password@ip:port`; (2023-03-10)
2. 新增代理源 **稻壳代理**; (2023-05-15)
3. 新增代理源 **冰凌代理**; (2023-01-18)

## 2.4.1 (2022-07-17)

1. 新增代理源 **FreeProxyList**; (2022-07-21)
2. 新增代理源 **FateZero**; (2022-08-01)
3. 新增代理属性 `region`; (2022-08-16)

## 2.4.0 (2021-11-17)

1. 移除无效代理源 **神鸡代理**; (2021-11-16)
2. 移除无效代理源 **极速代理**; (2021-11-16)
3. 移除代理源 **西拉代理**; (2021-11-16)
4. 新增代理源 **蝶鸟IP**; (2021-11-16)
5. 新增代理源 **PROXY11**; (2021-11-16)
6. 多线程采集代理; (2021-11-17)

## 2.3.0 (2021-05-27)

1. 修复Dockerfile时区问题; (2021-04-12)
2. 新增Proxy属性 `source`, 标记代理来源; (2021-04-13)
3. 新增Proxy属性 `https`, 标记支持https的代理; (2021-05-27)

## 2.2.0 (2021-04-08)

1. 启动时检查数据库连通性;
2. 新增免费代理源 **米扑代理**;
3. 新增免费代理源 **Pzzqz**;
4. 新增免费代理源 **神鸡代理**;
5. 新增免费代理源 **极速代理**;
6. 新增免费代理源 **小幻代理**;

## 2.1.1 (2021-02-23)

1. Fix Bug [#493](https://github.com/jhao104/proxy_pool/issues/493), 新增时区配置; (2020-08-12)
2. 修复 **66代理** 采集; (2020-11-04)
3. 修复 **全网代理** 采集, 解决HTML端口加密问题; (2020-11-04)
4. 新增 **代理盒子** 免费源; (2020-11-04)
5. 新增 `POOL_SIZE_MIN` 配置项, runProxyCheck时, 剩余代理少于POOL_SIZE_MIN触发抓取; (2021-02-23)

## 2.1.0 (2020-07)

1. 新增免费代理源 **西拉代理**; (2020-03-30)
2. Fix Bug [#356](https://github.com/jhao104/proxy_pool/issues/356) [#401](https://github.com/jhao104/proxy_pool/issues/401)
3. 优化Docker镜像体积; (2020-06-19)
4. 优化配置方式;
5. 优化代码结构;
6. 不再储存raw_proxy, 抓取后直接验证入库;

## 2.0.1 (2019-10)

1. 新增免费代理源 **89免费代理**;
2. 新增免费代理源 **齐云代理**;

## 2.0.0 (2019-08)

1. WebApi集成Gunicorn方式启动, Windows平台暂不支持;
2. 优化Proxy调度程序;
3. 扩展Proxy属性;
4. 新增cli工具, 更加方便启动proxyPool;

## 1.14 (2019-07)

1. 修复 Queue阻塞导致的 `ProxyValidSchedule` 假死bug;
2. 修改代理源 **云代理** 抓取;
3. 修改代理源 **码农代理** 抓取;
4. 修改代理源 **代理66** 抓取, 引入 `PyExecJS` 模块破解加速乐动态Cookies加密;

## 1.13 (2019-02)

1. 使用.py文件替换.ini作为配置文件;
2. 优化代理采集部分;

## 1.12 (2018-04)

1. 优化代理格式检查;
2. 增加代理源;
3. Fix Bug [#122](https://github.com/jhao104/proxy_pool/issues/122) [#126](https://github.com/jhao104/proxy_pool/issues/126)

## 1.11 (2017-08)

1. 使用多线程验证useful_pool;

## 1.10 (2016-11)

1. 第一版;
2. 支持PY2/PY3;
3. 代理池基本功能;
