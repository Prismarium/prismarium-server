"""GET /status, GET /logs, GET /home, POST /render and GET /health, against a real vault in a temporary
directory and stand-ins for everything that would reach the network or the supervisor."""
import logging
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from prismarium.integrations.zotero.client import ZoteroStatus
from prismarium.server import app as app_module
from prismarium.server.log_setup import LogPaths
from prismarium.services.vault import VaultService
from prismarium.storage.models.chroma_models import ChromaStatus
from prismarium.storage.models.kg_models import KGStatus

client = TestClient(app_module.app, client=("127.0.0.1", 12345))


@pytest.fixture
def vault(tmp_path, monkeypatch):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    monkeypatch.setattr(app_module, "_vault", v)
    return v


@pytest.fixture
def parts(monkeypatch):
    """Healthy stand-ins for every part /status reads."""
    kg = MagicMock()
    kg.status.return_value = KGStatus(
        state="idle", sync_total=0, sync_done=0, current_file_chunks_done=0, current_file_chunks_total=0,
        chunk_duration_samples=0, dropped_chunks_total=0, dropped_chunks_recent=[],
    )
    chroma = MagicMock()
    chroma.status.return_value = ChromaStatus(chunks=0, files_indexed=0, model="m", provider="ollama")
    zotero = MagicMock()
    zotero.status.return_value = ZoteroStatus(mode="web-api", available=True, reachable=True)
    chat = MagicMock(provider="ollama", model="qwen", pool="local-ollama")
    chat.reachable.return_value = True
    chat.context_usage.return_value = (0, 1000)
    for name, value in (("_indexer", kg), ("_chroma", chroma), ("_zotero", zotero), ("_chat_agent", chat)):
        monkeypatch.setattr(app_module, name, value)
    monkeypatch.setattr(app_module.resource_lock, "status", lambda *a, **k: {"local": {"capacity": 1}})
    monkeypatch.setattr(app_module.resource_lock, "process_status", lambda *a, **k: {"api": {"alive": True}})
    monkeypatch.setattr(app_module.connectivity, "is_online", True, raising=False)
    return {"kg": kg, "chroma": chroma, "zotero": zotero, "chat": chat}


# ── /status ──────────────────────────────────────────────────────────────────

def test_status_reports_every_part(vault, parts):
    vault.create_note("A note")
    vault.create_chat("A chat")
    vault.create_source_from_citekey("smith2024", "A Paper", "b", zotero_key="K", authors=[], tags=[])
    body = client.get("/status").json()
    assert body["online"] is True
    assert body["config"]["ok"] is True
    assert body["vault"] == {"root": str(vault.root), "notes": 1, "sources": 1, "chats": 1, "streams": 0}
    assert body["knowledge_graph"]["state"] == "idle"
    assert body["chroma"]["model"] == "m"
    assert body["zotero"]["available"] is True
    assert body["llm_backend"] == {"provider": "ollama", "reachable": True}
    assert body["resources"] == {"local": {"capacity": 1}}
    assert body["processes"] == {"api": {"alive": True}}
    assert body["chat_config"] == {"provider": "ollama", "model": "qwen", "pool": "local-ollama"}


def test_status_counts_only_pending_and_running_jobs(vault, parts, monkeypatch):
    def job(status):
        return app_module.DedupJobState(status=status, dry_run=True, max_level=3, sensitivity="medium")

    monkeypatch.setattr(app_module, "_jobs", {
        "a": job("pending"), "b": job("running"), "c": job("done"), "d": job("error"),
    })
    assert client.get("/status").json()["pending_jobs"] == 2


def test_status_survives_a_vault_that_cannot_be_listed(vault, parts, monkeypatch):
    monkeypatch.setattr(vault, "list_nodes", MagicMock(side_effect=OSError("disk")))
    body = client.get("/status").json()
    assert body["vault"] == {"root": str(vault.root), "notes": 0, "sources": 0, "chats": 0, "streams": 0}


def test_status_survives_zotero_that_cannot_be_probed(vault, parts):
    parts["zotero"].status.side_effect = RuntimeError("no")
    assert client.get("/status").json()["zotero"] is None


def test_status_reports_an_unreachable_local_backend_when_the_probe_raises(vault, parts):
    parts["chat"].reachable.side_effect = RuntimeError("no")
    assert client.get("/status").json()["llm_backend"] == {"provider": "ollama", "reachable": False}


def test_status_has_no_backend_entry_for_a_cloud_provider(vault, parts):
    parts["chat"].provider = "openrouter"
    assert client.get("/status").json()["llm_backend"] is None
    parts["chat"].reachable.assert_not_called()


def test_status_gives_empty_resources_when_the_supervisor_cannot_be_reached(vault, parts, monkeypatch):
    monkeypatch.setattr(app_module.resource_lock, "status", lambda *a, **k: {})
    monkeypatch.setattr(app_module.resource_lock, "process_status", lambda *a, **k: {})
    body = client.get("/status").json()
    assert body["resources"] == {} and body["processes"] == {}


# ── /health ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("online", [True, False])
def test_health_reports_ok_and_the_online_flag(monkeypatch, online):
    monkeypatch.setattr(app_module.connectivity, "is_online", online, raising=False)
    assert client.get("/health").json() == {"status": "ok", "online": online}


# ── /logs ────────────────────────────────────────────────────────────────────

@pytest.fixture
def logs(tmp_path, monkeypatch):
    base = tmp_path / "logs"
    (base / "streams").mkdir(parents=True)
    paths = LogPaths(
        log_dir=base, server=base / "server.log", access=base / "access.log", maintenance=base / "maintenance.log",
        ollama=base / "ollama.log", activity=base / "activity.log", chroma=base / "chroma.log", kg=base / "kg.log",
        supervisor=base / "supervisor.log", streams_dir=base / "streams",
    )
    monkeypatch.setattr(app_module, "_LOG_PATHS", paths)
    return paths


@pytest.mark.parametrize("concern", ["server", "access", "maintenance", "ollama", "activity", "chroma", "kg", "supervisor"])
def test_logs_reads_the_file_for_each_concern(logs, concern):
    getattr(logs, concern).write_text(f"hello {concern}\n")
    body = client.get("/logs", params={"concern": concern}).json()
    assert body == {"path": str(getattr(logs, concern)), "lines": [f"hello {concern}"], "total": 1}


def test_logs_defaults_to_the_server_log_and_the_last_200_lines(logs):
    logs.server.write_text("\n".join(f"line {i}" for i in range(300)) + "\n")
    body = client.get("/logs").json()
    assert body["total"] == 300 and len(body["lines"]) == 200
    assert body["lines"][0] == "line 100" and body["lines"][-1] == "line 299"


def test_logs_returns_the_last_n_lines(logs):
    logs.server.write_text("a\nb\nc\nd\n")
    assert client.get("/logs", params={"n": 2}).json()["lines"] == ["c", "d"]


@pytest.mark.parametrize("n", [0, 5001])
def test_logs_n_must_be_between_1_and_5000(logs, n):
    assert client.get("/logs", params={"n": n}).status_code == 422


def test_logs_for_a_file_that_does_not_exist_yet_is_empty(logs):
    assert client.get("/logs", params={"concern": "kg"}).json()["lines"] == []


def test_logs_rejects_an_unknown_concern(logs):
    r = client.get("/logs", params={"concern": "nope"})
    assert r.status_code == 400 and "unknown concern" in r.json()["detail"]


def test_logs_for_a_stream_needs_its_slug(logs):
    assert client.get("/logs", params={"concern": "stream"}).status_code == 400


def test_logs_reads_one_streams_log(logs):
    (logs.streams_dir / "my-stream.log").write_text("ran\n")
    body = client.get("/logs", params={"concern": "stream", "slug": "my-stream"}).json()
    assert body["lines"] == ["ran"]


# ── the log files themselves ─────────────────────────────────────────────────

def test_configure_creates_the_log_files_and_keeps_the_access_log_separate(tmp_path, monkeypatch):
    from prismarium.server import log_setup

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setattr(log_setup, "_paths", None)
    paths = log_setup.configure()
    assert paths.log_dir == tmp_path / ".local" / "share" / "prismarium" / "logs"
    assert paths.streams_dir.is_dir()
    access = logging.getLogger("prismarium.access")
    assert access.propagate is False
    handler = access.handlers[0]
    assert (handler.maxBytes, handler.backupCount) == (5 * 1024 * 1024, 3)


def test_a_stream_logger_writes_to_its_own_rotating_file(tmp_path, monkeypatch):
    from prismarium.server import log_setup

    base = tmp_path / "logs"
    (base / "streams").mkdir(parents=True)
    monkeypatch.setattr(log_setup, "_paths", LogPaths(
        log_dir=base, server=base / "s", access=base / "a", maintenance=base / "m", ollama=base / "o",
        activity=base / "ac", chroma=base / "c", kg=base / "k", supervisor=base / "su", streams_dir=base / "streams",
    ))
    logger = log_setup.get_stream_logger("unique-stream-for-test")
    logger.setLevel(logging.INFO)
    logger.info("one run")
    for handler in logger.handlers:
        handler.flush()
    assert "one run" in (base / "streams" / "unique-stream-for-test.log").read_text()
    assert (logger.handlers[0].maxBytes, logger.handlers[0].backupCount) == (2 * 1024 * 1024, 5)


def test_the_access_log_records_method_path_status_and_milliseconds(caplog):
    with caplog.at_level(logging.INFO, logger="prismarium.access"):
        caplog.set_level(logging.INFO, logger="prismarium.access")
        logging.getLogger("prismarium.access").propagate = True
        try:
            client.get("/health")
        finally:
            logging.getLogger("prismarium.access").propagate = False
    lines = [r.getMessage() for r in caplog.records if r.name == "prismarium.access"]
    assert any(line.startswith("GET /health 200 ") and line.endswith("ms") for line in lines)


# ── /home ────────────────────────────────────────────────────────────────────

def test_home_renders_the_users_own_home_note_when_there_is_one(vault):
    (vault.default_dirs[app_module.NodeType.note] / "home.md").write_text("---\ntype: note\ntitle: Home\n---\n# My own start page\n")
    body = client.get("/home").json()
    assert "My own start page" in body["html"]
    assert body["slug"] == "home" and body["title"] == "Home"


def test_home_for_a_new_vault_invites_creating_a_note(vault):
    html = client.get("/home").json()["html"]
    assert "Welcome to Prismarium" in html and "Nothing yet" in html


def test_home_counts_and_lists_recent_notes_and_sources(vault):
    vault.create_note("First note")
    vault.create_source_from_citekey("smith2024", "A Paper", "b", zotero_key="K", authors=[], tags=[])
    html = client.get("/home").json()["html"]
    assert "Nothing yet" not in html
    assert "first-note" in html and "smith2024" in html


# ── /render and /chats ───────────────────────────────────────────────────────

def test_render_turns_markdown_into_sanitized_html_and_changes_nothing(vault):
    before = sorted(p.name for p in vault.root.rglob("*"))
    html = client.post("/render", json={"markdown": "# Title\n\n<script>x</script>"}).json()["html"]
    assert "Title" in html and "<script" not in html
    assert sorted(p.name for p in vault.root.rglob("*")) == before


def test_render_route_shows_a_citation_as_a_citation(vault):
    vault.create_source_from_citekey("smith2024", "A Paper", "b", zotero_key="K", authors=["J Smith"], tags=[])
    html = client.post("/render", json={"markdown": "As shown [[@smith2024]]."}).json()["html"]
    assert 'class="citation"' in html and 'href="#source:smith2024"' in html


def test_create_chat_titles_an_untitled_chat_with_the_date_and_time(vault, parts):
    chat = client.post("/chats", json={"title": "  "}).json()
    assert chat["title"].startswith("Chat — ")


# ── the web process: serving the built UI ────────────────────────────────────

def _static_client(tmp_path):
    from fastapi import FastAPI

    from prismarium.server.static import CleanUrlStaticFiles

    (tmp_path / "foo.html").write_text("<p>foo page</p>")
    (tmp_path / "index.html").write_text("<p>index page</p>")
    (tmp_path / "style.css").write_text("body{}")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "bar.html").write_text("<p>bar page</p>")
    app = FastAPI()
    app.mount("/app", CleanUrlStaticFiles(directory=tmp_path, html=True))
    return TestClient(app)


def test_an_extension_less_url_serves_the_built_html_file(tmp_path):
    c = _static_client(tmp_path)
    assert "foo page" in c.get("/app/foo").text
    assert "bar page" in c.get("/app/sub/bar").text


def test_a_real_file_and_the_index_are_served_as_they_are(tmp_path):
    c = _static_client(tmp_path)
    assert c.get("/app/style.css").text == "body{}"
    assert "index page" in c.get("/app/").text


def test_a_missing_path_is_a_404_and_a_missing_file_with_an_extension_is_not_retried_as_html(tmp_path):
    c = _static_client(tmp_path)
    assert c.get("/app/nothing").status_code == 404
    (tmp_path / "other.css.html").write_text("<p>wrong</p>")
    assert c.get("/app/other.css").status_code == 404


def test_the_web_process_answers_health_without_the_online_flag():
    from prismarium.server import web_app

    assert TestClient(web_app.app).get("/health").json() == {"status": "ok"}


def test_reload_ui_mounts_the_built_ui_when_it_exists(tmp_path, monkeypatch):
    from prismarium.server import web_app

    (tmp_path / "index.html").write_text("<p>fresh build</p>")
    monkeypatch.setattr(web_app, "_ui_dist", tmp_path)
    c = TestClient(web_app.app)
    assert c.post("/reload/ui").status_code == 200
    assert "fresh build" in c.get("/app/").text
    (tmp_path / "index.html").write_text("<p>newer build</p>")
    assert "newer build" in c.get("/app/").text


@pytest.mark.parametrize("slug", ["../../outside", "../x", "sub/dir", "..", ".", "back\\slash", "/etc/passwd", "a\x00b"])
def test_logs_for_a_stream_refuses_a_slug_that_is_a_path(logs, tmp_path, slug):
    (tmp_path / "outside.log").write_text("private\n")
    (logs.streams_dir / "x.log").write_text("x\n")
    r = client.get("/logs", params={"concern": "stream", "slug": slug})
    assert r.status_code == 400 and "private" not in r.text


def test_a_slug_that_climbs_out_of_the_log_directory_does_not_read_another_log_file(logs, tmp_path):
    (tmp_path / "outside.log").write_text("private\n")
    r = client.get("/logs", params={"concern": "stream", "slug": "../../outside"})
    assert r.status_code == 400 and r.json()["detail"] == "invalid stream slug"


def test_status_reports_a_configuration_file_that_does_not_validate(tmp_path, monkeypatch, parts):
    bad = tmp_path / "bad.toml"
    bad.write_text('[analysis]\nsummary_length = "huge"\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(bad))
    body = client.get("/status").json()
    assert body["config"]["ok"] is False and "summary_length" in body["config"]["error"]
