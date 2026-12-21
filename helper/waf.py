# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     waf.py
   Description :   WAF 响应指纹检测
   Author :        JHao
   date：          2026/10/26
-------------------------------------------------
   Change Activity:
                   2026/10/26: 支持常见 WAF 指纹、评分机制及自定义规则
-------------------------------------------------
"""
__author__ = 'JHao'

import gzip
import re
import zlib
from collections import namedtuple

WafResult = namedtuple("WafResult", ["matched", "rule", "score", "reason"])

NO_WAF = WafResult(False, "", 0, "")

CHARSET_REGEX = re.compile(r"charset\s*=\s*[\"']?([\w\-]+)", re.IGNORECASE)


def normalizeHeaders(headers):
    """将 (name, value) 列表转为小写 name -> value 列表的字典"""
    result = {}
    for name, value in headers or []:
        key = str(name).strip().lower()
        if not key:
            continue
        result.setdefault(key, []).append(str(value))
    return result


def matchHeader(header_map, name, value_substr=None):
    """
    匹配响应头

    Args:
        header_map: normalizeHeaders 返回的字典
        name: 头部名称，支持以 * 结尾的前缀匹配，例如 x-waf-*
        value_substr: 可选，头部值需要包含的子串（不区分大小写）
    Returns:
        (matched, description)
    """
    name = str(name).strip().lower()
    if not name:
        return False, ""

    if name.endswith("*"):
        prefix = name[:-1]
        for key, values in header_map.items():
            if not key.startswith(prefix):
                continue
            joined = "; ".join(values)
            if value_substr is None or str(value_substr).lower() in joined.lower():
                return True, "header:%s" % key
        return False, ""

    values = header_map.get(name)
    if not values:
        return False, ""

    joined = "; ".join(values)
    if value_substr is None or str(value_substr).lower() in joined.lower():
        return True, "header:%s" % name
    return False, ""


def decodeChunkedPrefix(data):
    """解析 chunked 编码前缀，尽量取出已完整的 chunk 内容"""
    if not data:
        return b""

    result = bytearray()
    index = 0
    while index < len(data):
        line_end = data.find(b"\r\n", index)
        if line_end == -1:
            break

        size_text = data[index:line_end].split(b";", 1)[0].strip()
        try:
            size = int(size_text, 16)
        except ValueError:
            break

        index = line_end + 2
        if size == 0:
            break
        if index + size > len(data):
            break

        result.extend(data[index:index + size])
        index += size
        if data[index:index + 2] == b"\r\n":
            index += 2

    return bytes(result)


def decompressPrefix(data, content_encoding):
    """解压 gzip/deflate 前缀；失败时返回原始数据"""
    if not data or not content_encoding:
        return data

    encoding = str(content_encoding).lower()
    try:
        if "gzip" in encoding:
            # 允许不完整 gzip 流，返回已解压部分
            return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(data)
        if "deflate" in encoding:
            return zlib.decompressobj().decompress(data)
    except (zlib.error, OSError):
        try:
            return gzip.decompress(data)
        except Exception:
            return data
    return data


def decodeBody(body, headers):
    """将响应体前缀解码为小写文本，供关键词匹配"""
    if not body:
        return ""

    header_map = normalizeHeaders(headers)
    transfer_encoding = "; ".join(header_map.get("transfer-encoding", []))
    content_encoding = "; ".join(header_map.get("content-encoding", []))

    if "chunked" in transfer_encoding.lower():
        body = decodeChunkedPrefix(body)

    body = decompressPrefix(body, content_encoding)

    content_type = "; ".join(header_map.get("content-type", []))
    charset_match = CHARSET_REGEX.search(content_type)
    charsets = []
    if charset_match:
        charsets.append(charset_match.group(1))
    charsets.extend(["utf-8", "gb18030", "latin-1"])

    for charset in charsets:
        try:
            return body.decode(charset).lower()
        except (UnicodeDecodeError, LookupError):
            continue
    return body.decode("latin-1", errors="ignore").lower()


class WafRule(object):
    """单个 WAF 指纹规则"""

    def __init__(self, name, headers=None, keywords=None, status_codes=None,
                 title=None, enabled=True, threshold=None):
        self.name = name
        self.title = title or DEFAULT_RULE_TITLES.get(name, name)
        self.enabled = bool(enabled)
        self.threshold = threshold
        # [(header_name, value_substr, score), ...]
        self.headers = headers or []
        # [(keyword, score), ...]
        self.keywords = keywords or []
        self.status_codes = set(status_codes or [])

    def score(self, status, header_map, body_text):
        """
        计算规则得分

        - 响应头/响应体命中累加对应分数；
        - 状态码只在已有其他指纹时额外加 1，避免仅凭 403/503 误判。
        """
        total = 0
        signals = []

        for name, value_substr, points in self.headers:
            matched, description = matchHeader(header_map, name, value_substr)
            if matched:
                total += points
                signals.append(description)

        for keyword, points in self.keywords:
            if keyword.lower() in body_text:
                total += points
                signals.append("body:%s" % keyword)

        if status in self.status_codes and total > 0:
            total += 1
            signals.append("status:%s" % status)

        return total, signals


# 常见 WAF 指纹。分数说明：
#   1 = 弱指纹，需要状态码或其他指纹配合
#   2 = 较强指纹
#   3 = 强指纹，单独出现即可判定

# 内置指纹的显示名称（前端 / MCP 展示用）
DEFAULT_RULE_TITLES = {
    "cloudflare": "Cloudflare",
    "akamai": "Akamai",
    "aws_waf": "AWS WAF",
    "imperva": "Imperva Incapsula",
    "sucuri": "Sucuri Firewall",
    "f5_bigip": "F5 BIG-IP ASM",
    "modsecurity": "ModSecurity",
    "barracuda": "Barracuda WAF",
    "fortiweb": "FortiWeb",
    "aliyun_waf": "阿里云 WAF",
    "tencent_waf": "腾讯云 WAF",
    "baidu_yunjiasu": "百度云加速",
    "safedog": "安全狗",
    "knownsec": "知道创宇 / 创宇盾",
    "generic": "通用 WAF 特征",
}

BUILTIN_RULES = [
    WafRule(
        "cloudflare",
        headers=[
            ("cf-mitigated", "challenge", 3),
            ("server", "cloudflare", 1),
        ],
        keywords=[
            ("just a moment", 3),
            ("attention required", 2),
            ("checking your browser", 2),
            ("cf-chl", 2),
            ("__cf_chl", 2),
            ("cloudflare ray id", 2),
        ],
        status_codes=(403, 429, 503),
    ),
    WafRule(
        "akamai",
        headers=[
            ("server", "akamaighost", 1),
        ],
        keywords=[
            ("reference #", 2),
            ("akamai", 1),
        ],
        status_codes=(403, 429, 503),
    ),
    WafRule(
        "aws_waf",
        headers=[
            ("x-amzn-waf-action", None, 3),
            ("server", "awselb", 1),
        ],
        keywords=[
            ("aws waf", 3),
            ("request blocked", 2),
        ],
        status_codes=(403,),
    ),
    WafRule(
        "imperva",
        headers=[
            ("x-iinfo", None, 1),
            ("x-cdn", "incapsula", 1),
            ("set-cookie", "visid_incap", 1),
        ],
        keywords=[
            ("incapsula incident id", 3),
            ("request unsuccessful", 2),
            ("incapsula", 1),
        ],
        status_codes=(403, 429, 503),
    ),
    WafRule(
        "sucuri",
        headers=[
            ("x-sucuri-id", None, 1),
            ("server", "sucuri", 1),
        ],
        keywords=[
            ("sucuri website firewall", 3),
        ],
        status_codes=(403, 429, 503),
    ),
    WafRule(
        "f5_bigip",
        headers=[
            ("x-wa-info", None, 3),
            ("server", "bigip", 1),
        ],
        keywords=[
            ("the requested url was rejected", 3),
            ("your support id is", 2),
        ],
        status_codes=(403,),
    ),
    WafRule(
        "modsecurity",
        keywords=[
            ("modsecurity", 3),
            ("not acceptable", 2),
            ("request rejected", 2),
        ],
        status_codes=(403, 406),
    ),
    WafRule(
        "barracuda",
        headers=[
            ("set-cookie", "barra_counter_session", 3),
        ],
        keywords=[
            ("barracuda", 2),
        ],
        status_codes=(403,),
    ),
    WafRule(
        "fortiweb",
        headers=[
            ("set-cookie", "fortiwafsid", 3),
        ],
        keywords=[
            ("fortiweb", 3),
        ],
        status_codes=(403,),
    ),
    WafRule(
        "aliyun_waf",
        headers=[
            ("server", "yunjiasu", 1),
            ("set-cookie", "acw_tc", 1),
            ("set-cookie", "aliyungf", 2),
        ],
        keywords=[
            ("errors.aliyun.com", 3),
            ("aliyun waf", 3),
            ("your request has been blocked", 2),
            ("访问被拦截", 3),
            ("请求被拦截", 2),
            ("访问被拒绝", 2),
        ],
        status_codes=(403, 405, 429, 503),
    ),
    WafRule(
        "tencent_waf",
        headers=[
            ("x-waf-*", None, 1),
        ],
        keywords=[
            ("waf.tencent.com", 3),
            ("tencent waf", 3),
            ("请求被拦截", 2),
            ("访问被拦截", 2),
        ],
        status_codes=(403, 429, 503),
    ),
    WafRule(
        "baidu_yunjiasu",
        headers=[
            ("server", "yunjiasu", 1),
        ],
        keywords=[
            ("百度云加速", 3),
            ("yunjiasu", 1),
        ],
        status_codes=(403, 503),
    ),
    WafRule(
        "safedog",
        headers=[
            ("server", "safedog", 3),
            ("set-cookie", "safedog", 2),
        ],
        keywords=[
            ("safedog", 3),
            ("安全狗", 3),
        ],
        status_codes=(403,),
    ),
    WafRule(
        "knownsec",
        keywords=[
            ("创宇盾", 3),
            ("知道创宇", 3),
            ("yunaq", 2),
        ],
        status_codes=(403,),
    ),
    WafRule(
        "generic",
        keywords=[
            ("web application firewall", 3),
            ("request blocked", 2),
            ("request has been blocked", 2),
            ("your request has been blocked", 2),
            ("access denied", 1),
            ("security policy", 1),
            ("not acceptable", 1),
            ("请求被拦截", 2),
            ("访问被拒绝", 1),
            ("访问被拦截", 2),
            ("非法请求", 2),
        ],
        status_codes=(403, 429, 503),
    ),
]


RULE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
BUILTIN_RULE_MAP = {rule.name: rule for rule in BUILTIN_RULES}
RESERVED_RULE_NAMES = {"custom"}


def _ruleTitle(rule):
    return getattr(rule, "title", None) or DEFAULT_RULE_TITLES.get(rule.name, rule.name)


def serializeWafRule(rule):
    """WafRule → 可 JSON 序列化的字典"""
    return {
        "name": rule.name,
        "title": _ruleTitle(rule),
        "enabled": bool(getattr(rule, "enabled", True)),
        "headers": [
            {"name": name, "value": value, "score": int(score)}
            for name, value, score in (getattr(rule, "headers", None) or [])
        ],
        "keywords": [
            {"value": value, "score": int(score)}
            for value, score in (getattr(rule, "keywords", None) or [])
        ],
        "status_codes": sorted(int(code) for code in (getattr(rule, "status_codes", None) or [])),
        "threshold": getattr(rule, "threshold", None),
    }


def _ruleScore(value, label, default=2):
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValueError("%s分数必须是 1~20 的整数" % label)
    try:
        score = int(value)
    except (TypeError, ValueError):
        raise ValueError("%s分数必须是 1~20 的整数" % label)
    if isinstance(value, float) and not value.is_integer():
        raise ValueError("%s分数必须是 1~20 的整数" % label)
    if not 1 <= score <= 20:
        raise ValueError("%s分数需在 1~20 之间" % label)
    return score


def normalizeWafRule(payload, base=None):
    """
    校验并规范化 WAF 指纹规则

    Args:
        payload: dict，待保存的规则（可只提交要修改的字段）
        base: 已有规则的规范化 dict（编辑内置/自定义规则时用于补全未提交字段）
    Returns:
        dict: {"name","title","enabled","headers","keywords","status_codes","threshold"}
    Raises:
        ValueError: 校验失败（中文错误消息）
    """
    if not isinstance(payload, dict):
        raise ValueError("规则格式错误，必须是 JSON 对象")
    if not isinstance(base, dict):
        base = None

    name = payload.get("name", base.get("name") if base else None)
    if not isinstance(name, str) or not name.strip():
        raise ValueError("规则名称必填")
    name = name.strip()
    if not RULE_NAME_RE.match(name):
        raise ValueError("规则名称只能包含字母、数字、下划线、点和连字符，且以字母或数字开头（最长 64）")
    if name.lower() in RESERVED_RULE_NAMES:
        raise ValueError("规则名称 %s 为保留名称，请换一个" % name)
    if base is not None and name != base.get("name"):
        raise ValueError("不能修改已有规则的名称，请新建规则")

    default_title = DEFAULT_RULE_TITLES.get(name, name)
    title = payload.get("title", base.get("title") if base else default_title)
    if title is None:
        title = default_title
    if not isinstance(title, str):
        raise ValueError("规则显示名称必须是字符串")
    title = title.strip()
    if len(title) > 80:
        raise ValueError("规则显示名称最长 80 个字符")
    if not title:
        title = default_title

    enabled = payload.get("enabled", base.get("enabled", True) if base else True)
    if isinstance(enabled, bool):
        pass
    elif enabled in (0, 1):
        enabled = bool(enabled)
    else:
        raise ValueError("enabled 必须是布尔值")

    # -------- headers --------
    if "headers" in payload:
        raw_headers = payload.get("headers")
    elif base is not None:
        raw_headers = base.get("headers", [])
    else:
        raw_headers = []
    if raw_headers is None:
        raw_headers = []
    if not isinstance(raw_headers, list):
        raise ValueError("headers 必须是数组")
    if len(raw_headers) > 50:
        raise ValueError("响应头信号最多 50 条")
    headers = []
    for index, item in enumerate(raw_headers, 1):
        if not isinstance(item, dict):
            raise ValueError("headers 第 %d 项格式错误，应为 {name, value?, score?}" % index)
        header_name = item.get("name")
        if not isinstance(header_name, str) or not header_name.strip():
            raise ValueError("第 %d 个响应头信号缺少 name" % index)
        header_name = header_name.strip().lower()
        if len(header_name) > 128:
            raise ValueError("响应头名称过长（第 %d 项）" % index)
        header_value = item.get("value")
        if header_value is None or header_value == "":
            header_value = None
        elif isinstance(header_value, (str, int, float)) and not isinstance(header_value, bool):
            header_value = str(header_value).strip() or None
            if header_value is not None and len(header_value) > 200:
                raise ValueError("响应头匹配值过长（第 %d 项）" % index)
        else:
            raise ValueError("响应头 value 必须是字符串或 null（第 %d 项）" % index)
        headers.append({
            "name": header_name,
            "value": header_value,
            "score": _ruleScore(item.get("score"), "响应头", 2),
        })

    # -------- keywords --------
    if "keywords" in payload:
        raw_keywords = payload.get("keywords")
    elif base is not None:
        raw_keywords = base.get("keywords", [])
    else:
        raw_keywords = []
    if raw_keywords is None:
        raw_keywords = []
    if not isinstance(raw_keywords, list):
        raise ValueError("keywords 必须是数组")
    if len(raw_keywords) > 100:
        raise ValueError("关键词信号最多 100 条")
    keywords = []
    for index, item in enumerate(raw_keywords, 1):
        if isinstance(item, str):
            item = {"value": item, "score": 2}
        if not isinstance(item, dict):
            raise ValueError("keywords 第 %d 项格式错误，应为 {value, score?} 或字符串" % index)
        keyword = item.get("value")
        if not isinstance(keyword, str) or not keyword.strip():
            raise ValueError("第 %d 个关键词信号缺少 value" % index)
        keyword = keyword.strip()
        if len(keyword) > 200:
            raise ValueError("关键词过长（第 %d 项，最多 200 字符）" % index)
        keywords.append({
            "value": keyword,
            "score": _ruleScore(item.get("score"), "关键词", 2),
        })

    # -------- status_codes --------
    if "status_codes" in payload:
        raw_status = payload.get("status_codes")
    elif base is not None:
        raw_status = base.get("status_codes", [])
    else:
        raw_status = []
    if raw_status is None:
        raw_status = []
    elif isinstance(raw_status, str):
        raw_status = [part.strip() for part in raw_status.split(",") if part.strip()]
    if not isinstance(raw_status, list):
        raise ValueError("status_codes 必须是整数数组")
    if len(raw_status) > 30:
        raise ValueError("状态码最多 30 个")
    status_codes = set()
    for item in raw_status:
        if isinstance(item, bool):
            raise ValueError("状态码必须是 100~599 的整数")
        try:
            code = int(item)
        except (TypeError, ValueError):
            raise ValueError("状态码必须是 100~599 的整数")
        if isinstance(item, float) and not item.is_integer():
            raise ValueError("状态码必须是 100~599 的整数")
        if not 100 <= code <= 599:
            raise ValueError("状态码需在 100~599 之间")
        status_codes.add(code)

    if not headers and not keywords:
        raise ValueError("规则至少需要一个响应头或关键词信号（仅状态码无法独立命中）")

    threshold = payload.get("threshold", base.get("threshold") if base else None)
    if threshold == "" or threshold is None:
        threshold = None
    else:
        if isinstance(threshold, bool):
            raise ValueError("threshold 必须是 1~20 的整数或留空使用全局阈值")
        try:
            threshold = int(threshold)
        except (TypeError, ValueError):
            raise ValueError("threshold 必须是 1~20 的整数或留空使用全局阈值")
        if not 1 <= threshold <= 20:
            raise ValueError("threshold 需在 1~20 之间，或留空使用全局阈值")

    return {
        "name": name,
        "title": title,
        "enabled": enabled,
        "headers": headers,
        "keywords": keywords,
        "status_codes": sorted(status_codes),
        "threshold": threshold,
    }


def _overrideParts(override):
    if not isinstance(override, dict):
        return {}, []
    builtin = override.get("builtin")
    custom = override.get("custom")
    return (builtin if isinstance(builtin, dict) else {},
            custom if isinstance(custom, list) else [])


def effectiveWafRuleEntries(override=None):
    """
    返回生效的 WAF 指纹条目列表（内置默认 + 内置覆盖 + 自定义规则）
    每个条目含 builtin / overridden / source 元数据，用于前端与 MCP 展示
    """
    builtin_override, custom_rules = _overrideParts(override)
    entries = []
    for default_rule in BUILTIN_RULES:
        base = serializeWafRule(default_rule)
        overridden = False
        raw = builtin_override.get(base["name"])
        if isinstance(raw, dict):
            try:
                data = normalizeWafRule(dict(raw, name=base["name"]), base=base)
                overridden = True
            except ValueError:
                data = base
        else:
            data = base
        entry = dict(data)
        entry.update({
            "builtin": True,
            "overridden": overridden,
            "source": "builtin_override" if overridden else "builtin",
        })
        entries.append(entry)

    seen = {entry["name"] for entry in entries}
    for raw in custom_rules:
        try:
            data = normalizeWafRule(raw)
        except ValueError:
            continue
        if data["name"] in seen:
            continue
        seen.add(data["name"])
        entry = dict(data)
        entry.update({"builtin": False, "overridden": False, "source": "custom"})
        entries.append(entry)
    return entries


def buildWafRules(override=None):
    """根据运行时覆盖构建 WafRule 对象列表（内置规则修改 + 自定义规则）"""
    result = []
    for entry in effectiveWafRuleEntries(override):
        result.append(WafRule(
            entry["name"],
            headers=[(h["name"], h["value"], h["score"]) for h in entry["headers"]],
            keywords=[(k["value"], k["score"]) for k in entry["keywords"]],
            status_codes=entry["status_codes"],
            title=entry["title"],
            enabled=entry["enabled"],
            threshold=entry["threshold"],
        ))
    return result


class WafDetector(object):
    """WAF 检测器"""

    def __init__(self, threshold=2, custom_headers=None, custom_keywords=None,
                 custom_status=None, rules=None):
        self.threshold = max(int(threshold), 1)
        self.rules = list(rules if rules is not None else BUILTIN_RULES)

        self.custom_headers = []
        for item in custom_headers or []:
            name, sep, value = str(item).partition(":")
            name = name.strip().lower()
            if not name:
                continue
            self.custom_headers.append((name, value.strip() if sep else None))

        self.custom_keywords = [
            str(item).strip().lower()
            for item in (custom_keywords or [])
            if str(item).strip()
        ]

        self.custom_status = set()
        for item in custom_status or []:
            try:
                self.custom_status.add(int(item))
            except (TypeError, ValueError):
                continue

    def detect(self, status, headers, body=b""):
        """
        检测 WAF

        Args:
            status: HTTP 状态码
            headers: [(name, value), ...]
            body: 响应体前缀（bytes）
        Returns:
            WafResult
        """
        if status in self.custom_status:
            return WafResult(True, "custom_status", 99, "status:%s" % status)

        header_map = normalizeHeaders(headers)
        body_text = decodeBody(body, headers)

        best = NO_WAF
        for rule in self.rules:
            if not getattr(rule, "enabled", True):
                continue
            rule_threshold = getattr(rule, "threshold", None)
            threshold = rule_threshold if rule_threshold is not None else self.threshold
            score, signals = rule.score(status, header_map, body_text)
            if score >= threshold and score > best.score:
                best = WafResult(True, rule.name, score, ", ".join(signals))

        custom_score = 0
        custom_signals = []
        for name, value_substr in self.custom_headers:
            matched, description = matchHeader(header_map, name, value_substr)
            if matched:
                custom_score += 10
                custom_signals.append(description)

        for keyword in self.custom_keywords:
            if keyword in body_text:
                custom_score += 10
                custom_signals.append("body:%s" % keyword)

        if custom_score and custom_score > best.score:
            best = WafResult(True, "custom", custom_score, ", ".join(custom_signals))

        return best
