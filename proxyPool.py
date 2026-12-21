# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     proxy_pool
   Description :   proxy pool 启动入口
   Author :        JHao
   date：          2020/6/19
-------------------------------------------------
   Change Activity:
                   2020/6/19:
-------------------------------------------------
"""
__author__ = 'JHao'

import click
from helper.launcher import startServer, startScheduler, startGateway, startAll
from setting import BANNER, VERSION

CONTEXT_SETTINGS = dict(help_option_names=['-h', '--help'])


@click.group(context_settings=CONTEXT_SETTINGS)
@click.version_option(version=VERSION)
def cli():
    """ProxyPool cli工具"""


@cli.command(name="schedule")
def schedule():
    """ 启动调度程序 """
    click.echo(BANNER)
    startScheduler()


@cli.command(name="server")
def server():
    """ 启动api服务 """
    click.echo(BANNER)
    startServer()


@cli.command(name="gateway")
def gateway():
    """ 启动稳定代理网关 """
    click.echo(BANNER)
    startGateway()


@cli.command(name="all")
def all():
    """ 同时启动API服务和代理网关 """
    click.echo(BANNER)
    startAll()


@cli.command(name="fetcher")
def fetcher():
    """ 查看启用的代理源 """
    from helper.fetch import _discover_fetchers
    from handler.configHandler import ConfigHandler
    conf = ConfigHandler()
    exclude = conf.fetcherExclude
    fetcher_classes = _discover_fetchers(exclude)
    click.echo("Active fetchers (%d):" % len(fetcher_classes))
    for cls in fetcher_classes:
        click.echo("  - %-16s protocol=%s" % (cls.name, getattr(cls, "protocol", "http")))
    if exclude:
        click.echo("\nExcluded: %s" % ", ".join(exclude))


@cli.command(name="airport")
@click.option("--install", "install_flag", is_flag=True,
              help="下载并安装 sing-box 到 tools/sing-box")
@click.option("--sync", "sync_flag", is_flag=True,
              help="强制刷新订阅并校验节点（命令执行完会停止 sing-box）")
@click.option("--check", "check_flag", is_flag=True,
              help="启动 sing-box 验证节点端口后停止")
@click.option("--version", "singbox_version", default=None,
              help="安装指定 sing-box 版本，例如 1.14.9")
def airport(install_flag, sync_flag, check_flag, singbox_version):
    """ 机场节点管理（安装 sing-box / 刷新订阅 / 检查节点） """
    from handler.configHandler import ConfigHandler
    from airport.installer import findSingbox

    conf = ConfigHandler()
    click.echo("AIRPORT_ENABLED : %s" % conf.airportEnabled)
    click.echo("订阅地址        : %s" % (conf.airportSubscriptionUrl or "(未配置)"))
    click.echo("订阅缓存        : %s" % conf.airportSubscriptionFile)
    click.echo("sing-box       : %s" % (findSingbox(conf.airportSingboxPath) or "(未安装)"))

    if install_flag:
        from airport.installer import install
        path = install(version=singbox_version)
        click.echo("sing-box 已安装: %s" % path)
        return

    if not conf.airportEnabled:
        click.echo("提示: AIRPORT_ENABLED = False，配置订阅地址并开启后生效")
        return

    from airport.manager import getManager
    manager = getManager()

    if sync_flag or check_flag:
        ok = manager.sync(force=True)
        click.echo("同步订阅: %s" % ("成功" if ok else "失败"))
        for item in manager.getLocalProxies():
            click.echo("  - %s -> %s" % (item.get("name"), item.get("proxy")))
        if check_flag:
            manager.stop()
        else:
            click.echo("提示: 单次 --sync 会随命令退出停止 sing-box；schedule 进程会保持其运行")
        return

    status = manager.status()
    click.echo("运行状态: %s" % ("running" if status.get("running") else "stopped"))
    click.echo("节点数  : %s" % status.get("node_count", 0))
    if status.get("error"):
        click.echo("错误信息: %s" % status["error"])


@cli.command(name="mcp")
@click.option("--transport", "transport", type=click.Choice(["stdio", "http"]), default="stdio",
              show_default=True, help="stdio：标准输入输出（本地 AI 客户端）；http：Streamable HTTP")
@click.option("--host", default="127.0.0.1", show_default=True, help="HTTP 监听地址（http 传输）")
@click.option("--port", type=int, default=5012, show_default=True, help="HTTP 监听端口（http 传输）")
def mcp(transport, host, port):
    """ 启动 MCP 服务（stdio / Streamable HTTP） """
    if transport == "stdio":
        # stdio 模式 stdout 只能输出 JSON-RPC 协议消息，不能打印横幅或日志
        from mcpServer.stdioTransport import runStdio
        runStdio()
        return
    click.echo(BANNER)
    from mcpServer.httpTransport import runHttp
    runHttp(host=host, port=port)


if __name__ == '__main__':
    cli()
