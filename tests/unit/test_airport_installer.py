# -*- coding: utf-8 -*-
"""
-------------------------------------------------
   File Name：     test_airport_installer.py
   Description :   airport/installer.py 单元测试（mock 网络与平台，不依赖真实二进制）
   Author :        JHao
   date：          2026/12/11
-------------------------------------------------
   Change Activity:
                   2026/12/11: 新增
-------------------------------------------------
"""
__author__ = 'JHao'

import os
import zipfile
from unittest.mock import MagicMock, patch

import pytest

import airport.installer as installer_mod


# ----------------------------------------------------------------------
# 测试辅助
# ----------------------------------------------------------------------

def buildZip(path, members):
    """在 path 处创建一个包含指定成员的假 zip"""
    with zipfile.ZipFile(str(path), "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return str(path)


def downloadWritingZip(members, calls=None, failures=()):
    """返回一个 _download 桩：记录地址并把假 zip 写到 dest；failures 为失败地址前缀"""

    def fakeDownload(url, dest, timeout=installer_mod.DEFAULT_TIMEOUT):
        if calls is not None:
            calls.append(url)
        for prefix in failures:
            if url.startswith(prefix):
                raise RuntimeError("模拟下载失败")
        buildZip(dest, members)
        return dest

    return fakeDownload


# ----------------------------------------------------------------------
# platformAsset
# ----------------------------------------------------------------------

class TestPlatformAsset:

    @pytest.mark.parametrize("platformValue,machine,expected", [
        ("win32", "AMD64", ("windows", "amd64")),
        ("win32", "x86_64", ("windows", "amd64")),
        ("windows", "ARM64", ("windows", "arm64")),
        ("linux", "x86_64", ("linux", "amd64")),
        ("linux", "aarch64", ("linux", "arm64")),
        ("linux", "arm64", ("linux", "arm64")),
        ("darwin", "x86_64", ("darwin", "amd64")),
        ("darwin", "arm64", ("darwin", "arm64")),
    ])
    def test_supported_platforms(self, platformValue, machine, expected):
        with patch.object(installer_mod.sys, "platform", platformValue), \
             patch.object(installer_mod.platform, "machine", return_value=machine):
            assert installer_mod.platformAsset() == expected

    def test_unsupported_os(self):
        with patch.object(installer_mod.sys, "platform", "freebsd13"):
            with pytest.raises(RuntimeError, match="操作系统"):
                installer_mod.platformAsset()

    def test_unsupported_arch(self):
        with patch.object(installer_mod.sys, "platform", "linux"), \
             patch.object(installer_mod.platform, "machine", return_value="mips"):
            with pytest.raises(RuntimeError, match="架构"):
                installer_mod.platformAsset()


# ----------------------------------------------------------------------
# findSingbox
# ----------------------------------------------------------------------

class TestFindSingbox:

    def test_explicit_existing_path(self, tmp_path):
        binary = tmp_path / "sing-box"
        binary.write_bytes(b"bin")
        assert installer_mod.findSingbox(str(binary)) == str(binary)

    def test_explicit_missing_path(self, tmp_path):
        assert installer_mod.findSingbox(str(tmp_path / "missing")) == ""

    def test_find_in_tools_dir(self, tmp_path):
        root = tmp_path / "project"
        binary = root / "tools" / "sing-box" / "sing-box.exe"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"bin")

        with patch.object(installer_mod, "projectRoot", return_value=str(root)), \
             patch.object(installer_mod.shutil, "which", return_value=None):
            assert installer_mod.findSingbox() == str(binary)

    def test_find_in_tools_dir_without_extension(self, tmp_path):
        root = tmp_path / "project"
        binary = root / "tools" / "sing-box" / "sing-box"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"bin")

        with patch.object(installer_mod, "projectRoot", return_value=str(root)), \
             patch.object(installer_mod.shutil, "which", return_value=None):
            assert installer_mod.findSingbox() == str(binary)

    def test_find_in_path(self, tmp_path):
        with patch.object(installer_mod, "projectRoot", return_value=str(tmp_path / "none")), \
             patch.object(installer_mod.shutil, "which",
                          return_value="/usr/local/bin/sing-box"):
            found = installer_mod.findSingbox()
        assert found and found.endswith("sing-box")

    def test_not_found(self, tmp_path):
        with patch.object(installer_mod, "projectRoot", return_value=str(tmp_path / "none")), \
             patch.object(installer_mod.shutil, "which", return_value=None):
            assert installer_mod.findSingbox() == ""


# ----------------------------------------------------------------------
# 版本与下载地址
# ----------------------------------------------------------------------

class TestVersionAndUrls:

    def test_resolve_explicit_version(self):
        assert installer_mod._resolveVersion("1.2.3") == "1.2.3"
        assert installer_mod._resolveVersion("v1.2.3") == "1.2.3"

    def test_resolve_config_version(self, monkeypatch):
        monkeypatch.setenv("AIRPORT_SINGBOX_VERSION", "1.99.0")
        assert installer_mod._resolveVersion(None) == "1.99.0"

    def test_resolve_default_version(self, monkeypatch):
        monkeypatch.delenv("AIRPORT_SINGBOX_VERSION", raising=False)
        assert installer_mod._resolveVersion(None) == installer_mod.DEFAULT_VERSION

    def test_release_urls_order(self):
        urls = installer_mod._releaseUrls("1.14.9", "linux", "arm64")
        asset = ("https://github.com/SagerNet/sing-box/releases/download/"
                 "v1.14.9/sing-box-1.14.9-linux-arm64.zip")
        assert urls == [asset, "https://gh-proxy.com/" + asset,
                        "https://ghproxy.net/" + asset]


# ----------------------------------------------------------------------
# _download
# ----------------------------------------------------------------------

class TestDownload:

    def test_download_writes_file(self, tmp_path):
        dest = tmp_path / "asset.zip"
        response = MagicMock()
        response.status_code = 200
        response.iter_content.return_value = [b"abc", b"", b"def"]

        with patch("requests.get", return_value=response) as request:
            result = installer_mod._download("https://example.com/a.zip", str(dest), timeout=7)

        assert result == str(dest)
        assert dest.read_bytes() == b"abcdef"
        request.assert_called_once_with("https://example.com/a.zip",
                                        timeout=7, stream=True)
        response.close.assert_called_once()

    def test_download_http_error(self, tmp_path):
        dest = tmp_path / "asset.zip"
        response = MagicMock()
        response.status_code = 404

        with patch("requests.get", return_value=response):
            with pytest.raises(RuntimeError, match="HTTP"):
                installer_mod._download("https://example.com/a.zip", str(dest))

        response.close.assert_called_once()

    def test_download_closes_on_write_error(self, tmp_path):
        dest = tmp_path / "asset.zip"
        response = MagicMock()
        response.status_code = 200
        response.iter_content.side_effect = OSError("connection reset")

        with patch("requests.get", return_value=response):
            with pytest.raises(OSError):
                installer_mod._download("https://example.com/a.zip", str(dest))

        response.close.assert_called_once()


# ----------------------------------------------------------------------
# install
# ----------------------------------------------------------------------

class TestInstall:

    def test_install_success_from_github(self, tmp_path):
        target = tmp_path / "out"
        calls = []
        members = {"sing-box-1.14.9-windows-amd64/sing-box.exe": b"BIN"}

        with patch.object(installer_mod, "platformAsset",
                          return_value=("windows", "amd64")), \
             patch.object(installer_mod, "_download",
                          side_effect=downloadWritingZip(members, calls=calls)):
            result = installer_mod.install(version="1.14.9", targetDir=str(target))

        assert result == str(target / "sing-box.exe")
        assert (target / "sing-box.exe").read_bytes() == b"BIN"
        assert len(calls) == 1
        assert calls[0] == ("https://github.com/SagerNet/sing-box/releases/download/"
                            "v1.14.9/sing-box-1.14.9-windows-amd64.zip")

    def test_install_falls_back_to_gh_proxy(self, tmp_path):
        target = tmp_path / "out"
        calls = []
        members = {"pkg/sing-box.exe": b"BIN"}

        with patch.object(installer_mod, "platformAsset",
                          return_value=("windows", "amd64")), \
             patch.object(installer_mod, "_download",
                          side_effect=downloadWritingZip(members, calls=calls,
                                                         failures=("https://github.com/",))):
            result = installer_mod.install(version="1.14.9", targetDir=str(target))

        assert result
        assert len(calls) == 2
        assert calls[1].startswith("https://gh-proxy.com/https://github.com/")

    def test_install_falls_back_to_ghproxy_net(self, tmp_path):
        target = tmp_path / "out"
        calls = []
        members = {"pkg/sing-box.exe": b"BIN"}

        with patch.object(installer_mod, "platformAsset",
                          return_value=("windows", "amd64")), \
             patch.object(installer_mod, "_download",
                          side_effect=downloadWritingZip(
                              members, calls=calls,
                              failures=("https://github.com/", "https://gh-proxy.com/"))):
            result = installer_mod.install(version="1.14.9", targetDir=str(target))

        assert result
        assert len(calls) == 3
        assert calls[2].startswith("https://ghproxy.net/https://github.com/")

    def test_install_raises_when_all_mirrors_fail(self, tmp_path):
        calls = []

        def alwaysFail(url, dest, timeout=installer_mod.DEFAULT_TIMEOUT):
            calls.append(url)
            raise RuntimeError("network down")

        with patch.object(installer_mod, "platformAsset",
                          return_value=("linux", "amd64")), \
             patch.object(installer_mod, "_download", side_effect=alwaysFail):
            with pytest.raises(RuntimeError) as errorInfo:
                installer_mod.install(version="1.14.9",
                                      targetDir=str(tmp_path / "out"))

        assert len(calls) == 3
        message = str(errorInfo.value)
        assert "sing-box 安装失败" in message
        assert "github.com" in message
        assert "gh-proxy.com" in message
        assert "ghproxy.net" in message

    def test_install_invalid_zip_raises(self, tmp_path):
        def writeGarbage(url, dest, timeout=installer_mod.DEFAULT_TIMEOUT):
            with open(dest, "wb") as fp:
                fp.write(b"not a zip file")
            return dest

        with patch.object(installer_mod, "platformAsset",
                          return_value=("linux", "amd64")), \
             patch.object(installer_mod, "_download", side_effect=writeGarbage):
            with pytest.raises(RuntimeError, match="不是有效的 zip"):
                installer_mod.install(version="1.14.9",
                                      targetDir=str(tmp_path / "out"))

    def test_install_missing_binary_in_zip_raises(self, tmp_path):
        members = {"sing-box-1.14.9-linux-amd64/README.md": b"nothing"}

        with patch.object(installer_mod, "platformAsset",
                          return_value=("linux", "amd64")), \
             patch.object(installer_mod, "_download",
                          side_effect=downloadWritingZip(members)):
            with pytest.raises(RuntimeError, match="未找到 sing-box"):
                installer_mod.install(version="1.14.9",
                                      targetDir=str(tmp_path / "out"))

    def test_install_linux_binary_name(self, tmp_path):
        target = tmp_path / "out"
        members = {"sing-box-1.14.9-linux-amd64/sing-box": b"BIN"}

        with patch.object(installer_mod, "platformAsset",
                          return_value=("linux", "amd64")), \
             patch.object(installer_mod, "_download",
                          side_effect=downloadWritingZip(members)):
            result = installer_mod.install(version="1.14.9", targetDir=str(target))

        assert result == str(target / "sing-box")
        assert (target / "sing-box").read_bytes() == b"BIN"

    def test_install_default_target_dir(self, tmp_path):
        root = tmp_path / "project"
        members = {"pkg/sing-box.exe": b"BIN"}

        with patch.object(installer_mod, "projectRoot", return_value=str(root)), \
             patch.object(installer_mod, "platformAsset",
                          return_value=("windows", "amd64")), \
             patch.object(installer_mod, "_download",
                          side_effect=downloadWritingZip(members)):
            result = installer_mod.install(version="1.14.9")

        expected = os.path.join(str(root), "tools", "sing-box", "sing-box.exe")
        assert result == expected
        assert os.path.isfile(expected)

    def test_install_uses_configured_version(self, tmp_path, monkeypatch):
        monkeypatch.setenv("AIRPORT_SINGBOX_VERSION", "1.99.9")
        calls = []
        members = {"sing-box-1.99.9-windows-amd64/sing-box.exe": b"BIN"}

        with patch.object(installer_mod, "platformAsset",
                          return_value=("windows", "amd64")), \
             patch.object(installer_mod, "_download",
                          side_effect=downloadWritingZip(members, calls=calls)):
            installer_mod.install(targetDir=str(tmp_path / "out"))

        assert "v1.99.9" in calls[0]
