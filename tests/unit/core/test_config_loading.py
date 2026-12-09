"""Where the configuration file is found, and what each section accepts: the parts of
docs/dev/specs/configuration.md that test_config.py does not cover."""
import pytest
from pydantic import ValidationError

from prismarium.utils.config import (
    AnalysisConfig, ChatConfig, ConfigError, ConfigLoader, PrismariumConfig,
    RetrievalConfig, SearchConfig, ServerConfig, SourceQuotaConfig,
)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """A home and a working directory with no configuration in them."""
    home, cwd = tmp_path / "home", tmp_path / "cwd"
    home.mkdir(), cwd.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("PRISMARIUM_CONFIG", raising=False)
    monkeypatch.chdir(cwd)
    return home, cwd


def _put(path, vault):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'vault_root = "{vault}"\n')
    return path


# ── which file is read ───────────────────────────────────────────────────────

def test_with_no_file_anywhere_the_defaults_apply(isolated):
    loader = ConfigLoader()
    assert loader.config_path is None
    assert loader.config == PrismariumConfig()


def test_the_lookup_order_is_env_then_home_then_config_toml_then_prismarium_config_toml(isolated, monkeypatch):
    home, cwd = isolated
    custom = _put(cwd / "elsewhere.toml", "/v/env")
    in_home = _put(home / ".config" / "prismarium" / "config.toml", "/v/home")
    plain = _put(cwd / "config.toml", "/v/cwd")
    named = _put(cwd / "prismarium-config.toml", "/v/cwd-named")

    monkeypatch.setenv("PRISMARIUM_CONFIG", str(custom))
    assert ConfigLoader().config.vault_root == "/v/env"
    monkeypatch.delenv("PRISMARIUM_CONFIG")
    assert ConfigLoader().config.vault_root == "/v/home"
    in_home.unlink()
    assert ConfigLoader().config.vault_root == "/v/cwd"
    plain.unlink()
    assert ConfigLoader().config.vault_root == "/v/cwd-named"
    named.unlink()
    assert ConfigLoader().config_path is None


def test_a_named_file_that_does_not_exist_falls_through_to_the_default_places(isolated, monkeypatch):
    home, _ = isolated
    _put(home / ".config" / "prismarium" / "config.toml", "/v/home")
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(home / "missing.toml"))
    assert ConfigLoader().config.vault_root == "/v/home"


def test_the_vault_root_expands_the_home_directory_and_defaults_to_prismarium_vault(isolated, tmp_path):
    home, _ = isolated
    assert ConfigLoader().get_vault_root() == home / "prismarium-vault"
    cfg = _put(tmp_path / "c.toml", "~/notes")
    assert ConfigLoader(cfg).get_vault_root() == (home / "notes").resolve()


def test_get_returns_the_default_for_a_key_that_does_not_exist(isolated):
    loader = ConfigLoader()
    assert loader.get("llm.no_such_key", "fallback") == "fallback"
    assert loader.get("nothing.at.all") is None


# ── what each section accepts ────────────────────────────────────────────────

def test_server_auth_mode_oidc_is_refused_with_a_message_that_says_it_is_not_implemented():
    with pytest.raises(ValidationError, match="not implemented"):
        PrismariumConfig(server={"auth": {"mode": "oidc"}})


@pytest.mark.parametrize("mode", ["none", "password"])
def test_server_auth_mode_none_and_password_are_accepted(mode):
    assert PrismariumConfig(server={"auth": {"mode": mode}}).server.auth.mode == mode


def test_server_auth_mode_must_be_one_of_the_three_names():
    with pytest.raises(ValidationError, match="mode must be"):
        PrismariumConfig(server={"auth": {"mode": "ldap"}})


def test_server_defaults_trust_only_loopback_proxies_and_a_thirty_day_session():
    server = ServerConfig()
    assert server.trusted_proxies == ["127.0.0.1", "::1"]
    assert server.auth.session_ttl_hours == 720 and server.auth.mode == "none"


@pytest.mark.parametrize("model,field,bad", [
    (AnalysisConfig, "summary_length", "huge"),
    (AnalysisConfig, "nltk_dedup_sensitivity", "extreme"),
    (RetrievalConfig, "provider", "openrouter"),
    (ChatConfig, "provider", "bard"),
])
def test_each_section_rejects_a_value_outside_its_list(model, field, bad):
    with pytest.raises(ValidationError):
        model(**{field: bad})


@pytest.mark.parametrize("model,field,good", [
    (AnalysisConfig, "summary_length", "detailed"),
    (AnalysisConfig, "nltk_dedup_sensitivity", "high"),
    (RetrievalConfig, "provider", "llama_cpp"),
])
def test_each_section_accepts_its_listed_values(model, field, good):
    assert getattr(model(**{field: good}), field) == good


def test_settings_that_nothing_reads_are_no_longer_part_of_the_model(tmp_path):
    from prismarium.utils.config import ZoteroConfig

    assert not hasattr(PrismariumConfig(), "logging")
    assert not hasattr(PrismariumConfig(), "output")
    for gone in (
        "library_path", "data_directory", "default_collections", "include_notes", "include_attachments",
        "auto_save_papers", "auto_save_collection", "min_confidence_for_save",
    ):
        assert not hasattr(ZoteroConfig(), gone), gone


def test_a_file_that_still_has_the_removed_settings_loads_and_ignores_them(isolated, tmp_path):
    old = tmp_path / "old.toml"
    old.write_text(
        'vault_root = "/my/vault"\n[logging]\nlevel = "DEBUG"\n[output]\nformat = "json"\ndirectory = "reports"\n'
        '[sources.zotero]\nlibrary_path = "/x"\ninclude_notes = true\nauto_save_papers = true\n'
    )
    loaded = ConfigLoader(old).config
    assert loaded.vault_root == "/my/vault" and not hasattr(loaded, "output")


def test_search_limits_are_bounded():
    for bad in ({"default_limit": 0}, {"default_limit": 1001}, {"min_confidence_score": 1.5}, {"min_confidence_score": -0.1}):
        with pytest.raises(ValidationError):
            SearchConfig(**bad)


def test_a_source_override_needs_a_positive_rate_and_a_cap_of_at_least_one():
    for bad in ({"requests_per_second": 0}, {"requests_per_second": -1}, {"daily_cap": 0}):
        with pytest.raises(ValidationError):
            SourceQuotaConfig(**bad)


def test_a_source_key_comes_from_the_named_variable_and_a_missing_variable_names_the_source(monkeypatch):
    override = SourceQuotaConfig(api_key="literal", api_key_env="PM_TEST_KEY")
    monkeypatch.setenv("PM_TEST_KEY", "from-env")
    assert override.resolve_api_key("pubmed") == "from-env"
    monkeypatch.delenv("PM_TEST_KEY")
    with pytest.raises(RuntimeError, match=r"sources\.pubmed\.api_key_env='PM_TEST_KEY'"):
        override.resolve_api_key("pubmed")
    assert SourceQuotaConfig(api_key="literal").resolve_api_key("pubmed") == "literal"


def test_unknown_keys_in_the_search_and_source_sections_are_ignored():
    assert SearchConfig(not_a_setting=1).default_limit == 10
    assert SourceQuotaConfig(not_a_setting=1).daily_cap is None


# ── what happens to a file that is wrong ──

def test_an_invalid_value_is_refused_and_the_message_names_the_file_and_the_setting(isolated, tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text('vault_root = "/my/vault"\n[analysis]\nsummary_length = "huge"\n')       # one bad value, one good one
    with pytest.raises(ConfigError) as err:
        ConfigLoader(bad)
    assert str(bad) in str(err.value) and "summary_length" in str(err.value)


def test_a_file_that_is_not_valid_toml_is_refused(isolated, tmp_path):
    bad = tmp_path / "broken.toml"
    bad.write_text("this is = = not toml [")
    with pytest.raises(ConfigError, match="broken.toml"):
        ConfigLoader(bad)


def test_a_section_the_model_does_not_accept_is_refused(isolated, tmp_path):
    bad = tmp_path / "c.toml"
    bad.write_text('[server.auth]\nmode = "oidc"\n')
    with pytest.raises(ConfigError, match="oidc"):
        ConfigLoader(bad)


def test_a_missing_file_still_gives_the_defaults(isolated):
    assert ConfigLoader().config == PrismariumConfig()


# ── the places that read the file do not turn a bad one into defaults ──

@pytest.fixture
def bad_file(isolated, tmp_path, monkeypatch):
    bad = tmp_path / "bad.toml"
    bad.write_text('vault_root = "/my/vault"\n[analysis]\nsummary_length = "huge"\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(bad))
    return bad


def test_the_api_does_not_pick_a_default_vault_when_the_file_is_invalid(bad_file):
    from prismarium.server import app as app_module
    with pytest.raises(ConfigError):
        app_module._resolve_vault_root()


def test_the_api_does_not_build_the_index_with_default_settings_when_the_file_is_invalid(bad_file):
    from prismarium.server import app as app_module
    with pytest.raises(ConfigError):
        app_module._build_chroma(object())


def test_the_api_does_not_build_a_zotero_client_when_the_file_is_invalid(bad_file):
    from prismarium.server import app as app_module
    with pytest.raises(ConfigError):
        app_module._build_zotero()


def test_a_missing_zotero_variable_still_gives_an_unconfigured_client(isolated, tmp_path, monkeypatch):
    from prismarium.server import app as app_module
    good = tmp_path / "c.toml"
    good.write_text('[sources.zotero]\napi_key_env = "NO_SUCH_VARIABLE_FOR_THIS_TEST"\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(good))
    monkeypatch.delenv("NO_SUCH_VARIABLE_FOR_THIS_TEST", raising=False)
    assert app_module._build_zotero().is_available() is False


def test_the_knowledge_graph_process_does_not_start_with_defaults_when_the_file_is_invalid(bad_file, monkeypatch):
    import importlib
    import sys
    monkeypatch.delitem(sys.modules, "prismarium.server.kg_app", raising=False)
    with pytest.raises(ConfigError):
        importlib.import_module("prismarium.server.kg_app")


def test_the_search_agent_does_not_fall_back_to_built_in_settings_when_the_file_is_invalid(bad_file):
    from prismarium.agents.search_agent import SearchAgent
    with pytest.raises(ConfigError):
        SearchAgent()


def test_zotero_has_no_enabled_switch_and_a_file_that_sets_one_still_loads(isolated, tmp_path):
    from prismarium.utils.config import ZoteroConfig

    assert not hasattr(ZoteroConfig(), "enabled")
    old = tmp_path / "old.toml"
    old.write_text('[sources.zotero]\nenabled = false\napi_key = "k"\nlibrary_id = "1"\n')
    loader = ConfigLoader(old)
    assert loader.config.sources.zotero.api_key == "k"
    assert loader.has_zotero_credentials() is True        # the credentials decide, whatever `enabled` said
