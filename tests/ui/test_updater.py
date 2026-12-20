from __future__ import annotations

import hashlib
from pathlib import Path

from pdfuchs.ui.updater import UpdateController


def test_controller_downloads_in_background(qtbot, update_server, tmp_path):
    payload = b"MZ" + b"u" * 50_000
    api = update_server("9.9.9", payload, hashlib.sha256(payload).hexdigest())
    ctl = UpdateController(api_url=api, target_dir=tmp_path / "upd")
    with qtbot.waitSignal(ctl.signals.downloaded, timeout=10000) as blocker:
        assert ctl.start(download=True)
    info, path = blocker.args
    assert info.version == "9.9.9"
    assert Path(path).read_bytes() == payload
    assert not ctl.busy
    ctl.shutdown()


def test_controller_reports_up_to_date(qtbot, update_server, tmp_path):
    api = update_server("0.0.1", b"x")
    ctl = UpdateController(api_url=api, target_dir=tmp_path / "upd")
    with qtbot.waitSignal(ctl.signals.checked, timeout=10000) as blocker:
        ctl.start()
    assert blocker.args == [None]
    ctl.shutdown()


def test_controller_failure_is_reported(qtbot, tmp_path):
    ctl = UpdateController(api_url="http://127.0.0.1:9/x", target_dir=tmp_path / "upd")
    with qtbot.waitSignal(ctl.signals.failed, timeout=20000):
        ctl.start()
    ctl.shutdown()
