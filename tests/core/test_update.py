from __future__ import annotations

import hashlib

import pytest

from pdfuchs.core.update import (
    UpdateError,
    check_for_update,
    cleanup_old_installers,
    download_update,
    is_newer,
    parse_release,
    parse_version,
)


def test_versions():
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert is_newer("1.0.0", "0.9.9")
    assert is_newer("v0.10.0", "0.9.0")
    assert not is_newer("1.0", "1.0.0")
    assert not is_newer("0.2.0", "0.3.0")
    with pytest.raises(ValueError):
        parse_version("abc")


def test_check_and_download(update_server, tmp_path):
    payload = b"MZ" + b"x" * 300_000
    api = update_server("9.9.9", payload, hashlib.sha256(payload).hexdigest())
    info = check_for_update("0.2.0", api)
    assert info is not None and info.version == "9.9.9"
    seen = []
    path = download_update(info, tmp_path / "dl", progress=lambda d, t: seen.append((d, t)))
    assert path.read_bytes() == payload
    assert seen[-1][0] == len(payload)
    # Zweiter Aufruf nutzt die fertige Datei
    assert download_update(info, tmp_path / "dl") == path


def test_up_to_date(update_server):
    api = update_server("0.2.0", b"x")
    assert check_for_update("0.2.0", api) is None


def test_prerelease_ignored(update_server):
    api = update_server("9.9.9", b"x", prerelease=True)
    assert check_for_update("0.2.0", api) is None


def test_bad_checksum_rejected(update_server, tmp_path):
    api = update_server("9.9.9", b"MZ payload", "0" * 64)
    info = check_for_update("0.2.0", api)
    with pytest.raises(UpdateError) as exc:
        download_update(info, tmp_path / "dl")
    assert "Prüfsumme" in exc.value.user_message
    assert not list((tmp_path / "dl").iterdir())


def test_cancel_download(update_server, tmp_path):
    api = update_server("9.9.9", b"x" * 1_000_000)
    info = check_for_update("0.2.0", api)
    with pytest.raises(UpdateError):
        download_update(info, tmp_path / "dl", cancelled=lambda: True)


def test_offline_gives_friendly_error():
    with pytest.raises(UpdateError) as exc:
        check_for_update("0.2.0", "http://127.0.0.1:9/latest.json")
    assert "Verbindung" in exc.value.user_message


def test_release_without_installer():
    assert parse_release({"tag_name": "v1.0.0", "assets": []}) is None


def test_cleanup(tmp_path):
    (tmp_path / "PDFuchs-Setup-1.0.0.exe").write_bytes(b"a")
    (tmp_path / "PDFuchs-Setup-1.1.0.exe").write_bytes(b"b")
    cleanup_old_installers(tmp_path, keep="PDFuchs-Setup-1.1.0.exe")
    assert [p.name for p in tmp_path.iterdir()] == ["PDFuchs-Setup-1.1.0.exe"]


def test_release_picks_pdfuchs_installer_not_legacy_copy():
    asset = "https://example.invalid/{}"
    data = {
        "tag_name": "v1.3.0",
        "assets": [
            {"name": n, "browser_download_url": asset.format(n), "size": 5}
            for n in (
                "Blatt-Setup-1.3.0.exe",
                "Blatt-Setup-1.3.0.exe.sha256",
                "PDFuchs-Setup-1.3.0.exe",
                "PDFuchs-Setup-1.3.0.exe.sha256",
            )
        ],
    }
    info = parse_release(data)
    assert info.installer_name == "PDFuchs-Setup-1.3.0.exe"
    assert info.sha256_url.endswith("PDFuchs-Setup-1.3.0.exe.sha256")
