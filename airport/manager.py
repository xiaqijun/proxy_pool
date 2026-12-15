# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     manager.py
   Description :   sing-box 本地客户端管理器（机场订阅 -> 本地 mixed 端口）
   Author :        JHao
   date：          2026/12/11
-------------------------------------------------
   Change Activity:
                   2026/12/11: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

import atexit
import copy
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

from airport import projectRoot, safeNodeName
from handler.configHandler import ConfigHandler
from handler.logHandler import LogHandler

log = LogHandler("airport")

# 订阅拉取默认超时（秒），与 subscription.fetchSubscription 保持一致
SUBSCRIPTION_TIMEOUT = 15
# 停止 sing-box 时等待优雅退出的时间（秒）
STOP_WAIT_SECONDS = 5
# 端口探活轮询间隔（秒）
POLL_INTERVAL = 0.2
# 单次端口探活连接超时（秒）
PORT_CONNECT_TIMEOUT = 0.5
# 启动失败时打印的日志尾部字节数
LOG_TAIL_SIZE = 4096
# Windows 下隐藏控制台窗口标志（非 Windows 平台无此常量）
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
# 找不到 sing-box 时的安装提示
INSTALL_HINT = "python proxyPool.py airport --install"

# 进程级单例
_manager = None
_managerLock = threading.Lock()


def _getSubscriptionModule():
    """
    延迟导入 airport.subscription

    延迟导入可以让 manager 在解析器尚未安装/加载时不至于 import 失败，
    也便于单元测试直接 mock 本函数。
    """
    from airport import subscription

    return subscription


class AirportManager(object):
    """机场节点管理器：管理订阅缓存、sing-box 配置与进程生命周期"""

    def __init__(self, conf=None):
        self.conf = conf if conf is not None else ConfigHandler()
        self.log = log
        self._lock = threading.RLock()
        self._proc = None            # subprocess.Popen 句柄
        self._logHandle = None       # sing-box 日志文件句柄
        self._configText = None      # 上一次生成的配置文本（用于判断是否变化）
        self._nodes = []             # [{"name": str, "type": str, "port": int}]
        self._binary = ""            # 当前使用的 sing-box 可执行文件
        self._error = None
        self._atexitRegistered = False
        self._registerAtexit()

    # ------------------------------------------------------------------
    # 基础状态
    # ------------------------------------------------------------------

    def _registerAtexit(self):
        """注册退出清理，避免同一实例重复注册"""
        if self._atexitRegistered:
            return
        try:
            atexit.register(self.stop)
            self._atexitRegistered = True
        except Exception:
            pass

    def isEnabled(self):
        """机场功能是否开启（AIRPORT_ENABLED）"""
        try:
            return bool(getattr(self.conf, "airportEnabled", False))
        except Exception:
            return False

    def isRunning(self):
        """sing-box 进程是否存活"""
        proc = self._proc
        if proc is None:
            return False
        try:
            return proc.poll() is None
        except Exception:
            return False

    def start(self):
        """启动 sing-box（不强制刷新订阅，等价 sync(force=False)）"""
        return self.sync(force=False)

    # ------------------------------------------------------------------
    # 配置生成
    # ------------------------------------------------------------------

    @staticmethod
    def _nodeParts(node):
        """兼容 AirportNode 对象与 dict 形式，返回 (name, type, outbound)"""
        if isinstance(node, dict):
            return node.get("name"), node.get("type"), node.get("outbound")
        return (getattr(node, "name", None),
                getattr(node, "type", None),
                getattr(node, "outbound", None))

    def _basePort(self):
        try:
            return int(getattr(self.conf, "airportBasePort", 21001))
        except Exception:
            return 21001

    def _maxNodes(self):
        try:
            return max(int(getattr(self.conf, "airportMaxNodes", 20)), 1)
        except Exception:
            return 20

    def _logPath(self):
        return self._path("airportLogPath")

    def buildConfig(self, nodes):
        """
        根据机场节点生成 sing-box 配置

        每个节点对应一个监听 127.0.0.1:basePort+i 的 mixed 入站，
        route 规则把该入站流量路由到同编号的出站。

        :param nodes: List[AirportNode]
        :return: dict
        """
        basePort = self._basePort()
        maxNodes = self._maxNodes()
        inbounds = []
        outbounds = []
        rules = []

        for index, node in enumerate(list(nodes or [])[:maxNodes]):
            _, nodeType, outbound = self._nodeParts(node)
            if not isinstance(outbound, dict):
                continue
            outbound = copy.deepcopy(outbound)
            # 节点自带的 tag 会被本地编号覆盖，避免与其它出站冲突
            outbound.pop("tag", None)
            outbound["tag"] = "node-%d" % index
            if not outbound.get("type"):
                outbound["type"] = str(nodeType or "direct")

            inbounds.append({
                "type": "mixed",
                "tag": "in-%d" % index,
                "listen": "127.0.0.1",
                "listen_port": basePort + index,
            })
            outbounds.append(outbound)
            rules.append({
                "inbound": ["in-%d" % index],
                "outbound": "node-%d" % index,
            })

        # 未命中规则的流量直连，避免 sing-box 启动时报无可用出站
        outbounds.append({"type": "direct", "tag": "direct"})

        return {
            "log": {
                "level": "warn",
                "output": self._logPath(),
            },
            "inbounds": inbounds,
            "outbounds": outbounds,
            "route": {
                "rules": rules,
                "final": "direct",
            },
        }

    def _buildNodeInfo(self, nodes):
        """把节点转换为本地代理信息，供 getLocalProxies/status 使用"""
        basePort = self._basePort()
        result = []
        for index, node in enumerate(nodes):
            name, nodeType, _ = self._nodeParts(node)
            fallback = "node-%d" % (index + 1)
            result.append({
                "name": safeNodeName(name, fallback),
                "type": str(nodeType or ""),
                "port": basePort + index,
            })
        return result

    # ------------------------------------------------------------------
    # 订阅与同步
    # ------------------------------------------------------------------

    def sync(self, force=False):
        """
        刷新订阅、生成配置并启动/重启 sing-box（幂等、线程安全）

        :param force: 忽略缓存与配置比较，强制刷新并重启
        :return: bool 是否处于可用状态
        """
        with self._lock:
            if not self.isEnabled():
                if self.isRunning():
                    self.log.info("Airport - 机场功能已关闭，停止 sing-box")
                    self.stop()
                self._error = None
                return False
            # 前端修改订阅地址后强制重新拉取订阅
            subscriptionUrl = str(getattr(self.conf, "airportSubscriptionUrl", "") or "").strip()
            lastUrl = getattr(self, "_lastSubscriptionUrl", None)
            if lastUrl is None:
                self._lastSubscriptionUrl = subscriptionUrl
            elif subscriptionUrl != lastUrl:
                self._lastSubscriptionUrl = subscriptionUrl
                force = True
            try:
                subscriptionFile = self._path("airportSubscriptionFile")
                configPath = self._path("airportConfigPath")
                logPath = self._heartbeatPath()
                self._ensureDir(subscriptionFile)
                self._ensureDir(configPath)
                self._ensureDir(logPath)

                content = self._loadSubscription(force=force,
                                                 subscriptionFile=subscriptionFile)
                if content is None:
                    return False

                nodes = self._parseSubscription(content)
                if not nodes:
                    self._error = "订阅解析结果为空，请检查订阅地址/订阅文件是否有效"
                    self.log.error("Airport - %s" % self._error)
                    return False
                nodes = list(nodes)[:self._maxNodes()]

                config = self.buildConfig(nodes)
                configText = json.dumps(config, ensure_ascii=False, sort_keys=True)
                self._nodes = self._buildNodeInfo(nodes)

                # 配置未变化且进程存活时无需重启
                if not force and configText == self._configText and self.isRunning():
                    self._error = None
                    return True

                self._writeConfig(configPath, config)
                self._configText = configText

                if self.isRunning():
                    self.log.info("Airport - 配置有变化，重启 sing-box")
                    self.stop()
                return self._startProcess(configPath=configPath, logPath=logPath)
            except Exception as error:
                self._error = "同步机场订阅失败: %s" % error
                self.log.error("Airport - %s" % self._error)
                return False

    def _heartbeatPath(self):
        """兼容旧命名，返回日志文件路径"""
        return self._logPath()

    def _loadSubscription(self, force, subscriptionFile):
        """
        读取订阅内容：优先按需下载并缓存，失败时回退本地缓存

        :return: str 或 None（失败）
        """
        url = str(getattr(self.conf, "airportSubscriptionUrl", "") or "").strip()
        cached = bool(subscriptionFile) and os.path.isfile(subscriptionFile)

        if url and (force or not cached or self._cacheExpired(subscriptionFile)):
            try:
                subscriber = _getSubscriptionModule()
                content = subscriber.fetchSubscription(url)
                if isinstance(content, bytes):
                    content = content.decode("utf-8", "replace")
                content = content if isinstance(content, str) else ""
                if content.strip():
                    with open(subscriptionFile, "w", encoding="utf-8") as fp:
                        fp.write(content)
                    self.log.info("Airport - 订阅已刷新: %s" % subscriptionFile)
                    return content
                self.log.warning("Airport - 订阅下载内容为空，尝试使用本地缓存")
            except Exception as error:
                self.log.warning("Airport - 订阅下载失败(%s)，尝试使用本地缓存" % error)

        if cached:
            try:
                with open(subscriptionFile, "r", encoding="utf-8", errors="replace") as fp:
                    content = fp.read()
                if content.strip():
                    return content
                self._error = "订阅缓存文件为空: %s" % subscriptionFile
            except Exception as error:
                self._error = "读取订阅缓存失败: %s" % error
        elif not url:
            self._error = "未配置机场订阅地址，且本地订阅文件不存在: %s" % subscriptionFile
        else:
            self._error = "订阅下载失败，且本地无可用缓存: %s" % subscriptionFile

        self.log.error("Airport - %s" % self._error)
        return None

    def _parseSubscription(self, content):
        """调用订阅解析器，异常统一转换为 RuntimeError"""
        try:
            nodes = _getSubscriptionModule().parseSubscription(content)
        except Exception as error:
            raise RuntimeError("订阅解析失败: %s" % error)
        return list(nodes or [])

    def _cacheExpired(self, subscriptionFile):
        """订阅缓存是否超过 airportRefreshHours"""
        try:
            hours = float(getattr(self.conf, "airportRefreshHours", 12))
        except Exception:
            hours = 12
        if hours <= 0:
            return True
        try:
            age = time.time() - os.path.getmtime(subscriptionFile)
        except OSError:
            return True
        return age > hours * 3600

    # ------------------------------------------------------------------
    # 进程生命周期
    # ------------------------------------------------------------------

    def _startProcess(self, configPath=None, logPath=None):
        """启动 sing-box 并等待所有本地端口就绪"""
        configPath = configPath or self._path("airportConfigPath")
        logPath = logPath or self._logPath()

        if not configPath or not os.path.isfile(configPath):
            self._error = "sing-box 配置文件不存在: %s" % configPath
            self.log.error("Airport - %s" % self._error)
            return False

        binary = self._findBinary()
        if not binary:
            return False

        self.stop()
        self._ensureDir(logPath)
        try:
            self._logHandle = open(logPath, "ab")
        except Exception as error:
            self._logHandle = None
            self._error = "打开 sing-box 日志文件失败: %s" % error
            self.log.error("Airport - %s" % self._error)
            return False

        kwargs = {
            "stdin": subprocess.DEVNULL,
            "stdout": self._logHandle,
            "stderr": subprocess.STDOUT,
        }
        if self._isWindows():
            kwargs["creationflags"] = CREATE_NO_WINDOW

        try:
            self._proc = subprocess.Popen([binary, "run", "-c", configPath], **kwargs)
        except Exception as error:
            self._proc = None
            self._closeLogHandle()
            self._error = "启动 sing-box 失败: %s（可运行 `%s` 重新安装）" % (error, INSTALL_HINT)
            self.log.error("Airport - %s" % self._error)
            return False

        self._binary = binary
        if self._waitPortsReady():
            self._error = None
            self.log.info("Airport - sing-box 已启动: pid=%s nodes=%d" % (
                self._proc.pid, len(self._nodes)))
            return True

        self._error = "sing-box 启动后端口未就绪（端口 %s，详见日志 %s）" % (
            self._portsText(), logPath)
        self.log.error("Airport - %s\n%s" % (self._error, self._tailLog(logPath)))
        self.stop()
        return False

    def _waitPortsReady(self):
        """轮询本地端口，直到全部可连接或超时/进程退出"""
        ports = [item["port"] for item in self._nodes]
        if not ports:
            return self.isRunning()

        try:
            startTimeout = float(getattr(self.conf, "airportStartTimeout", 15))
        except Exception:
            startTimeout = 15.0
        timeout = max(startTimeout, 0.1)
        deadline = time.time() + timeout

        pending = list(ports)
        while pending:
            if not self.isRunning():
                return False
            for port in list(pending):
                if self._portReady(port):
                    pending.remove(port)
            if not pending:
                return True
            if time.time() >= deadline:
                return False
            time.sleep(POLL_INTERVAL)
        return True

    @staticmethod
    def _portReady(port):
        """本地端口是否可建立 TCP 连接"""
        try:
            connection = socket.create_connection(
                ("127.0.0.1", port), timeout=PORT_CONNECT_TIMEOUT)
        except OSError:
            return False
        try:
            connection.close()
        except OSError:
            pass
        return True

    def _portsText(self):
        return ",".join(str(item["port"]) for item in self._nodes) or "-"

    def _findBinary(self):
        """
        定位 sing-box 可执行文件

        1) AIRPORT_SINGBOX_PATH 非空时必须存在；
        2) 否则依次查找 tools/sing-box/sing-box.exe、tools/sing-box/sing-box；
        3) 最后查找 PATH 中的 sing-box。
        """
        configured = str(getattr(self.conf, "airportSingboxPath", "") or "").strip()
        if configured:
            if os.path.isfile(configured):
                return os.path.abspath(configured)
            self._error = "sing-box 可执行文件不存在: %s（可运行 `%s` 重新安装）" % (
                configured, INSTALL_HINT)
            self.log.error("Airport - %s" % self._error)
            return ""

        root = projectRoot()
        candidates = [
            os.path.join(root, "tools", "sing-box", "sing-box.exe"),
            os.path.join(root, "tools", "sing-box", "sing-box"),
        ]
        for candidate in candidates:
            if os.path.isfile(candidate):
                return os.path.abspath(candidate)

        found = shutil.which("sing-box")
        if found:
            return os.path.abspath(found)

        self._error = "未找到 sing-box 可执行文件，请运行 `%s` 安装，或配置 AIRPORT_SINGBOX_PATH" % INSTALL_HINT
        self.log.error("Airport - %s" % self._error)
        return ""

    def stop(self):
        """停止 sing-box 进程并释放日志句柄（可重复调用）"""
        with self._lock:
            proc = self._proc
            self._proc = None
            if proc is not None:
                try:
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=STOP_WAIT_SECONDS)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            try:
                                proc.wait(timeout=STOP_WAIT_SECONDS)
                            except Exception:
                                pass
                except Exception as error:
                    self.log.warning("Airport - 停止 sing-box 失败: %s" % error)
            self._closeLogHandle()

    def _closeLogHandle(self):
        handle = self._logHandle
        self._logHandle = None
        if handle is not None:
            try:
                handle.close()
            except Exception:
                pass

    def restart(self):
        """重启 sing-box（配置不变时也重新拉起进程）"""
        with self._lock:
            if not self.isEnabled():
                self._error = "机场功能未启用，请设置 AIRPORT_ENABLED=true"
                return False
            configPath = self._path("airportConfigPath")
            self.stop()
            if self._configText is None and not os.path.isfile(configPath):
                # 从未同步过配置，退化为正常同步流程
                return self.sync(force=False)
            return self._startProcess(configPath=configPath, logPath=self._logPath())

    # ------------------------------------------------------------------
    # 对外信息
    # ------------------------------------------------------------------

    def getLocalProxies(self):
        """返回本地代理列表，sing-box 未运行时返回空列表"""
        with self._lock:
            if not self.isRunning():
                return []
            return [{
                "name": item["name"],
                "proxy": "127.0.0.1:%d" % item["port"],
            } for item in self._nodes]

    def status(self):
        """返回运行状态字典，任何情况下都不抛异常"""
        try:
            running = self.isRunning()
            pid = None
            if running and self._proc is not None:
                try:
                    pid = self._proc.pid
                except Exception:
                    pid = None
            return {
                "enabled": self.isEnabled(),
                "running": running,
                "nodes": len(self._nodes),
                "node_count": len(self._nodes),
                "node_names": [item["name"] for item in self._nodes],
                "local_proxies": self.getLocalProxies(),
                "subscription_file": self._path("airportSubscriptionFile"),
                "subscription_url_configured": bool(
                    str(getattr(self.conf, "airportSubscriptionUrl", "") or "").strip()),
                "config_path": self._path("airportConfigPath"),
                "singbox_path": self._binary or "",
                "base_port": self._basePort(),
                "max_nodes": self._maxNodes(),
                "pid": pid,
                "error": self._error,
            }
        except Exception as error:
            return {
                "enabled": False,
                "running": False,
                "nodes": 0,
                "node_count": 0,
                "local_proxies": [],
                "error": "读取机场状态失败: %s" % error,
            }

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    @staticmethod
    def _isWindows():
        return os.name == "nt" or sys.platform.startswith("win")

    def _path(self, name):
        """读取配置中的绝对路径；相对路径基于项目根目录补全"""
        value = getattr(self.conf, name, "") or ""
        value = str(value).strip()
        if not value:
            return ""
        if not os.path.isabs(value):
            value = os.path.join(projectRoot(), value)
        return os.path.normpath(value)

    @staticmethod
    def _ensureDir(filePath):
        """确保文件所在目录存在"""
        if not filePath:
            return
        directory = os.path.dirname(os.path.abspath(filePath))
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)

    @staticmethod
    def _writeConfig(configPath, config):
        """把配置写入 json 文件"""
        AirportManager._ensureDir(configPath)
        tmpPath = configPath + ".tmp"
        with open(tmpPath, "w", encoding="utf-8") as fp:
            json.dump(config, fp, ensure_ascii=False, indent=2)
            fp.write("\n")
        os.replace(tmpPath, configPath)

    @staticmethod
    def _tailLog(logPath, size=LOG_TAIL_SIZE):
        """读取日志文件尾部，用于启动失败时定位原因"""
        try:
            if not logPath or not os.path.isfile(logPath):
                return ""
            with open(logPath, "rb") as fp:
                try:
                    fp.seek(-size, os.SEEK_END)
                except OSError:
                    fp.seek(0)
                data = fp.read()
            return data.decode("utf-8", "replace").strip()
        except Exception:
            return ""


def getManager():
    """获取进程级 AirportManager 单例（线程安全）"""
    global _manager
    if _manager is None:
        with _managerLock:
            if _manager is None:
                _manager = AirportManager()
    return _manager


def resetManager():
    """测试/重载用：停止并清理 AirportManager 单例"""
    global _manager
    with _managerLock:
        manager, _manager = _manager, None
    if manager is not None:
        try:
            manager.stop()
        except Exception:
            pass
