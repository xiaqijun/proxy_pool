# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     __init__.py
   Description :   机场节点（订阅）与多级代理支持
   Author :        JHao
   date：          2026/12/11
-------------------------------------------------
   Change Activity:
                   2026/12/11: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

import os


def projectRoot():
    """项目根目录绝对路径"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def safeNodeName(name, fallback="node"):
    """清理节点名，避免影响 source 统计（source 会按 / 拆分）"""
    text = str(name or "").strip()
    if not text:
        return fallback
    for char in ("/", "\\", ":", "\r", "\n", "\t"):
        text = text.replace(char, "_")
    return text[:64]
