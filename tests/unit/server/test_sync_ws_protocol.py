"""The /ws endpoint as a sync participant: what the server asks for, decides and sends, against a real vault in a
temporary directory (docs/dev/specs/sync.md, R7 to R12)."""
import json
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from prismarium.server import app as app_module
from prismarium.services.vault import VaultService
from prismarium.utils.text import content_hash

client = TestClient(app_module.app, client=("127.0.0.1", 12345))


@pytest.fixture
def vault(tmp_path, monkeypatch):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    monkeypatch.setattr(app_module, "_vault", v)
    monkeypatch.setattr(app_module, "_indexer", MagicMock())
    monkeypatch.setattr(app_module, "_client_baseline", {})
    return v


def _write(vault, rel, body):
    path = vault.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return path


def _entry(vault, rel):
    path = vault.root / rel
    return {"path": rel, "hash": content_hash(path.read_text()), "mtime": path.stat().st_mtime}


def _connect(cid="c1"):
    ws = client.websocket_connect(f"/ws?client_id={cid}")
    return ws


def _recv(ws, wait=3.0):
    """The next message, or a failed assertion when none comes (a plain receive would wait for ever)."""
    import queue
    import threading

    box: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: box.put(ws.receive_text()), daemon=True).start()
    try:
        return json.loads(box.get(timeout=wait))
    except queue.Empty:
        raise AssertionError("the server sent nothing") from None


# ── connecting ───────────────────────────────────────────────────────────────

def test_a_client_with_an_id_is_asked_for_its_manifest_at_once(vault):
    with _connect() as ws:
        assert _recv(ws) == {"type": "request_manifest"}


def test_a_client_without_an_id_is_not_asked_and_its_messages_are_ignored(vault):
    _write(vault, "notes/a.md", "a")
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "manifest_response", "files": []}))
        ws.send_text("not json")
        # nothing is sent back: a second client's request proves the socket is still healthy and unsolicited
        with _connect("other") as other:
            assert _recv(other) == {"type": "request_manifest"}
    assert (vault.root / "notes" / "a.md").exists()


def test_the_bearer_subprotocol_is_echoed_when_offered(vault):
    with client.websocket_connect("/ws?client_id=c1", subprotocols=["bearer", "token"]) as ws:
        assert ws.accepted_subprotocol == "bearer"


# ── the manifest exchange ────────────────────────────────────────────────────

def test_a_file_only_the_server_has_is_pushed_to_the_client(vault):
    _write(vault, "notes/server-only.md", "s")
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "manifest_response", "files": []}))
        assert _recv(ws) == {"type": "vault_change", "action": "sync_write", "path": "notes/server-only.md"}


def test_a_file_only_the_client_has_is_requested_from_it(vault):
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "manifest_response", "files": [
            {"path": "notes/client-only.md", "hash": "abc", "mtime": 1.0}]}))
        assert _recv(ws) == {"type": "request_file", "path": "notes/client-only.md"}


def test_identical_files_need_nothing_and_become_the_baseline(vault):
    _write(vault, "notes/same.md", "same")
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "manifest_response", "files": [_entry(vault, "notes/same.md")]}))
        ws.send_text(json.dumps({"type": "file_deleted", "path": "notes/other.md"}))
        assert _recv(ws) == {"type": "ack", "path": "notes/other.md"}      # the first message produced no decision to send
    assert app_module._client_baseline["c1"]["notes/same.md"][0] == content_hash("same")


def test_an_entry_that_fails_validation_is_ignored(vault):
    _write(vault, "notes/s.md", "s")
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "manifest_response", "files": [{"path": "x"}, "junk"]}))
        assert _recv(ws)["path"] == "notes/s.md"                           # decided as if the client had nothing


def test_a_file_the_client_deleted_since_the_baseline_is_deleted_on_the_server(vault):
    path = _write(vault, "notes/gone.md", "was there")
    app_module._client_baseline["c1"] = {"notes/gone.md": (content_hash("was there"), path.stat().st_mtime)}
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "manifest_response", "files": []}))
        ws.send_text(json.dumps({"type": "file_deleted", "path": "notes/zzz.md"}))
        assert _recv(ws)["type"] == "ack"
    assert not path.exists()
    assert "notes/gone.md" not in app_module._client_baseline["c1"]
    app_module._indexer.mark_stale.assert_called_with("notes/gone.md")


def test_a_deletion_on_the_server_is_sent_to_the_client_and_forgotten(vault):
    app_module._client_baseline["c1"] = {"notes/was-synced.md": (content_hash("x"), 1.0)}
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "manifest_response", "files": [
            {"path": "notes/was-synced.md", "hash": content_hash("x"), "mtime": 1.0}]}))
        assert _recv(ws) == {"type": "vault_change", "action": "sync_delete", "path": "notes/was-synced.md"}
    assert "notes/was-synced.md" not in app_module._client_baseline["c1"]


def test_with_no_baseline_nothing_is_ever_deleted_on_the_server(vault):
    path = _write(vault, "notes/keep.md", "keep")
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "manifest_response", "files": []}))
        assert _recv(ws)["action"] == "sync_write"
    assert path.exists()


def test_a_deletion_on_the_server_is_broadcast_to_the_other_clients_excluding_the_sender(vault, monkeypatch):
    path = _write(vault, "notes/gone.md", "was there")
    app_module._client_baseline["sender"] = {"notes/gone.md": (content_hash("was there"), path.stat().st_mtime)}
    sent = []
    monkeypatch.setattr(app_module, "broadcast", lambda event, exclude_client_id=None: sent.append((event, exclude_client_id)))
    with _connect("sender") as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "manifest_response", "files": []}))
        ws.send_text(json.dumps({"type": "file_deleted", "path": "notes/zzz.md"}))
        assert _recv(ws)["type"] == "ack"
    assert sent == [({"type": "vault_change", "action": "sync_delete", "path": "notes/gone.md"}, "sender")]


# ── live changes and acknowledgements ────────────────────────────────────────

def test_a_change_the_server_already_has_is_acknowledged_and_recorded(vault):
    _write(vault, "notes/live.md", "content")
    with _connect() as ws:
        _recv(ws)
        entry = _entry(vault, "notes/live.md")
        ws.send_text(json.dumps({"type": "file_changed", **entry}))
        assert _recv(ws) == {"type": "ack", "path": "notes/live.md"}
    assert app_module._client_baseline["c1"]["notes/live.md"] == (entry["hash"], entry["mtime"])


def test_a_change_the_server_does_not_have_is_requested(vault):
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "file_changed", "path": "notes/new.md", "hash": "h", "mtime": 2.0}))
        assert _recv(ws) == {"type": "request_file", "path": "notes/new.md"}


def test_a_deletion_of_a_file_the_server_no_longer_has_is_acknowledged_and_forgotten(vault):
    app_module._client_baseline["c1"] = {"notes/old.md": ("h", 1.0)}
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "file_deleted", "path": "notes/old.md"}))
        assert _recv(ws) == {"type": "ack", "path": "notes/old.md"}
    assert "notes/old.md" not in app_module._client_baseline["c1"]


def test_file_synced_records_the_agreed_state(vault):
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps({"type": "file_synced", "path": "notes/x.md", "hash": "hh", "mtime": 3.0}))
        ws.send_text(json.dumps({"type": "file_deleted", "path": "notes/y.md"}))
        assert _recv(ws)["type"] == "ack"
    assert app_module._client_baseline["c1"]["notes/x.md"] == ("hh", 3.0)


@pytest.mark.parametrize("message", [
    {"type": "file_changed", "path": "p"}, {"type": "file_changed", "hash": "h", "mtime": 1.0},
    {"type": "file_deleted"}, {"type": "file_synced"}, {"type": "unknown_kind"}, {},
])
def test_a_malformed_or_unknown_message_is_dropped_and_the_connection_survives(vault, message):
    with _connect() as ws:
        _recv(ws)
        ws.send_text(json.dumps(message))
        ws.send_text("this is not json")
        ws.send_text(json.dumps({"type": "file_deleted", "path": "notes/after.md"}))
        assert _recv(ws) == {"type": "ack", "path": "notes/after.md"}
