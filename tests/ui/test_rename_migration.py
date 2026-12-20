"""Umstieg von „Blatt“ auf „PDFuchs“: Einstellungen und Stempel werden einmalig übernommen."""

from __future__ import annotations

from pdfuchs.ui import settings as st


def _old_install(base):
    old = base / "Blatt"
    (old / "stamps").mkdir(parents=True)
    (old / "settings.ini").write_text("[ui]\ntheme=light\n", encoding="utf-8")
    (old / "stamps" / "eigen.png").write_bytes(b"png")
    (old / "updates").mkdir()
    (old / "updates" / "Blatt-Setup-1.2.0.exe").write_bytes(b"x" * 10)
    return old


def test_migrates_settings_and_stamps_once(tmp_path):
    old = _old_install(tmp_path)
    new = tmp_path / "PDFuchs"
    assert st.migrate_legacy_config(old, new)
    assert (new / "settings.ini").read_text(encoding="utf-8").startswith("[ui]")
    assert (new / "stamps" / "eigen.png").read_bytes() == b"png"
    assert not (new / "updates").exists()  # alte Installer werden nicht mitkopiert
    assert old.exists()  # das Original bleibt unangetastet
    assert not st.migrate_legacy_config(old, new)  # nur einmal


def test_no_migration_without_old_settings(tmp_path):
    (tmp_path / "Blatt").mkdir()
    assert not st.migrate_legacy_config(tmp_path / "Blatt", tmp_path / "PDFuchs")
    assert not (tmp_path / "PDFuchs").exists()


def test_config_dir_migrates_from_appdata_and_notices_once(tmp_path, monkeypatch):
    monkeypatch.delenv("PDFUCHS_CONFIG_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    _old_install(tmp_path)
    d = st.config_dir()
    assert d == tmp_path / "PDFuchs"
    assert st.Settings().theme == "light"
    assert st.take_migration_notice() is True
    assert st.take_migration_notice() is False


def test_fresh_install_has_no_notice(tmp_path, monkeypatch):
    monkeypatch.delenv("PDFUCHS_CONFIG_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert st.config_dir() == tmp_path / "PDFuchs"
    assert st.take_migration_notice() is False
