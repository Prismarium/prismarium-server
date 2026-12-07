"""Unit tests for app.py's reload routes — the smart POST /reload (backs
`prismarium reload-config`) and the new POST /reload/chat gap-fill.
"""

from unittest.mock import patch

from fastapi.testclient import TestClient

from prismarium.server.app import app
from prismarium.utils.config import PrismariumConfig

client = TestClient(app, client=("127.0.0.1", 12345))


def _fake_resources_ok(*a, **kw):
    return {"status": "reloaded", "pools": ["default"]}


def _fake_resources_unreachable(*a, **kw):
    return {"error": "connection refused"}


def test_reload_chat_rebuilds_chat_agent(monkeypatch):
    from prismarium.server import app as app_module

    calls = []
    monkeypatch.setattr(app_module, "_build_chat_agent", lambda *a, **kw: calls.append(1) or "agent")

    r = client.post("/reload/chat")
    assert r.status_code == 200
    assert calls == [1]
    assert app_module._chat_agent == "agent"


def test_reload_invalid_config_returns_422_and_leaves_active_config(monkeypatch, tmp_path):
    from prismarium.server import app as app_module

    bad = tmp_path / "bad.toml"
    bad.write_text('[analysis]\nsummary_length = "huge"\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(bad))
    applied = []
    monkeypatch.setattr(app_module, "_RELOAD_FNS", {k: lambda c, k=k: applied.append(k) for k in app_module._RELOAD_FNS})
    before = app_module._active_config

    with patch("prismarium.server.app.resource_lock.reload_resources", _fake_resources_ok) as _:
        r = client.post("/reload")
    assert r.status_code == 422 and "summary_length" in r.json()["detail"]
    assert app_module._active_config is before and applied == []


def test_reload_with_malformed_compute_pools_is_refused_and_applies_nothing(monkeypatch):
    from prismarium.server import app as app_module

    new = PrismariumConfig(vault_root="/somewhere/else")
    monkeypatch.setattr("prismarium.utils.config.ConfigLoader", lambda *a, **kw: type("L", (), {"config": new})())
    applied = []
    monkeypatch.setattr(app_module, "_RELOAD_FNS", {k: lambda c, k=k: applied.append(k) for k in app_module._RELOAD_FNS})

    rejected = {"error": "invalid [[compute_pools]]: KeyError('name')", "invalid": True}
    with patch("prismarium.server.app.resource_lock.reload_resources", lambda *a, **kw: rejected):
        r = client.post("/reload")
    assert r.status_code == 422 and "compute_pools" in r.json()["detail"]
    assert applied == []


def test_reload_no_changes_reports_empty(monkeypatch):
    from prismarium.server import app as app_module

    class _SameLoader:
        def __init__(self, *a, **kw):
            self.config = app_module._active_config

    monkeypatch.setattr("prismarium.utils.config.ConfigLoader", _SameLoader)
    monkeypatch.setattr(
        "prismarium.services.resource_lock.reload_resources", _fake_resources_ok
    )

    r = client.post("/reload")
    assert r.status_code == 200
    body = r.json()
    assert body["changed"] == []
    assert body["reloaded"] == []
    assert body["compute_pools_reloaded"] is True


def test_reload_single_section_change_calls_only_that_helper(monkeypatch):
    from prismarium.server import app as app_module

    new_config = app_module._active_config.model_copy(update={"vault_root": "/tmp/other-vault"})

    class _ChangedLoader:
        def __init__(self, *a, **kw):
            self.config = new_config

    calls = {"vault": 0, "zotero": 0, "chroma": 0, "chat": 0}
    monkeypatch.setattr("prismarium.utils.config.ConfigLoader", _ChangedLoader)
    monkeypatch.setattr(app_module, "_reload_vault", lambda *a, **kw: calls.__setitem__("vault", calls["vault"] + 1))
    monkeypatch.setattr(app_module, "_reload_zotero", lambda *a, **kw: calls.__setitem__("zotero", calls["zotero"] + 1))
    monkeypatch.setattr(app_module, "_reload_chroma", lambda *a, **kw: calls.__setitem__("chroma", calls["chroma"] + 1))
    monkeypatch.setattr(app_module, "_reload_chat", lambda *a, **kw: calls.__setitem__("chat", calls["chat"] + 1))
    monkeypatch.setitem(app_module._RELOAD_FNS, "vault_root", app_module._reload_vault)
    monkeypatch.setattr(
        "prismarium.services.resource_lock.reload_resources", _fake_resources_ok
    )

    r = client.post("/reload")
    assert r.status_code == 200
    body = r.json()
    assert body["changed"] == ["vault_root"]
    assert body["reloaded"] == ["vault_root"]
    assert calls == {"vault": 1, "zotero": 0, "chroma": 0, "chat": 0}


def test_reload_supervisor_unreachable_reports_false(monkeypatch):
    from prismarium.server import app as app_module

    class _SameLoader:
        def __init__(self, *a, **kw):
            self.config = app_module._active_config

    monkeypatch.setattr("prismarium.utils.config.ConfigLoader", _SameLoader)
    monkeypatch.setattr(
        "prismarium.services.resource_lock.reload_resources", _fake_resources_unreachable
    )

    r = client.post("/reload")
    assert r.status_code == 200
    assert r.json()["compute_pools_reloaded"] is False


def test_reload_vault_points_the_server_at_the_configured_vault(monkeypatch, tmp_path):
    from prismarium.server import app as app_module

    new_root = tmp_path / "other-vault"
    monkeypatch.setattr(app_module, "_resolve_vault_root", lambda: new_root)
    monkeypatch.setattr(app_module, "_vault", app_module._vault)    # restored afterwards
    r = client.post("/reload/vault")
    assert r.status_code == 200
    assert r.json() == {"status": "reloaded", "vault_root": str(new_root.resolve())}
    assert app_module._vault.root == new_root.resolve()


def test_reload_zotero_rebuilds_the_client_and_reports_its_state(monkeypatch):
    from unittest.mock import MagicMock

    from prismarium.integrations.zotero.client import ZoteroStatus
    from prismarium.server import app as app_module

    fresh = MagicMock()
    fresh.status.return_value = ZoteroStatus(mode="web-api", available=True, reachable=False)
    monkeypatch.setattr(app_module, "_build_zotero", lambda: fresh)
    monkeypatch.setattr(app_module, "_zotero", app_module._zotero)
    r = client.post("/reload/zotero")
    assert r.json() == {"status": "reloaded", "mode": "web-api", "available": True, "reachable": False}
    assert app_module._zotero is fresh


def test_reload_indexer_stops_the_old_client_and_starts_a_new_one(monkeypatch):
    from unittest.mock import MagicMock

    from prismarium.server import app as app_module

    old, new = MagicMock(), MagicMock()
    monkeypatch.setattr(app_module, "_indexer", old)
    monkeypatch.setattr(app_module, "KnowledgeGraphClient", lambda port=None: new)
    r = client.post("/reload/indexer")
    assert r.json() == {"status": "reloaded"}
    old.stop.assert_called_once_with()
    new.start.assert_called_once_with()
    assert app_module._indexer is new


def test_reload_chroma_stops_the_old_indexer_and_starts_a_new_one(monkeypatch):
    from unittest.mock import MagicMock

    from prismarium.server import app as app_module

    old, new = MagicMock(), MagicMock()
    monkeypatch.setattr(app_module, "_chroma", old)
    monkeypatch.setattr(app_module, "_build_chroma", lambda vault: new)
    r = client.post("/reload/chroma")
    assert r.json() == {"status": "reloaded"}
    old.stop.assert_called_once_with()
    new.start.assert_called_once_with()
    assert app_module._chroma is new
