# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_airport_manager.py
   Description :   airport/manager.py 单元测试（全部 mock，不依赖真实 sing-box）
   Author :        JHao
   date：          2026/12/11
-------------------------------------------------
   Change Activity:
                   2026/12/11: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

import json
import os
import subprocess
import time
import types
from unittest.mock import MagicMock, patch

import pytest

import airport.manager as manager_mod
from airport.manager import AirportManager, getManager, resetManager


# ----------------------------------------------------------------------
# 测试辅助
# ----------------------------------------------------------------------

class FakeConf(object):
    """机场配置桩对象，字段与 ConfigHandler 的 airport* LazyProperty 对齐"""

    def __init__(self, tmp_path, **overrides):
        self.airportEnabled = True
        self.airportSubscriptionUrl = ""
        self.airportSubscriptionFile = str(tmp_path / "data" / "subscription.txt")
        self.airportSingboxPath = ""
        self.airportSingboxVersion = "1.14.9"
        self.airportConfigPath = str(tmp_path / "data" / "sing-box.json")
        self.airportBasePort = 21001
        self.airportMaxNodes = 5
        self.airportRefreshHours = 12
        self.airportStartTimeout = 0.2
        self.airportLogPath = str(tmp_path / "data" / "sing-box.log")
        for key, value in overrides.items():
            setattr(self, key, value)


def makeNode(name, nodeType="shadowsocks", server="1.2.3.4", port=8388):
    """构造与 AirportNode 等价的轻量节点对象"""
    outbound = {
        "type": nodeType,
        "server": server,
        "server_port": port,
        "method": "aes-256-gcm",
        "password": "secret",
    }
    return types.SimpleNamespace(name=name, type=nodeType, outbound=outbound)


def makeSub(nodes=None, content="SUBSCRIPTION-CONTENT", fetchError=None):
    """构造 mock 的 airport.subscription 模块"""
    sub = MagicMock()
    if fetchError is not None:
        sub.fetchSubscription.side_effect = fetchError
    else:
        sub.fetchSubscription.return_value = content
    sub.parseSubscription.return_value = nodes if nodes is not None else [makeNode("node-a")]
    return sub


def writeCache(conf, content):
    """预置订阅缓存文件"""
    path = conf.airportSubscriptionFile
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as fp:
        fp.write(content)
    return path


def makeBinary(tmp_path):
    """创建一个假的 sing-box 可执行文件"""
    binary = tmp_path / "sing-box.exe"
    binary.write_bytes(b"fake-binary")
    return str(binary)


@pytest.fixture
def make_manager(tmp_path):
    """AirportManager 工厂，测试结束自动 stop 释放资源"""
    created = []

    def factory(**overrides):
        conf = FakeConf(tmp_path, **overrides)
        manager = AirportManager(conf=conf)
        manager.log = MagicMock()
        created.append(manager)
        return manager

    yield factory
    for manager in created:
        try:
            manager.stop()
        except Exception:
            pass


@pytest.fixture(autouse=True)
def clean_manager_singleton():
    """每个测试前后清理进程级单例"""
    resetManager()
    yield
    resetManager()


# ----------------------------------------------------------------------
# buildConfig
# ----------------------------------------------------------------------

class TestBuildConfig:

    def test_generates_inbound_outbound_and_route(self, make_manager):
        manager = make_manager()
        config = manager.buildConfig([makeNode("n1"), makeNode("n2")])

        assert [item["tag"] for item in config["inbounds"]] == ["in-0", "in-1"]
        for index, inbound in enumerate(config["inbounds"]):
            assert inbound["type"] == "mixed"
            assert inbound["listen"] == "127.0.0.1"
            assert inbound["listen_port"] == 21001 + index

        assert len(config["outbounds"]) == 3
        assert config["outbounds"][0]["tag"] == "node-0"
        assert config["outbounds"][1]["tag"] == "node-1"
        assert config["outbounds"][2] == {"type": "direct", "tag": "direct"}

        assert config["route"]["rules"] == [
            {"inbound": ["in-0"], "outbound": "node-0"},
            {"inbound": ["in-1"], "outbound": "node-1"},
        ]
        assert config["route"]["final"] == "direct"

        assert config["log"]["level"] == "warn"
        assert config["log"]["output"] == manager.conf.airportLogPath

    def test_outbound_is_deep_copied(self, make_manager):
        manager = make_manager()
        node = makeNode("n1")
        original = dict(node.outbound)

        manager.buildConfig([node])

        assert node.outbound == original
        assert "tag" not in node.outbound

    def test_existing_tag_is_replaced(self, make_manager):
        manager = make_manager()
        node = makeNode("n1")
        node.outbound["tag"] = "upstream-tag"

        config = manager.buildConfig([node])

        assert config["outbounds"][0]["tag"] == "node-0"

    def test_respects_max_nodes(self, make_manager):
        manager = make_manager(airportMaxNodes=2)
        nodes = [makeNode("n%d" % index) for index in range(4)]

        config = manager.buildConfig(nodes)

        assert len(config["inbounds"]) == 2
        assert len(config["outbounds"]) == 3
        assert [item["listen_port"] for item in config["inbounds"]] == [21001, 21002]

    def test_custom_base_port(self, make_manager):
        manager = make_manager(airportBasePort=23000)

        config = manager.buildConfig([makeNode("n1"), makeNode("n2")])

        assert config["inbounds"][0]["listen_port"] == 23000
        assert config["inbounds"][1]["listen_port"] == 23001

    def test_empty_nodes_only_direct(self, make_manager):
        manager = make_manager()

        config = manager.buildConfig([])

        assert config["inbounds"] == []
        assert config["outbounds"] == [{"type": "direct", "tag": "direct"}]
        assert config["route"]["rules"] == []

    def test_dict_nodes_supported(self, make_manager):
        manager = make_manager()
        node = {"name": "n1", "type": "trojan", "outbound": {"type": "trojan"}}

        config = manager.buildConfig([node])

        assert config["inbounds"][0]["tag"] == "in-0"
        assert config["outbounds"][0]["tag"] == "node-0"


# ----------------------------------------------------------------------
# 基础状态
# ----------------------------------------------------------------------

class TestBasicState:

    def test_disabled(self, make_manager):
        manager = make_manager(airportEnabled=False)
        assert manager.isEnabled() is False

    def test_default_conf_from_config_handler(self, monkeypatch):
        monkeypatch.delenv("AIRPORT_ENABLED", raising=False)
        manager = AirportManager()
        manager.log = MagicMock()
        try:
            assert manager.conf is not None
            assert manager.isEnabled() is False
        finally:
            manager.stop()

    def test_is_running_without_process(self, make_manager):
        assert make_manager().isRunning() is False

    def test_is_running_alive(self, make_manager):
        manager = make_manager()
        manager._proc = MagicMock()
        manager._proc.poll.return_value = None
        assert manager.isRunning() is True

    def test_is_running_exited(self, make_manager):
        manager = make_manager()
        manager._proc = MagicMock()
        manager._proc.poll.return_value = 1
        assert manager.isRunning() is False

    def test_start_calls_sync_without_force(self, make_manager):
        manager = make_manager()
        manager.sync = MagicMock(return_value=True)

        assert manager.start() is True
        manager.sync.assert_called_once_with(force=False)


# ----------------------------------------------------------------------
# sync：订阅缓存
# ----------------------------------------------------------------------

class TestSyncSubscription:

    def test_disabled_returns_false(self, make_manager):
        manager = make_manager(airportEnabled=False)
        sub = makeSub()
        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is False
        sub.fetchSubscription.assert_not_called()
        sub.parseSubscription.assert_not_called()

    def test_downloads_and_caches_subscription(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub")
        sub = makeSub(content="FRESH-CONTENT")
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True

        sub.fetchSubscription.assert_called_once()
        assert sub.fetchSubscription.call_args[0][0] == "https://airport.example/sub"
        sub.parseSubscription.assert_called_once_with("FRESH-CONTENT")
        with open(manager.conf.airportSubscriptionFile, encoding="utf-8") as fp:
            assert fp.read() == "FRESH-CONTENT"

    def test_fresh_cache_not_downloaded(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub")
        writeCache(manager.conf, "CACHED-CONTENT")
        sub = makeSub(nodes=[makeNode("n1")])
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True

        sub.fetchSubscription.assert_not_called()
        sub.parseSubscription.assert_called_once_with("CACHED-CONTENT")

    def test_expired_cache_downloaded(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub",
                               airportRefreshHours=1)
        cachePath = writeCache(manager.conf, "OLD")
        oldTime = time.time() - 7200
        os.utime(cachePath, (oldTime, oldTime))
        sub = makeSub(content="NEW")
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True

        sub.fetchSubscription.assert_called_once()
        with open(cachePath, encoding="utf-8") as fp:
            assert fp.read() == "NEW"

    def test_force_refreshes_fresh_cache(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub")
        writeCache(manager.conf, "CACHED")
        sub = makeSub(content="FORCED")
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync(force=True) is True

        sub.fetchSubscription.assert_called_once()
        sub.parseSubscription.assert_called_once_with("FORCED")

    def test_refresh_hours_zero_always_refreshes(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub",
                               airportRefreshHours=0)
        writeCache(manager.conf, "CACHED")
        sub = makeSub(content="NEW")
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True

        sub.fetchSubscription.assert_called_once()

    def test_download_failure_falls_back_to_cache(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub")
        writeCache(manager.conf, "CACHED")
        sub = makeSub(fetchError=RuntimeError("network down"))
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True

        sub.parseSubscription.assert_called_once_with("CACHED")
        assert manager.status()["error"] is None

    def test_download_failure_without_cache_returns_false(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub")
        sub = makeSub(fetchError=RuntimeError("network down"))

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is False
        assert "订阅下载失败" in manager.status()["error"]

    def test_no_url_and_no_cache_returns_false(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="")
        sub = makeSub()

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is False

        sub.parseSubscription.assert_not_called()
        assert "未配置机场订阅地址" in manager.status()["error"]

    def test_empty_download_and_no_cache_returns_false(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub")
        sub = makeSub(content="   ")

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is False

        assert manager.status()["error"] is not None

    def test_empty_parse_returns_false(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub")
        sub = makeSub(nodes=[])
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is False

        assert "订阅解析结果为空" in manager.status()["error"]
        manager._startProcess.assert_not_called()
        assert not os.path.isfile(manager.conf.airportConfigPath)

    def test_subscription_module_import_error_returns_false(self, make_manager):
        manager = make_manager()
        writeCache(manager.conf, "CACHED")
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule",
                          side_effect=ImportError("no module")):
            assert manager.sync() is False
        assert "同步机场订阅失败" in manager.status()["error"]


# ----------------------------------------------------------------------
# sync：配置写入与重启判断
# ----------------------------------------------------------------------

class TestSyncConfig:

    def test_writes_config_and_truncates_nodes(self, make_manager):
        manager = make_manager(airportMaxNodes=2)
        writeCache(manager.conf, "CACHED")
        nodes = [makeNode("n%d" % index) for index in range(4)]
        sub = makeSub(nodes=nodes, content="CACHED")
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True

        with open(manager.conf.airportConfigPath, encoding="utf-8") as fp:
            config = json.load(fp)
        assert len(config["inbounds"]) == 2
        assert len(config["outbounds"]) == 3
        assert manager.status()["nodes"] == 2

    def test_unchanged_config_and_running_skips_restart(self, make_manager):
        manager = make_manager()
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True
            manager.isRunning = MagicMock(return_value=True)
            assert manager.sync() is True

        assert manager._startProcess.call_count == 1

    def test_config_change_restarts_singbox(self, make_manager):
        manager = make_manager()
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")
        manager._startProcess = MagicMock(return_value=True)
        manager.stop = MagicMock()

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True
            manager.isRunning = MagicMock(return_value=True)
            sub.parseSubscription.return_value = [makeNode("n2", server="5.6.7.8")]
            assert manager.sync() is True

        manager.stop.assert_called_once()
        assert manager._startProcess.call_count == 2

    def test_force_restarts_even_if_config_same(self, make_manager):
        manager = make_manager()
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")
        manager._startProcess = MagicMock(return_value=True)
        manager.stop = MagicMock()

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True
            manager.isRunning = MagicMock(return_value=True)
            assert manager.sync(force=True) is True

        manager.stop.assert_called_once()
        assert manager._startProcess.call_count == 2

    def test_config_directories_created(self, make_manager):
        manager = make_manager()
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")
        manager._startProcess = MagicMock(return_value=True)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            assert manager.sync() is True

        assert os.path.isdir(os.path.dirname(manager.conf.airportConfigPath))
        assert os.path.isdir(os.path.dirname(manager.conf.airportLogPath))


# ----------------------------------------------------------------------
# 启动：binary 查找 / Popen / 端口探活
# ----------------------------------------------------------------------

class FakeProcess(object):
    """可配置的 Popen 桩"""

    def __init__(self, pollResult=None, pid=4321):
        self.pid = pid
        self._pollResult = pollResult

    def poll(self):
        return self._pollResult

    def terminate(self):
        self._pollResult = 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self._pollResult = -9


class TestStartProcess:

    def test_missing_configured_binary(self, make_manager, tmp_path):
        manager = make_manager(airportSingboxPath=str(tmp_path / "missing.exe"))
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub), \
             patch.object(manager_mod.subprocess, "Popen") as popen:
            assert manager.sync() is False

        popen.assert_not_called()
        assert "airport --install" in manager.status()["error"]

    def test_finds_binary_in_tools_dir(self, make_manager, tmp_path):
        manager = make_manager(airportSingboxPath="")
        root = tmp_path / "project"
        binary = root / "tools" / "sing-box" / "sing-box.exe"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"bin")

        with patch.object(manager_mod, "projectRoot", return_value=str(root)), \
             patch.object(manager_mod.shutil, "which", return_value=None):
            assert manager._findBinary() == str(binary)

    def test_finds_binary_in_path(self, make_manager):
        manager = make_manager(airportSingboxPath="")
        with patch.object(manager_mod, "projectRoot", return_value="Z:\\none"), \
             patch.object(manager_mod.shutil, "which",
                          return_value="/usr/local/bin/sing-box"):
            found = manager._findBinary()
        assert found and found.endswith("sing-box")

    def test_no_binary_anywhere(self, make_manager):
        manager = make_manager(airportSingboxPath="")
        with patch.object(manager_mod, "projectRoot", return_value="Z:\\none"), \
             patch.object(manager_mod.shutil, "which", return_value=None):
            assert manager._findBinary() == ""
        assert "airport --install" in manager._error

    def test_sync_start_success_path(self, make_manager, tmp_path):
        binary = makeBinary(tmp_path)
        manager = make_manager(airportSingboxPath=binary)
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1"), makeNode("n2")], content="CACHED")
        process = FakeProcess(pollResult=None)
        connection = MagicMock()

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub), \
             patch.object(manager_mod.subprocess, "Popen",
                          return_value=process) as popen, \
             patch.object(manager_mod.socket, "create_connection",
                          return_value=connection) as connect:
            assert manager.sync() is True

        command = popen.call_args[0][0]
        assert command == [os.path.abspath(binary), "run", "-c",
                           manager.conf.airportConfigPath]
        kwargs = popen.call_args[1]
        assert kwargs["stderr"] == subprocess.STDOUT
        assert connect.call_count == 2
        assert manager.isRunning() is True
        assert manager.getLocalProxies() == [
            {"name": "n1", "proxy": "127.0.0.1:21001"},
            {"name": "n2", "proxy": "127.0.0.1:21002"},
        ]
        manager.stop()

    def test_windows_creation_flags(self, make_manager, tmp_path):
        binary = makeBinary(tmp_path)
        manager = make_manager(airportSingboxPath=binary)
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")
        process = FakeProcess(pollResult=None)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub), \
             patch.object(manager_mod.subprocess, "Popen",
                          return_value=process) as popen, \
             patch.object(manager_mod.socket, "create_connection",
                          return_value=MagicMock()), \
             patch.object(AirportManager, "_isWindows", return_value=True):
            assert manager.sync() is True

        assert popen.call_args[1]["creationflags"] == manager_mod.CREATE_NO_WINDOW
        manager.stop()

    def test_port_not_ready_stops_process(self, make_manager, tmp_path):
        binary = makeBinary(tmp_path)
        manager = make_manager(airportSingboxPath=binary, airportStartTimeout=0.05)
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")
        process = FakeProcess(pollResult=None)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub), \
             patch.object(manager_mod.subprocess, "Popen", return_value=process), \
             patch.object(manager_mod.socket, "create_connection",
                          side_effect=OSError("refused")):
            assert manager.sync() is False

        assert manager.isRunning() is False
        assert "端口未就绪" in manager.status()["error"]
        manager.log.error.assert_called()

    def test_process_exits_early(self, make_manager, tmp_path):
        binary = makeBinary(tmp_path)
        manager = make_manager(airportSingboxPath=binary)
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")
        process = FakeProcess(pollResult=1)

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub), \
             patch.object(manager_mod.subprocess, "Popen", return_value=process), \
             patch.object(manager_mod.socket, "create_connection") as connect:
            assert manager.sync() is False

        connect.assert_not_called()
        assert manager._proc is None

    def test_popen_failure_returns_false(self, make_manager, tmp_path):
        binary = makeBinary(tmp_path)
        manager = make_manager(airportSingboxPath=binary)
        writeCache(manager.conf, "CACHED")
        sub = makeSub(nodes=[makeNode("n1")], content="CACHED")

        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub), \
             patch.object(manager_mod.subprocess, "Popen",
                          side_effect=OSError("cannot execute")):
            assert manager.sync() is False

        assert "启动 sing-box 失败" in manager.status()["error"]
        assert manager._logHandle is None

    def test_config_missing_returns_false(self, make_manager, tmp_path):
        binary = makeBinary(tmp_path)
        manager = make_manager(airportSingboxPath=binary)

        assert manager._startProcess(
            configPath=str(tmp_path / "no-config.json"),
            logPath=manager.conf.airportLogPath) is False

    def test_tail_log_returns_tail(self, tmp_path):
        logFile = tmp_path / "sing-box.log"
        logFile.write_text("line1\nline2\nline3\n", encoding="utf-8")
        tail = AirportManager._tailLog(str(logFile), size=7)
        assert tail.endswith("line3")
        assert AirportManager._tailLog(str(tmp_path / "missing.log")) == ""


# ----------------------------------------------------------------------
# stop / restart / atexit
# ----------------------------------------------------------------------

class TestStopRestart:

    def test_stop_terminates_and_closes_handle(self, make_manager):
        manager = make_manager()
        process = MagicMock()
        process.poll.return_value = None
        process.wait.return_value = 0
        handle = MagicMock()
        manager._proc = process
        manager._logHandle = handle

        manager.stop()

        process.terminate.assert_called_once()
        process.wait.assert_called_once_with(timeout=manager_mod.STOP_WAIT_SECONDS)
        handle.close.assert_called_once()
        assert manager._proc is None
        assert manager._logHandle is None

    def test_stop_kills_on_timeout(self, make_manager):
        manager = make_manager()
        process = MagicMock()
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("sing-box", 5)
        manager._proc = process

        manager.stop()

        process.terminate.assert_called_once()
        process.kill.assert_called_once()
        assert manager._proc is None

    def test_stop_without_process_is_safe(self, make_manager):
        manager = make_manager()
        manager.stop()
        manager.stop()

    def test_stop_already_exited_process(self, make_manager):
        manager = make_manager()
        process = MagicMock()
        process.poll.return_value = 0
        manager._proc = process

        manager.stop()

        process.terminate.assert_not_called()

    def test_atexit_registered_once(self, tmp_path):
        conf = FakeConf(tmp_path)
        with patch.object(manager_mod.atexit, "register") as register:
            manager = AirportManager(conf=conf)
            register.assert_called_once()
            manager._registerAtexit()
            assert register.call_count == 1
        manager.stop()

    def test_restart_restarts_existing_config(self, make_manager, tmp_path):
        manager = make_manager()
        configPath = manager.conf.airportConfigPath
        os.makedirs(os.path.dirname(configPath))
        with open(configPath, "w", encoding="utf-8") as fp:
            fp.write("{}")
        manager._configText = "{}"
        manager._nodes = [{"name": "n1", "type": "ss", "port": 21001}]
        manager.stop = MagicMock()
        manager._startProcess = MagicMock(return_value=True)

        assert manager.restart() is True
        manager.stop.assert_called_once()
        manager._startProcess.assert_called_once()

    def test_restart_without_config_syncs(self, make_manager):
        manager = make_manager()
        manager.sync = MagicMock(return_value=True)

        assert manager.restart() is True
        manager.sync.assert_called_once_with(force=False)

    def test_restart_disabled_returns_false(self, make_manager):
        manager = make_manager(airportEnabled=False)
        assert manager.restart() is False


# ----------------------------------------------------------------------
# getLocalProxies / status
# ----------------------------------------------------------------------

class TestLocalProxiesAndStatus:

    def test_get_local_proxies_requires_running(self, make_manager):
        manager = make_manager()
        manager._nodes = [{"name": "n1", "type": "ss", "port": 21001}]
        assert manager.getLocalProxies() == []

    def test_get_local_proxies_when_running(self, make_manager):
        manager = make_manager()
        manager._proc = MagicMock()
        manager._proc.poll.return_value = None
        manager._nodes = [
            {"name": "n1", "type": "ss", "port": 21001},
            {"name": "n2", "type": "vmess", "port": 21002},
        ]

        assert manager.getLocalProxies() == [
            {"name": "n1", "proxy": "127.0.0.1:21001"},
            {"name": "n2", "proxy": "127.0.0.1:21002"},
        ]

    def test_status_structure(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="https://airport.example/sub")
        status = manager.status()

        for key in ("enabled", "running", "nodes", "node_count",
                    "subscription_file", "config_path", "error"):
            assert key in status
        assert status["enabled"] is True
        assert status["running"] is False
        assert status["nodes"] == 0
        assert status["subscription_file"] == manager.conf.airportSubscriptionFile
        assert status["config_path"] == manager.conf.airportConfigPath
        assert status["subscription_url_configured"] is True
        assert status["error"] is None

    def test_status_after_failure(self, make_manager):
        manager = make_manager(airportSubscriptionUrl="")
        sub = makeSub()
        with patch.object(manager_mod, "_getSubscriptionModule", return_value=sub):
            manager.sync()
        assert manager.status()["error"]

    def test_status_never_raises(self, make_manager):
        class BrokenConf(object):
            def __getattr__(self, item):
                raise RuntimeError("broken conf")

        manager = AirportManager(conf=BrokenConf())
        manager.log = MagicMock()
        try:
            result = manager.status()
        finally:
            manager.stop()

        assert isinstance(result, dict)
        assert result["running"] is False
        assert "error" in result

    def test_status_reports_pid_when_running(self, make_manager):
        manager = make_manager()
        manager._proc = MagicMock()
        manager._proc.poll.return_value = None
        manager._proc.pid = 999
        status = manager.status()
        assert status["running"] is True
        assert status["pid"] == 999
        assert status["local_proxies"] == []


# ----------------------------------------------------------------------
# 单例
# ----------------------------------------------------------------------

class TestSingleton:

    def test_get_manager_returns_same_instance(self):
        first = getManager()
        second = getManager()
        assert first is second
        assert isinstance(first, AirportManager)

    def test_reset_manager_stops_and_clears(self):
        first = getManager()
        process = MagicMock()
        process.poll.return_value = None
        process.wait.return_value = 0
        first._proc = process

        resetManager()

        process.terminate.assert_called_once()
        second = getManager()
        assert second is not first

    def test_reset_manager_without_instance(self):
        resetManager()
        resetManager()
