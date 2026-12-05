"""Which cross-origin pages may call the API and web processes: the desktop shell, any localhost port, and the
origins listed in PRISMARIUM_CORS_EXTRA_ORIGINS."""
import pytest
from fastapi.testclient import TestClient

from prismarium.server import web_app
from prismarium.server.app import app
from prismarium.server.cors import extra_origins


def _preflight(client, origin):
    return client.options(
        "/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    ).headers.get("access-control-allow-origin")


@pytest.mark.parametrize("target", [app, web_app.app], ids=["api", "web"])
@pytest.mark.parametrize("origin", [
    "tauri://localhost", "http://localhost", "http://localhost:5173", "http://127.0.0.1:8766",
])
def test_the_desktop_shell_and_localhost_pages_are_allowed(target, origin):
    assert _preflight(TestClient(target, client=("127.0.0.1", 1)), origin) == origin


@pytest.mark.parametrize("target", [app, web_app.app], ids=["api", "web"])
@pytest.mark.parametrize("origin", [
    "http://evil.example", "https://localhost", "http://localhost.evil.example", "http://192.168.1.5:8766",
])
def test_other_pages_are_not_allowed(target, origin):
    assert _preflight(TestClient(target, client=("127.0.0.1", 1)), origin) is None


def test_extra_origins_come_from_a_comma_separated_variable(monkeypatch):
    monkeypatch.setenv("PRISMARIUM_CORS_EXTRA_ORIGINS", " http://a.example:8766 , https://b.example ,, ")
    assert extra_origins() == ["http://a.example:8766", "https://b.example"]


def test_there_are_no_extra_origins_by_default(monkeypatch):
    monkeypatch.delenv("PRISMARIUM_CORS_EXTRA_ORIGINS", raising=False)
    assert extra_origins() == []


def test_a_listed_extra_origin_is_allowed_by_an_app_built_with_it(monkeypatch):
    import importlib

    monkeypatch.setenv("PRISMARIUM_CORS_EXTRA_ORIGINS", "http://lan.example:8766")
    reloaded = importlib.reload(web_app)
    try:
        assert _preflight(TestClient(reloaded.app, client=("127.0.0.1", 1)), "http://lan.example:8766") == "http://lan.example:8766"
    finally:
        monkeypatch.delenv("PRISMARIUM_CORS_EXTRA_ORIGINS")
        importlib.reload(web_app)
