from __future__ import annotations

import json
import threading
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Einstellungen nie ins echte %APPDATA% schreiben."""
    monkeypatch.setenv("PDFUCHS_CONFIG_DIR", str(tmp_path / "config"))


@pytest.fixture
def update_server(tmp_path):
    """Lokaler HTTP-Server, der eine GitHub-ähnliche Release-API ausliefert."""
    root = tmp_path / "www"
    root.mkdir()
    handler = partial(SimpleHTTPRequestHandler, directory=str(root))
    httpd = HTTPServer(("127.0.0.1", 0), handler)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    def publish(version: str, payload: bytes, sha: str | None = None, prerelease=False):
        name = f"PDFuchs-Setup-{version}.exe"
        (root / name).write_bytes(payload)
        assets = [{"name": name, "browser_download_url": f"{base}/{name}", "size": len(payload)}]
        if sha is not None:
            (root / f"{name}.sha256").write_text(f"{sha}  {name}\n")
            assets.append(
                {"name": f"{name}.sha256", "browser_download_url": f"{base}/{name}.sha256"}
            )
        release = {
            "tag_name": f"v{version}",
            "assets": assets,
            "body": "Neu",
            "html_url": f"{base}/rel",
            "prerelease": prerelease,
        }
        (root / "latest.json").write_text(json.dumps(release))
        return f"{base}/latest.json"

    yield publish
    httpd.shutdown()
