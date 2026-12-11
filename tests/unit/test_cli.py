# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_cli.py
   Description :   proxyPool CLI 单元测试
   Author :        JHao
   date：          2026/6/15
-------------------------------------------------
     Change Activity:
                     2026/06/15:
-------------------------------------------------
"""
__author__ = 'JHao'

import pytest
from unittest.mock import patch, MagicMock
from click.testing import CliRunner

from proxyPool import cli
from setting import VERSION


@pytest.fixture
def runner():
    return CliRunner()


class TestCli:

    def test_version_flag(self, runner):
        """--version 显示版本号"""
        result = runner.invoke(cli, ["--version"])
        assert result.exit_code == 0
        assert VERSION in result.output

    @patch("proxyPool.startScheduler")
    def test_schedule_command(self, mock_scheduler, runner):
        """schedule 命令调用 startScheduler"""
        result = runner.invoke(cli, ["schedule"])
        assert result.exit_code == 0
        mock_scheduler.assert_called_once()

    @patch("proxyPool.startServer")
    def test_server_command(self, mock_server, runner):
        """server 命令调用 startServer"""
        result = runner.invoke(cli, ["server"])
        assert result.exit_code == 0
        mock_server.assert_called_once()

    @patch("proxyPool.startGateway")
    def test_gateway_command(self, mock_gateway, runner):
        """gateway 命令调用 startGateway"""
        result = runner.invoke(cli, ["gateway"])
        assert result.exit_code == 0
        mock_gateway.assert_called_once()

    @patch("proxyPool.startAll")
    def test_all_command(self, mock_all, runner):
        """all 命令调用 startAll"""
        result = runner.invoke(cli, ["all"])
        assert result.exit_code == 0
        mock_all.assert_called_once()


    @patch("handler.configHandler.ConfigHandler")
    @patch("helper.fetch._discover_fetchers")
    def test_fetcher_command(self, mock_discover, mock_conf_cls, runner):
        """fetcher 命令输出启用的代理源列表"""
        mock_cls1 = MagicMock()
        mock_cls1.name = "proxiflyhttps"
        mock_cls1.protocol = "https"
        mock_cls2 = MagicMock()
        mock_cls2.name = "zloi"
        mock_cls2.protocol = "socks5"
        mock_discover.return_value = [mock_cls1, mock_cls2]
        mock_conf = MagicMock()
        mock_conf.fetcherExclude = []
        mock_conf_cls.return_value = mock_conf

        result = runner.invoke(cli, ["fetcher"])
        assert result.exit_code == 0
        assert "proxiflyhttps" in result.output
        assert "protocol=https" in result.output
        assert "zloi" in result.output


class TestAirportCli:
    """airport 子命令测试"""

    @staticmethod
    def _conf(**kwargs):
        conf = MagicMock()
        conf.airportEnabled = kwargs.get("enabled", False)
        conf.airportSubscriptionUrl = kwargs.get("url", "")
        conf.airportSubscriptionFile = kwargs.get("file", "/tmp/subscription.txt")
        conf.airportSingboxPath = kwargs.get("singbox_path", "")
        return conf

    @patch("airport.installer.findSingbox", return_value=None)
    @patch("handler.configHandler.ConfigHandler")
    def test_airport_status_disabled(self, mock_conf_cls, mock_find, runner):
        mock_conf_cls.return_value = self._conf(enabled=False)

        result = runner.invoke(cli, ["airport"])
        assert result.exit_code == 0
        assert "AIRPORT_ENABLED" in result.output
        assert "未安装" in result.output
        assert "AIRPORT_ENABLED = False" in result.output

    @patch("airport.installer.findSingbox", return_value="E:/tools/sing-box/sing-box.exe")
    @patch("handler.configHandler.ConfigHandler")
    def test_airport_status_enabled(self, mock_conf_cls, mock_find, runner):
        mock_conf_cls.return_value = self._conf(enabled=True, url="https://airport.example/sub")

        with patch("airport.manager.getManager") as mock_get_manager:
            mock_get_manager.return_value.status.return_value = {
                "running": True, "node_count": 3, "error": ""
            }
            result = runner.invoke(cli, ["airport"])

        assert result.exit_code == 0
        assert "running" in result.output
        assert "节点数" in result.output

    @patch("airport.installer.install", return_value="E:/tools/sing-box/sing-box.exe")
    @patch("airport.installer.findSingbox", return_value=None)
    @patch("handler.configHandler.ConfigHandler")
    def test_airport_install(self, mock_conf_cls, mock_find, mock_install, runner):
        mock_conf_cls.return_value = self._conf(enabled=False)

        result = runner.invoke(cli, ["airport", "--install"])
        assert result.exit_code == 0
        assert "已安装" in result.output
        mock_install.assert_called_once()

    @patch("airport.installer.findSingbox", return_value="E:/tools/sing-box/sing-box.exe")
    @patch("handler.configHandler.ConfigHandler")
    def test_airport_check(self, mock_conf_cls, mock_find, runner):
        mock_conf_cls.return_value = self._conf(enabled=True)

        with patch("airport.manager.getManager") as mock_get_manager:
            manager = mock_get_manager.return_value
            manager.sync.return_value = True
            manager.getLocalProxies.return_value = [
                {"name": "hk-01", "proxy": "127.0.0.1:21001"}
            ]
            result = runner.invoke(cli, ["airport", "--check"])

        assert result.exit_code == 0
        assert "hk-01" in result.output
        manager.sync.assert_called_once_with(force=True)
        manager.stop.assert_called_once()

    @patch("airport.installer.findSingbox", return_value="E:/tools/sing-box/sing-box.exe")
    @patch("handler.configHandler.ConfigHandler")
    def test_airport_sync_failure(self, mock_conf_cls, mock_find, runner):
        mock_conf_cls.return_value = self._conf(enabled=True)

        with patch("airport.manager.getManager") as mock_get_manager:
            manager = mock_get_manager.return_value
            manager.sync.return_value = False
            manager.getLocalProxies.return_value = []
            result = runner.invoke(cli, ["airport", "--sync"])

        assert result.exit_code == 0
        assert "失败" in result.output