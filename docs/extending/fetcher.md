# 扩展代理源

项目默认保留 **HTTPS / SOCKS5** 免费代理源（纯 HTTP 源已移除），同时支持机场订阅节点。免费源质量有限，因此提供了用户自定义扩展代理获取的方法。

## 添加新的代理源

### 第一步：创建代理源文件

在 `fetcher/sources/` 目录下新建一个 `.py` 文件，继承 `BaseFetcher` 基类，声明 `protocol` 属性并实现 `fetch()` 方法：

```python
# fetcher/sources/mySource.py

from fetcher.baseFetcher import BaseFetcher
from util.webRequest import WebRequest


class MySocks5Fetcher(BaseFetcher):
    """我的 SOCKS5 代理源 https://example.com/proxy"""

    name = "mysocks5"                   # 唯一标识，用于日志/黑名单
    url = "https://example.com/proxy"   # 源网站首页
    enabled = True                      # 设为 False 可禁用
    protocol = "socks5"                 # http/https/socks4/socks5

    def fetch(self):
        """yield "host:port" 格式的代理字符串"""
        r = WebRequest().get(self.url, timeout=10)
        for proxy in self.parseProxiesFromText(r.text):
            yield proxy


if __name__ == '__main__':
    for proxy in MySocks5Fetcher().fetch():
        print(proxy)
```

> 同一源混合协议时，`fetch()` 可 yield `("host:port", protocol)` 二元组，例如 Proxyspace 同时提供 HTTPS 与 SOCKS5 列表。HTTPS 源若采集的是「支持 HTTPS 的 HTTP 代理」，`protocol` 应声明为 `http`，由校验器自动标记 HTTPS 可用性。

添加完成后，调度器下一轮采集（默认 5 分钟）会自动发现并启用新源，**无需修改任何配置文件**。

### 第二步：验证

独立调试代理源：

```bash
python -m fetcher.sources.mySource
```

查看当前启用的代理源：

```bash
python proxyPool.py fetcher
```

## 禁用代理源

有两种方式禁用某个代理源：

**方式一：修改源文件**（推荐）

在对应py文件中将 `enabled` 设为 `False`：

```python
class MySourceFetcher(BaseFetcher):
    enabled = False  # 禁用该源
```

**方式二：黑名单配置**

在 `setting.py` 的 `PROXY_FETCHER_EXCLUDE` 列表中添加类名，无需修改源文件：

```python
PROXY_FETCHER_EXCLUDE = ["MySourceFetcher"]
```

## BaseFetcher 基类

所有代理源必须继承 `BaseFetcher`，基类提供以下约定和工具：

### 必须声明的属性

| 属性 | 类型 | 说明 |
|------|------|------|
| `name` | str | 唯一标识，用于日志和代理来源标记 |
| `url` | str | 源网站首页 URL |

### 可选属性

| 属性 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `enabled` | bool | `True` | 是否启用 |

### 必须实现的方法

| 方法 | 说明 |
|------|------|
| `fetch(self)` | 生成器，yield `"host:port"` 格式字符串 |

### 共享解析工具

| 方法 | 说明 |
|------|------|
| `parseProxiesFromText(text)` | 从纯文本中用正则提取 ip:port |
| `yieldUniqueProxies(proxies)` | 去重 yield |

## 运行时热更新

调度器每轮采集时会重新扫描 `fetcher/sources/` 目录并 reload 模块，因此：

- 新增文件 → 下一轮自动启用
- 修改文件内容 → 下一轮自动加载新版本
- 删除文件 → 下一轮自动移除（建议先从 `PROXY_FETCHER_EXCLUDE` 或 `enabled` 中禁用）

## 命名规范

| 元素 | 风格 | 示例 |
|------|------|------|
| 文件名 | 小写 | `mysource.py` |
| 类名 | PascalCase | `MySourceFetcher` |
| `name` 属性 | 小写 | `"mysource"` |