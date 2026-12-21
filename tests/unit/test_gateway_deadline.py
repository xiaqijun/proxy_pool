# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_gateway_deadline.py
   Description :   网关单请求总时限与自适应超时测试
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增请求 deadline 测试
-------------------------------------------------
"""
__author__ = 'JHao'

import time
from unittest.mock import patch

from gateway.proxyGateway import (
    ProxyGateway,
    RequestHead,
    _REQUEST_BUDGET,
    _REQUEST_DEADLINE,
)


def _make_gateway(header_timeout=30, connect_timeout=10, retry=3):
    with patch("gateway.proxyGateway.ProxyHandler"):
        return ProxyGateway(
            host="127.0.0.1",
            port=0,
            strategy="random",
            auth="",
            retry=retry,
            connect_timeout=connect_timeout,
            header_timeout=header_timeout,
            monitor=False,
        )


class TestGatewayDeadline:

    def test_extract_request_budget_and_strip_header(self):
        head = RequestHead(
            b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n"
            b"X-ProxyPool-Timeout: 12.5\r\n\r\n"
        )
        assert ProxyGateway._extractRequestBudget(head) == 12.5
        assert head.getHeader("X-ProxyPool-Timeout") is None
        assert head.getHeader("Host") == "example.com"
        # 再次读取为 None（已被移除）
        assert ProxyGateway._extractRequestBudget(head) is None

    def test_extract_request_budget_invalid_and_clamped(self):
        def budget(value):
            head = RequestHead(
                ("GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n"
                 "X-ProxyPool-Timeout: %s\r\n\r\n" % value).encode("ascii")
            )
            return ProxyGateway._extractRequestBudget(head)

        assert budget("abc") is None
        assert budget("-1") is None
        assert budget("nan") is None
        assert budget("0.1") == 0.2
        assert budget("9999") == 300.0
        assert budget("30") == 30.0

    def test_header_timeout_shares_budget_across_retries(self):
        gateway = _make_gateway(header_timeout=30, connect_timeout=10, retry=3)
        assert gateway._headerTimeout() == 30.0
        assert gateway._connectTimeout() == 10.0

        budget_token = _REQUEST_BUDGET.set(30.0)
        deadline_token = _REQUEST_DEADLINE.set(time.monotonic() + 30.0)
        try:
            # 30s 总预算分 3 次尝试 → 每次约 9s（而不是 30s 一次耗尽预算）
            assert 8.5 <= gateway._headerTimeout() <= 9.1
            assert 9.5 <= gateway._connectTimeout() <= 10.1
        finally:
            _REQUEST_DEADLINE.reset(deadline_token)
            _REQUEST_BUDGET.reset(budget_token)

        # 小预算：单次尝试至少 2s，且不超过剩余总时限
        budget_token = _REQUEST_BUDGET.set(3.0)
        deadline_token = _REQUEST_DEADLINE.set(time.monotonic() + 3.0)
        try:
            assert 2.0 <= gateway._headerTimeout() <= 2.1
        finally:
            _REQUEST_DEADLINE.reset(deadline_token)
            _REQUEST_BUDGET.reset(budget_token)

        # 接近截止时间时剩余时间成为上限
        deadline_token = _REQUEST_DEADLINE.set(time.monotonic() + 0.5)
        try:
            assert 0.05 <= gateway._headerTimeout() <= 0.55
            assert 0.05 <= gateway._connectTimeout() <= 10.0
        finally:
            _REQUEST_DEADLINE.reset(deadline_token)

    def test_retry_count_affects_per_attempt_share(self):
        gateway = _make_gateway(header_timeout=30, retry=2)
        budget_token = _REQUEST_BUDGET.set(20.0)
        try:
            # 20 * 0.9 / 2 = 9s
            assert 8.9 <= gateway._headerTimeout() <= 9.1
        finally:
            _REQUEST_BUDGET.reset(budget_token)
