# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     mcpServer/stdioTransport.py
   Description :   MCP stdio 传输（换行分隔的 JSON-RPC 2.0）
   Author :        JHao
   date：          2026/12/21
-------------------------------------------------
   Change Activity:
                   2026/12/21: 新增 MCP stdio 传输
-------------------------------------------------
"""
__author__ = 'JHao'

import json
import sys

from mcpServer.core import McpServer, PARSE_ERROR


def _emit(output_stream, payload):
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str) + "\n"
    try:
        output_stream.write(text)
    except TypeError:
        output_stream.write(text.encode("utf-8"))
    output_stream.flush()


def runStdio(input_stream=None, output_stream=None):
    """MCP stdio 主循环；stdout 只输出 JSON-RPC 响应，日志写 stderr/文件"""
    server = McpServer()
    in_stream = input_stream if input_stream is not None else getattr(sys.stdin, "buffer", sys.stdin)
    out_stream = output_stream if output_stream is not None else getattr(sys.stdout, "buffer", sys.stdout)

    while True:
        try:
            raw = in_stream.readline()
        except KeyboardInterrupt:
            break
        if not raw:
            break
        if isinstance(raw, bytes):
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError:
                _emit(out_stream, server._errorResponse(None, PARSE_ERROR, "Parse error: invalid UTF-8"))
                continue
        else:
            line = raw
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except Exception:
            _emit(out_stream, server._errorResponse(None, PARSE_ERROR, "Parse error"))
            continue
        response = server.handle_message(message)
        if response is not None:
            _emit(out_stream, response)
