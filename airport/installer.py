# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     installer.py
   Description :   sing-box 下载安装（GitHub 直连 / gh-proxy 镜像）
   Author :        JHao
   date：          2026/12/11
-------------------------------------------------
   Change Activity:
                   2026/12/11: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

import os
import platform
import shutil
import sys
import tempfile
import zipfile

from airport import projectRoot

# 默认安装的 sing-box 版本（可在 setting.py / 环境变量中覆盖）
DEFAULT_VERSION = "1.14.9"
# 下载超时时间（秒）
DEFAULT_TIMEOUT = 120
# 依次尝试的下载地址前缀：GitHub 直连 -> gh-proxy.com -> ghproxy.net
MIRRORS = (
    "",
    "https://gh-proxy.com/",
    "https://ghproxy.net/",
)
# GitHub release 下载地址模板
RELEASE_URL = ("https://github.com/SagerNet/sing-box/releases/download/"
               "v{version}/sing-box-{version}-{os_name}-{arch}.zip")
# 下载后的临时文件后缀
TEMP_SUFFIX = ".zip"


def platformAsset():
    """
    返回当前平台对应的 sing-box release 资产标识

    :return: (osName, arch)，如 ("windows", "amd64")
    """
    if sys.platform.startswith("win"):
        osName = "windows"
    elif sys.platform.startswith("linux"):
        osName = "linux"
    elif sys.platform == "darwin":
        osName = "darwin"
    else:
        raise RuntimeError("sing-box 暂不支持当前操作系统: %s" % sys.platform)

    machine = str(platform.machine() or "").lower()
    if machine in ("x86_64", "amd64", "x64"):
        arch = "amd64"
    elif machine in ("aarch64", "arm64"):
        arch = "arm64"
    else:
        raise RuntimeError("sing-box 暂不支持当前 CPU 架构: %s" % (machine or "unknown"))

    return osName, arch


def findSingbox(path=""):
    """
    查找 sing-box 可执行文件

    :param path: 显式指定的路径；非空时只校验该路径是否存在
    :return: 绝对路径；找不到返回空字符串
    """
    path = str(path or "").strip()
    if path:
        absolute = os.path.abspath(path)
        return absolute if os.path.isfile(absolute) else ""

    root = projectRoot()
    candidates = [
        os.path.join(root, "tools", "sing-box", "sing-box.exe"),
        os.path.join(root, "tools", "sing-box", "sing-box"),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return os.path.abspath(candidate)

    found = shutil.which("sing-box")
    return os.path.abspath(found) if found else ""


def _resolveVersion(version=None):
    """解析待安装版本：显式版本 > 配置项 AIRPORT_SINGBOX_VERSION > 默认版本"""
    value = str(version or "").strip()
    if not value:
        try:
            from handler.configHandler import ConfigHandler

            value = str(getattr(ConfigHandler(), "airportSingboxVersion", "") or "").strip()
        except Exception:
            value = ""
    value = value.lstrip("vV")
    return value or DEFAULT_VERSION


def _releaseUrls(version, osName, arch):
    """生成按优先级排列的下载地址列表"""
    assetUrl = RELEASE_URL.format(version=version, os_name=osName, arch=arch)
    return [mirror + assetUrl for mirror in MIRRORS]


def _download(url, dest, timeout=DEFAULT_TIMEOUT):
    """
    下载 url 到本地 dest（独立函数，便于单元测试 mock）

    :param url: 下载地址
    :param dest: 本地文件路径
    :param timeout: 请求超时（秒）
    :return: dest
    """
    import requests

    response = requests.get(url, timeout=timeout, stream=True)
    try:
        status = getattr(response, "status_code", 200)
        if status != 200:
            raise RuntimeError("HTTP 状态码异常: %s" % status)
        with open(dest, "wb") as fp:
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if chunk:
                    fp.write(chunk)
    finally:
        try:
            response.close()
        except Exception:
            pass
    return dest


def _findMember(names, binaryName):
    """在 zip 文件列表中定位 sing-box 可执行文件成员"""
    for name in names:
        baseName = str(name).replace("\\", "/").rstrip("/").split("/")[-1].lower()
        if baseName == binaryName.lower():
            return name
    return None


def _extractBinary(zipPath, targetDir, binaryName):
    """
    从 zip 中解压 sing-box 可执行文件到 targetDir

    :return: 可执行文件绝对路径
    """
    targetPath = os.path.join(targetDir, binaryName)
    tempPath = targetPath + ".tmp"
    with zipfile.ZipFile(zipPath) as archive:
        member = _findMember(archive.namelist(), binaryName)
        if member is None:
            raise RuntimeError("zip 压缩包中未找到 %s" % binaryName)
        try:
            with archive.open(member) as source, open(tempPath, "wb") as dest:
                shutil.copyfileobj(source, dest, 1024 * 1024)
            os.replace(tempPath, targetPath)
        except Exception:
            if os.path.isfile(tempPath):
                try:
                    os.remove(tempPath)
                except OSError:
                    pass
            raise
    _makeExecutable(targetPath)
    return os.path.abspath(targetPath)


def _makeExecutable(path):
    """非 Windows 平台补充可执行权限"""
    if os.name == "nt":
        return
    try:
        os.chmod(path, 0o755)
    except OSError:
        pass


def install(version=None, targetDir=None, timeout=DEFAULT_TIMEOUT):
    """
    下载并安装 sing-box 到 tools/sing-box

    :param version: 版本号，None 时读取 AIRPORT_SINGBOX_VERSION
    :param targetDir: 安装目录，None 时使用 <项目根>/tools/sing-box
    :param timeout: 下载超时（秒）
    :return: 可执行文件绝对路径
    :raises RuntimeError: 所有下载地址均失败
    """
    osName, arch = platformAsset()
    version = _resolveVersion(version)
    binaryName = "sing-box.exe" if osName == "windows" else "sing-box"

    if targetDir:
        installDir = os.path.abspath(str(targetDir))
    else:
        installDir = os.path.join(projectRoot(), "tools", "sing-box")
    if not os.path.isdir(installDir):
        os.makedirs(installDir, exist_ok=True)

    urls = _releaseUrls(version, osName, arch)
    errors = []
    for url in urls:
        fileDescriptor, tempZip = tempfile.mkstemp(prefix="sing-box-", suffix=TEMP_SUFFIX)
        os.close(fileDescriptor)
        try:
            _download(url, tempZip, timeout=timeout)
            if not zipfile.is_zipfile(tempZip):
                raise RuntimeError("下载内容不是有效的 zip 文件")
            binaryPath = _extractBinary(tempZip, installDir, binaryName)
            return binaryPath
        except Exception as error:
            errors.append("%s -> %s" % (url, error))
        finally:
            try:
                os.remove(tempZip)
            except OSError:
                pass

    detail = "\n".join("  - %s" % item for item in errors) or "  (无可用下载地址)"
    raise RuntimeError(
        "sing-box 安装失败（版本 %s，平台 %s-%s），已尝试 %d 个下载地址：\n%s"
        % (version, osName, arch, len(urls), detail))
