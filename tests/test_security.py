"""Testes de seguranca da API web."""

import base64

import pytest
from fastapi.testclient import TestClient

from hyperdl.api import files as files_api
from hyperdl.api.app import app
from hyperdl.api.server import main as server_main
from hyperdl.settings import settings as settings_mgr

client = TestClient(app)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_mgr, "path", tmp_path / "settings.json")
    monkeypatch.setattr(files_api, "BASE_DIR", tmp_path)
    monkeypatch.setattr(files_api, "UPLOAD_DIR", tmp_path / "downloads" / "uploads")
    (tmp_path / "downloads").mkdir()
    (tmp_path / "separado").mkdir()
    return tmp_path


def test_download_rejects_internal_urls(isolated):
    for url in (
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/api/settings",
        "https://youtube.com.evil.example/x",
    ):
        r = client.post("/api/download", json={"urls": [url], "simulate": True})
        assert r.status_code == 422, url


def test_download_rejects_too_many_urls(isolated):
    urls = [f"https://youtu.be/{i}" for i in range(51)]
    assert client.post("/api/download", json={"urls": urls}).status_code == 422


def test_output_dir_must_stay_in_content_dirs(isolated):
    for bad in ("/tmp/fora", "../fora", "..\\fora", "app", "downloads/../hyperdl", "~/x"):
        r = client.post(
            "/api/download",
            json={"urls": ["https://youtu.be/abc"], "output_dir": bad, "simulate": True},
        )
        assert r.status_code == 422, bad
        r = client.put("/api/settings", json={"output_dir": bad})
        assert r.status_code == 422, bad


def test_split_rejects_bad_prefix_and_threshold(isolated):
    base = {"file": "downloads/a.mp3"}
    assert client.post("/api/split", json={**base, "prefix": "../../x"}).status_code == 422
    assert client.post(
        "/api/split", json={**base, "threshold": "-40dB,amovie=/etc/passwd"}
    ).status_code == 422


def test_split_input_restricted_to_content_dirs(isolated):
    (isolated / "segredo.mp3").write_bytes(b"x")
    r = client.post("/api/split", json={"file": "segredo.mp3"})
    assert r.status_code == 403


def test_playlist_items_validated(isolated):
    r = client.post(
        "/api/download",
        json={"urls": ["https://youtu.be/abc"], "playlist_items": "1;rm -rf /"},
    )
    assert r.status_code == 422


def test_file_listing_hides_app_files(isolated):
    (isolated / "settings.json").write_text("{}", encoding="utf-8")
    (isolated / "downloads" / "a.mp3").write_bytes(b"x")
    root = client.get("/api/files").json()["entries"]
    assert {e["name"] for e in root} == {"downloads", "separado"}
    assert client.get("/api/files", params={"rel": "hyperdl"}).status_code == 403
    sub = client.get("/api/files", params={"rel": "downloads"}).json()["entries"]
    assert [e["name"] for e in sub] == ["a.mp3"]
    assert sub[0]["path"] == "downloads/a.mp3"


def test_download_blocks_symlink_escape(isolated, tmp_path_factory):
    outside = tmp_path_factory.mktemp("fora") / "segredo.txt"
    outside.write_text("x", encoding="utf-8")
    link = isolated / "downloads" / "atalho.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks indisponiveis")
    r = client.get("/api/files/download", params={"path": "downloads/atalho.txt"})
    assert r.status_code == 403


def test_download_file_inside_content_dir(isolated):
    (isolated / "separado" / "x.mp3").write_bytes(b"abc")
    r = client.get("/api/files/download", params={"path": "separado/x.mp3"})
    assert r.status_code == 200 and r.content == b"abc"


def test_security_headers_present():
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_host_header_rejected_by_default():
    r = client.get("/api/health", headers={"host": "evil.example"})
    assert r.status_code == 400


def _basic(password: str) -> dict:
    raw = base64.b64encode(f"user:{password}".encode()).decode()
    return {"Authorization": f"Basic {raw}"}


def test_token_auth(monkeypatch):
    monkeypatch.setenv("HYPERDL_TOKEN", "segredo-de-teste")
    # O app e criado no import; o middleware le o token a cada requisicao.
    assert client.get("/api/health").status_code == 401
    assert client.get("/api/health", headers=_basic("errado")).status_code == 401
    ok = client.get("/api/health", headers=_basic("segredo-de-teste"))
    assert ok.status_code == 200
    assert client.get("/").status_code == 401
    assert "WWW-Authenticate" in client.get("/").headers


def test_server_refuses_remote_bind_without_token(monkeypatch, capsys):
    monkeypatch.delenv("HYPERDL_TOKEN", raising=False)
    assert server_main(["--host", "0.0.0.0"]) == 2
    assert "HYPERDL_TOKEN" in capsys.readouterr().err


def test_too_many_active_jobs(isolated, monkeypatch):
    from hyperdl.api import app as app_mod
    from hyperdl.api.jobs import JobManager

    monkeypatch.setattr(app_mod, "jobs", JobManager(max_active=1))
    app_mod.jobs.create("download")  # ocupa o unico slot ativo
    r = client.post(
        "/api/download", json={"urls": ["https://youtu.be/abc"], "simulate": True}
    )
    assert r.status_code == 429


def test_front_end_is_csp_strict():
    csp = client.get("/api/health").headers["content-security-policy"]
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    html = client.get("/").text
    assert " style=" not in html  # sem atributos style inline
    assert "<script>" not in html  # sem script inline
    js = client.get("/app.js").text
    assert 'style="' not in js  # barras usam CSSOM, nao style inline
    assert 'href="/fonts.css"' in html
    assert "data:font/woff2;base64," in client.get("/fonts.css").text
