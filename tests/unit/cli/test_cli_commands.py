"""What each `prismarium` command does when it runs, with the network and the supervisor replaced."""
import sys
from unittest.mock import MagicMock, patch

import bcrypt
import pytest
import requests
from click.testing import CliRunner

from prismarium.cli.prismarium_cli import cli
from prismarium.services.vault import VaultService
from prismarium.storage.models.zotero_models import ZoteroItem


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PRISMARIUM_CONFIG", raising=False)
    return tmp_path


def _write_config(home, text="[sources.zotero]\nenabled = false\n"):
    path = home / ".config" / "prismarium" / "config.toml"
    path.parent.mkdir(parents=True)
    path.write_text(text)
    return path


# ── version ──────────────────────────────────────────────────────────────────

def test_version_option_prints_the_installed_package_version_and_exits_zero():
    with patch("importlib.metadata.version", return_value="9.9.9") as version:
        result = CliRunner().invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "9.9.9" in result.output
    assert version.call_args.args[0] == "prismarium"


# ── status ───────────────────────────────────────────────────────────────────

def test_status_without_a_config_file_says_where_to_create_it_and_exits_one(home):
    with patch("prismarium.connectivity.monitor.is_online", True, create=True):
        result = CliRunner().invoke(cli, ["status"])
    assert result.exit_code == 1
    assert "No config file found" in result.output
    assert str(home / ".config" / "prismarium" / "config.toml") in result.output


def test_status_uses_prismarium_config_when_it_is_set(home, monkeypatch):
    custom = home / "elsewhere.toml"
    custom.write_text("[sources.zotero]\nenabled = false\n")
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(custom))
    with patch("requests.get", return_value=MagicMock(status_code=200, json=lambda: {"models": []})):
        result = CliRunner().invoke(cli, ["status"])
    assert f"Config loaded: {custom}" in result.output


def test_status_reports_an_unreachable_language_model_backend_and_exits_one(home):
    _write_config(home)
    with patch("requests.get", side_effect=requests.ConnectionError("refused")):
        result = CliRunner().invoke(cli, ["status"])
    assert result.exit_code == 1
    assert "Ollama: cannot connect to localhost:11434" in result.output


def test_status_exits_zero_when_every_check_passes(home, monkeypatch):
    _write_config(home, '[sources.zotero]\napi_key = "k"\nlibrary_id = "1"\n')
    with patch("requests.get", return_value=MagicMock(status_code=200, json=lambda: {"models": [{}, {}]})), \
         patch("prismarium.integrations.zotero.client.check_web_api_reachable", return_value=True):
        result = CliRunner().invoke(cli, ["status", "--verbose"])
    assert result.exit_code == 0, result.output
    assert "Prismarium is ready" in result.output
    assert "Models available: 2" in result.output
    assert "Zotero: credentials set" in result.output


def test_status_reports_missing_zotero_credentials(home):
    _write_config(home)
    with patch("requests.get", return_value=MagicMock(status_code=200, json=lambda: {})):
        result = CliRunner().invoke(cli, ["status"])
    assert "missing api_key, library_id" in result.output
    assert result.exit_code == 1


def test_status_names_a_missing_zotero_environment_variable(home):
    _write_config(home, '[sources.zotero]\nenabled = true\napi_key_env = "NOT_SET_ANYWHERE_XYZ"\nlibrary_id = "1"\n')
    with patch("requests.get", return_value=MagicMock(status_code=200, json=lambda: {})):
        result = CliRunner().invoke(cli, ["status"])
    assert "NOT_SET_ANYWHERE_XYZ" in result.output
    assert result.exit_code == 1


# ── serve ────────────────────────────────────────────────────────────────────

def test_serve_refuses_to_start_with_an_invalid_config_file(home):
    path = _write_config(home, '[analysis]\nsummary_length = "huge"\n')
    with patch("prismarium.server.supervisor.main") as supervisor_main:
        result = CliRunner().invoke(cli, ["serve"])
    assert result.exit_code != 0 and str(path) in result.output and "summary_length" in result.output
    supervisor_main.assert_not_called()


def test_serve_passes_every_option_to_the_supervisor(home):
    with patch("prismarium.server.supervisor.main") as supervisor_main:
        result = CliRunner().invoke(cli, [
            "serve", "--host", "0.0.0.0", "--port", "9001", "--web-port", "9002", "--chroma-port", "9003",
            "--kg-port", "9004", "--supervisor-port", "9005", "--reload",
        ])
    assert result.exit_code == 0, result.output
    supervisor_main.assert_called_once_with(
        host="0.0.0.0", api_port=9001, web_port=9002, chroma_port=9003, kg_port=9004,
        supervisor_port=9005, reload=True,
    )


def test_serve_uses_the_documented_default_ports(home):
    with patch("prismarium.server.supervisor.main") as supervisor_main:
        CliRunner().invoke(cli, ["serve"])
    supervisor_main.assert_called_once_with(
        host="127.0.0.1", api_port=8765, web_port=8766, chroma_port=8767, kg_port=8768,
        supervisor_port=8760, reload=False,
    )


def test_serve_without_uvicorn_fails_with_an_install_hint(monkeypatch, home):
    monkeypatch.setitem(sys.modules, "uvicorn", None)
    result = CliRunner().invoke(cli, ["serve"])
    assert result.exit_code != 0
    assert "uvicorn not installed" in result.output


# ── reload-config ────────────────────────────────────────────────────────────

def test_reload_config_reports_what_changed_and_the_pools():
    reply = MagicMock()
    reply.json.return_value = {"changed": ["chat"], "reloaded": ["chat"], "compute_pools_reloaded": True}
    with patch("requests.post", return_value=reply) as post:
        result = CliRunner().invoke(cli, ["reload-config", "--port", "9001"])
    assert post.call_args.args[0] == "http://127.0.0.1:9001/reload"
    assert "Changed: chat" in result.output and "Reloaded: chat" in result.output
    assert "Compute pools: reloaded" in result.output


def test_reload_config_says_nothing_changed_and_when_the_supervisor_was_unreachable():
    reply = MagicMock()
    reply.json.return_value = {"changed": [], "reloaded": [], "compute_pools_reloaded": False}
    with patch("requests.post", return_value=reply):
        result = CliRunner().invoke(cli, ["reload-config"])
    assert "No config sections changed." in result.output
    assert "supervisor unreachable — not reloaded" in result.output


def test_reload_config_reports_a_refused_configuration_and_that_nothing_was_reloaded():
    reply = MagicMock(status_code=422)
    reply.json.return_value = {"detail": "invalid config: summary_length"}
    with patch("requests.post", return_value=reply):
        result = CliRunner().invoke(cli, ["reload-config"])
    assert result.exit_code != 0
    assert "invalid config: summary_length" in result.output and "nothing was reloaded" in result.output


def test_reload_config_fails_clearly_when_the_api_is_down():
    with patch("requests.post", side_effect=requests.ConnectionError("refused")):
        result = CliRunner().invoke(cli, ["reload-config"])
    assert result.exit_code != 0
    assert "could not reach the API at port 8765" in result.output


# ── migrate-chats-to-sess ────────────────────────────────────────────────────

def _legacy_chat(vault, name="old.md"):
    (vault.root / "chats").mkdir(parents=True, exist_ok=True)
    path = vault.root / "chats" / name
    path.write_text("---\ntype: chat\ntitle: Old\n---\n### You\nhello\n\n### Prismarium\nhi there\n")
    return path


def test_migrate_chats_with_no_files_says_so(tmp_path):
    result = CliRunner().invoke(cli, ["migrate-chats-to-sess", "--vault", str(tmp_path / "empty")])
    assert "No chat .md files found." in result.output


def test_migrate_chats_defaults_to_a_dry_run(tmp_path):
    vault = VaultService(vault_root=tmp_path)
    md = _legacy_chat(vault)
    result = CliRunner().invoke(cli, ["migrate-chats-to-sess", "--vault", str(tmp_path)])
    assert "would write old.sess" in result.output and "dry run" in result.output
    assert not md.with_suffix(".sess").exists()


def test_migrate_chats_apply_writes_and_remove_md_deletes_the_source(tmp_path):
    vault = VaultService(vault_root=tmp_path)
    md = _legacy_chat(vault)
    result = CliRunner().invoke(cli, ["migrate-chats-to-sess", "--vault", str(tmp_path), "--apply", "--remove-md"])
    assert "wrote old.sess" in result.output
    assert md.with_suffix(".sess").exists() and not md.exists()


# ── backfill-source-metadata ─────────────────────────────────────────────────

def _backfill(tmp_path, args):
    vault = VaultService(vault_root=tmp_path / "vault")
    vault.ensure_dirs()
    source = vault.create_source_from_citekey("smith2024", "A Paper", "b", zotero_key="ZK1", authors=["J Smith"], tags=[])
    zotero = MagicMock()
    zotero.get_item.return_value = ZoteroItem(
        key="ZK1", title="A Paper", item_type="journalArticle", creators=[], publication_title="J Ex",
    )
    with patch("prismarium.integrations.zotero.client.ZoteroClient.from_config", return_value=zotero), \
         patch("prismarium.utils.config.ConfigLoader") as loader:
        loader.return_value.get_vault_root.return_value = tmp_path / "vault"
        result = CliRunner().invoke(cli, ["backfill-source-metadata", "--vault", str(tmp_path / "vault"), *args])
    return result, vault, source


def test_backfill_defaults_to_a_dry_run_and_writes_nothing(tmp_path):
    result, vault, source = _backfill(tmp_path, [])
    assert "would update" in result.output and "dry run" in result.output
    assert vault.get_source(source.slug).journal is None


def test_backfill_apply_writes_the_fields(tmp_path):
    result, vault, source = _backfill(tmp_path, ["--apply"])
    assert "updated" in result.output
    assert vault.get_source(source.slug).journal == "J Ex"


# ── auth hash-password ───────────────────────────────────────────────────────

def test_hash_password_prints_a_bcrypt_hash_that_verifies():
    with patch("getpass.getpass", side_effect=["s3cret", "s3cret"]):
        result = CliRunner().invoke(cli, ["auth", "hash-password"])
    assert result.exit_code == 0
    assert bcrypt.checkpw(b"s3cret", result.output.strip().encode())


def test_hash_password_refuses_an_empty_password():
    with patch("getpass.getpass", side_effect=[""]):
        result = CliRunner().invoke(cli, ["auth", "hash-password"])
    assert result.exit_code != 0 and "cannot be empty" in result.output


def test_hash_password_refuses_when_the_confirmation_differs():
    with patch("getpass.getpass", side_effect=["one", "two"]):
        result = CliRunner().invoke(cli, ["auth", "hash-password"])
    assert result.exit_code != 0 and "did not match" in result.output


def test_status_reports_unreachable_zotero_and_exits_one(home):
    _write_config(home, '[sources.zotero]\nenabled = true\napi_key = "k"\nlibrary_id = "1"\n')
    with patch("requests.get", return_value=MagicMock(status_code=200, json=lambda: {})), \
         patch("prismarium.integrations.zotero.client.check_web_api_reachable", return_value=False):
        result = CliRunner().invoke(cli, ["status"])
    assert "Unreachable" in result.output
    assert result.exit_code == 1


def test_status_prints_windows_host_hints_only_under_wsl(home):
    _write_config(home)
    with patch("requests.get", side_effect=requests.ConnectionError("refused")):
        plain = CliRunner().invoke(cli, ["status"])
        with patch("prismarium.cli.prismarium_cli._is_wsl", return_value=True), \
             patch("prismarium.cli.prismarium_cli._wsl_windows_ip", return_value="172.20.0.1"):
            wsl = CliRunner().invoke(cli, ["status"])
    assert "In WSL" not in plain.output
    assert "In WSL" in wsl.output and "172.20.0.1:11434" in wsl.output


def test_status_shows_queued_zotero_writes_without_failing(home):
    _write_config(home)
    queue = MagicMock(pending_count=3)
    queue.__bool__ = lambda self: True
    with patch("requests.get", return_value=MagicMock(status_code=200, json=lambda: {})), \
         patch("prismarium.storage.pending_queue.PendingWriteQueue", return_value=queue):
        result = CliRunner().invoke(cli, ["status"])
    assert "3 action(s) queued for Zotero sync" in result.output
    assert "Queue error" not in result.output


def test_status_fails_when_a_required_package_is_missing(home):
    _write_config(home)
    real = __import__("importlib.util").util.find_spec
    with patch("requests.get", return_value=MagicMock(status_code=200, json=lambda: {})), \
         patch("importlib.util.find_spec", side_effect=lambda name, *a: None if name == "pyzotero" else real(name, *a)):
        result = CliRunner().invoke(cli, ["status"])
    assert "❌ pyzotero" in result.output
    assert result.exit_code == 1


# ── status: each backend the configuration uses is checked the way its provider is reached ──

_ZOTERO = '[sources.zotero]\napi_key = "k"\nlibrary_id = "1"\n'


def _status(home, config_text, answers=None, env=None, monkeypatch=None):
    """Run `prismarium status`; `answers` maps a URL to a status code (anything else refuses the connection)."""
    _write_config(home, config_text)
    asked = []

    def get(url, timeout=None):
        asked.append(url)
        code = (answers or {}).get(url)
        if code is None:
            raise requests.ConnectionError("refused")
        return MagicMock(status_code=code, json=lambda: {"models": [{}], "data": [{}, {}]})

    for key, value in (env or {}).items():
        monkeypatch.setenv(key, value)
    with patch("requests.get", side_effect=get), \
         patch("prismarium.integrations.zotero.client.check_web_api_reachable", return_value=True):
        result = CliRunner().invoke(cli, ["status", "--verbose"])
    return result, asked


def test_a_cloud_setup_is_not_reported_as_an_ollama_failure(home, monkeypatch):
    text = _ZOTERO + (
        '[llm]\nprovider = "openrouter"\napi_key_env = "OR_KEY"\n'
        '[chat]\nprovider = "openrouter"\napi_key_env = "OR_KEY"\n'
        '[retrieval]\nprovider = "llama_cpp"\nollama_base_url = "http://embed:8090"\n'
    )
    result, asked = _status(home, text, {"http://embed:8090/v1/models": 200}, {"OR_KEY": "x"}, monkeypatch)
    assert result.exit_code == 0, result.output
    assert not any("11434" in url or "/api/tags" in url for url in asked)
    assert "LLM (knowledge graph): OpenRouter, key in OR_KEY" in result.output
    assert "Chat: OpenRouter, key in OR_KEY" in result.output
    assert "Embeddings: llama.cpp: connected (embed:8090)" in result.output


def test_a_cloud_provider_with_its_key_variable_unset_fails_and_names_the_variable(home, monkeypatch):
    monkeypatch.delenv("OR_KEY", raising=False)
    text = _ZOTERO + '[llm]\nprovider = "openrouter"\napi_key_env = "OR_KEY"\n'
    result, _ = _status(home, text, {"http://localhost:11434/api/tags": 200}, monkeypatch=monkeypatch)
    assert result.exit_code == 1 and "key variable OR_KEY is not set" in result.output


def test_a_cloud_provider_with_no_key_variable_configured_fails(home, monkeypatch):
    text = _ZOTERO + '[llm]\nprovider = "openrouter"\n'
    result, _ = _status(home, text, {"http://localhost:11434/api/tags": 200}, monkeypatch=monkeypatch)
    assert result.exit_code == 1 and "needs an api_key_env" in result.output


def test_a_llama_cpp_backend_is_asked_for_its_openai_model_list(home, monkeypatch):
    text = _ZOTERO + '[llm]\nprovider = "llama_cpp"\nhost = "gpu:8090"\n[chat]\nprovider = "llama_cpp"\n[retrieval]\nollama_base_url = "http://gpu:8090"\nprovider = "llama_cpp"\n'
    result, asked = _status(home, text, {"http://gpu:8090/v1/models": 200, "http://localhost:11434/api/tags": 200}, monkeypatch=monkeypatch)
    assert "http://gpu:8090/v1/models" in asked and "http://gpu:8090/api/tags" not in asked
    assert "LLM (knowledge graph): llama.cpp: connected (gpu:8090)" in result.output
    assert "Models available: 2" in result.output


def test_a_local_chat_backend_is_probed_on_the_llm_host_unless_chat_has_its_own_url(home, monkeypatch):
    text = _ZOTERO + '[llm]\nhost = "box:11434"\n[chat]\nprovider = "ollama"\n'
    result, asked = _status(home, text, {"http://box:11434/api/tags": 200, "http://localhost:11434/api/tags": 200}, monkeypatch=monkeypatch)
    assert asked.count("http://box:11434/api/tags") == 2 and "Chat: Ollama: connected (box:11434)" in result.output


def test_an_unreachable_embeddings_backend_is_reported_and_fails_the_check(home, monkeypatch):
    text = _ZOTERO + '[llm]\nprovider = "openrouter"\napi_key_env = "OR_KEY"\n[chat]\nprovider = "openrouter"\napi_key_env = "OR_KEY"\n[retrieval]\nollama_base_url = "http://embed:11434"\n'
    result, _ = _status(home, text, env={"OR_KEY": "x"}, monkeypatch=monkeypatch)
    assert result.exit_code == 1 and "Embeddings: Ollama: cannot connect to embed:11434" in result.output
    assert "LLM (knowledge graph): OpenRouter" in result.output


def test_a_chat_provider_that_is_not_implemented_is_reported(home, monkeypatch):
    text = _ZOTERO + '[chat]\nprovider = "anthropic"\n'
    result, _ = _status(home, text, {"http://localhost:11434/api/tags": 200}, monkeypatch=monkeypatch)
    assert result.exit_code == 1 and "Chat: provider 'anthropic' is not implemented" in result.output


def test_a_server_error_from_a_backend_is_reported_with_its_code(home, monkeypatch):
    result, _ = _status(home, _ZOTERO, {"http://localhost:11434/api/tags": 503}, monkeypatch=monkeypatch)
    assert result.exit_code == 1 and "server error 503" in result.output


# ── a real process with an invalid file: nothing may fail at import, before the command can explain ──

def _cli_in_a_fresh_process(home, args, config_text):
    import subprocess
    import sys

    bad = home / "bad.toml"
    bad.write_text(config_text)
    env = {**__import__("os").environ, "PRISMARIUM_CONFIG": str(bad), "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, "-c", "from prismarium.cli.prismarium_cli import cli; cli()", *args],
        capture_output=True, text=True, env=env, timeout=60,
    )


def test_help_still_works_in_a_fresh_process_with_an_invalid_config_file(home):
    result = _cli_in_a_fresh_process(home, ["--help"], '[analysis]\nsummary_length = "huge"\n')
    assert result.returncode == 0 and "Traceback" not in result.stderr and "serve" in result.stdout


def test_status_explains_an_invalid_config_file_in_a_fresh_process(home):
    result = _cli_in_a_fresh_process(home, ["status"], '[analysis]\nsummary_length = "huge"\n')
    assert result.returncode == 1 and "Traceback" not in result.stderr
    assert "Config error" in result.stdout and "summary_length" in result.stdout


def test_serve_refuses_with_a_message_not_a_traceback_in_a_fresh_process(home):
    result = _cli_in_a_fresh_process(home, ["serve"], '[analysis]\nsummary_length = "huge"\n')
    assert result.returncode == 1 and "Traceback" not in result.stderr and "summary_length" in result.stderr
