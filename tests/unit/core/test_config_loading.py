"""Where the configuration file is found, and what each section accepts: the parts of
docs/dev/specs/configuration.md that test_config.py does not cover."""
import pytest
from pydantic import ValidationError

from prismarium.utils.config import (
    AnalysisConfig, ChatConfig, ConfigLoader, PrismariumConfig,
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
    from prismarium.utils.config import OutputConfig, ZoteroConfig

    assert not hasattr(PrismariumConfig(), "logging")
    assert not hasattr(OutputConfig(), "format")
    for gone in ("library_path", "data_directory", "default_collections", "include_notes", "include_attachments"):
        assert not hasattr(ZoteroConfig(), gone), gone


def test_a_file_that_still_has_the_removed_settings_loads_and_ignores_them(isolated, tmp_path):
    old = tmp_path / "old.toml"
    old.write_text(
        'vault_root = "/my/vault"\n[logging]\nlevel = "DEBUG"\n[output]\nformat = "json"\ndirectory = "reports"\n'
        '[sources.zotero]\nlibrary_path = "/x"\ninclude_notes = true\n'
    )
    loaded = ConfigLoader(old).config
    assert loaded.vault_root == "/my/vault" and loaded.output.directory == "reports"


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


# ── what happens to a file that is wrong (a known gap, recorded in docs/dev/suspected-bugs.md) ──

def test_an_invalid_value_currently_resets_every_setting_to_its_default(isolated, tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text('vault_root = "/my/vault"\n[analysis]\nsummary_length = "huge"\n')       # one bad value, one good one
    loaded = ConfigLoader(bad).config
    assert loaded == PrismariumConfig()            # the good vault_root was lost too


def test_a_file_that_is_not_valid_toml_currently_gives_the_defaults(isolated, tmp_path):
    bad = tmp_path / "broken.toml"
    bad.write_text("this is = = not toml [")
    assert ConfigLoader(bad).config == PrismariumConfig()
