import hashlib
import os
import pytest
from utils.updater import version, select_release, safe_url, parse_hash, verify, install_files, REPO


def test_version_order():
    assert version("v0.1.10-build.1.1") > version("v0.1.6-build.99.1")
    assert version("v0.1.6-build.10.2") > version("v0.1.6-build.10.1")


def test_releases():
    tag = "v0.1.7-build.1.1"
    prefix = f"https://github.com/{REPO}/releases/download/{tag}/"
    data = {"tag_name": tag, "assets": [{"name": n, "browser_download_url": prefix+n, "size": 100} for n in ("Aimbot.exe", "SHA256SUMS.txt")]}
    assert select_release(data, "v0.1.6-build.2.1")[0] == tag
    assert select_release(data, tag) is None
    assert select_release(dict(data, prerelease=True), "v0.1.6-build.1.1") is None
    data["assets"][0]["browser_download_url"] = "https://example.com/Aimbot.exe"
    with pytest.raises(ValueError):
        select_release(data, "v0.1.6-build.1.1")


def test_url_and_hash():
    for url in ("http://github.com/x", "https://github.com.evil.test/x", "https://github.com@evil.test/x"):
        with pytest.raises(ValueError):
            safe_url(url)
    assert safe_url("https://release-assets.githubusercontent.com/a")
    digest = "a" * 64
    assert parse_hash((digest.upper() + "  Aimbot.exe\n").encode()) == digest
    with pytest.raises(ValueError):
        parse_hash(b"invalid")


def test_install_and_preserve(tmp_path):
    target = tmp_path / "Aimbot.exe"
    staged = tmp_path / "new.exe"
    config = tmp_path / "settings.json"
    target.write_bytes(b"old")
    staged.write_bytes(b"new")
    config.write_bytes(b"settings")
    digest = hashlib.sha256(b"new").hexdigest()
    backup = install_files(target, staged, digest)
    assert target.read_bytes() == b"new"
    assert backup.read_bytes() == b"old"
    assert config.read_bytes() == b"settings"


def test_bad_checksum_never_replaces(tmp_path):
    target = tmp_path / "Aimbot.exe"
    staged = tmp_path / "new.exe"
    target.write_bytes(b"old")
    staged.write_bytes(b"corrupted")
    with pytest.raises(ValueError):
        install_files(target, staged, "0"*64)
    assert target.read_bytes() == b"old"
    assert not target.with_name("Aimbot.exe.previous").exists()


def test_rollback(tmp_path, monkeypatch):
    target = tmp_path / "Aimbot.exe"
    staged = tmp_path / "new.exe"
    target.write_bytes(b"old")
    staged.write_bytes(b"new")
    real_replace = os.replace
    def replace(src, dst):
        if src == staged:
            raise OSError("simulated failure")
        return real_replace(src, dst)
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(OSError):
        install_files(target, staged, hashlib.sha256(b"new").hexdigest())
    assert target.read_bytes() == b"old"
