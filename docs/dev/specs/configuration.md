# Configuration loading

- **Status:** implemented
- **Modules:** `utils/config.py`
- **Verified against code:** `main` at `76aa6fd`; the module was read in full and checked against
  `tests/unit/core/test_config.py` and `tests/unit/core/test_config_loading.py`. The key-by-key reference for people
  who run Prismarium is [Configuration](../../wiki/reference/configuration.md), which a test keeps in step with the
  models; this spec is about how the file is found, read and checked.

## Goal

Read one TOML file, fill in every setting that is missing with a default, refuse values that cannot work, and keep
secrets out of the file by letting a setting name an environment variable instead.

## Requirements

**Finding and reading the file**

- **R1.** The file is the first that exists of: the path in `PRISMARIUM_CONFIG`; `~/.config/prismarium/config.toml`;
  `./config.toml`; `./prismarium-config.toml`. A path given to the loader directly overrides all of these. A
  `PRISMARIUM_CONFIG` that names a missing file is skipped, not an error. With no file, every default applies. The
  supervisor's own reader uses the same order.
- **R2.** The file is TOML. Each section is optional, and each setting in it is optional. A setting that is not
  written has the default the model gives it.
- **R3.** A value that does not pass its check, or a section the model does not accept, is a validation error. In the
  server the error is logged, and **every** setting returns to its default, not only the faulty one. A file that
  cannot be parsed does the same.
- **R4.** `vault_root` is the vault folder, with `~` expanded; empty means `~/prismarium-vault`.
- **R5.** `get("a.b.c", default)` reads a setting by its dotted name and returns the default when the name does not
  exist.

**What the sections accept**

- **R6.** The checks are: `server.auth.mode` is `none`, `password` or `oidc`, and `oidc` is refused with a message
  that it is not implemented; `output.format` is `markdown`, `json`, `yaml` or `txt`; `analysis.summary_length` is
  `short`, `medium`, `long` or `detailed`; `analysis.nltk_dedup_sensitivity` is `low`, `medium` or `high`;
  `logging.level` is a standard level name in any case, stored in upper case; `retrieval.provider` is `ollama` or
  `llama_cpp`; `llm.provider` is `ollama`, `llama_cpp` or `openrouter`; `chat.provider` additionally accepts
  `anthropic`; `sources.zotero.library_type` is `user` or `group`; `search.sources` names only known sources or
  `zotero`; `search.default_limit` is 1 to 1000; `search.min_confidence_score` is 0 to 1; a source override has a
  request rate above 0 and a daily cap of at least 1. `search` and its source overrides ignore keys they do not
  know.
- **R7.** `server.trusted_proxies` defaults to the two loopback addresses, and a session lasts 720 hours by default.

**Secrets**

- **R8.** For Zotero, for a source override, and for the `llm` and `chat` backends, a setting `*_env` names an
  environment variable that holds the secret. When it is set it wins over the literal value. A named variable that
  is not set is an error that names the setting and the variable, not a silent fall back to the literal or to none.
  The one exception is the local `llm` providers, which need no key and get a placeholder without looking.
- **R9.** `has_zotero_credentials` is true only when both the key and the library resolve; an unresolvable variable
  makes it false. There is no `enabled` setting: the credentials decide, and an old `enabled` line is ignored.

## Non-goals

Writing the file, environment variables that override single settings, and reloading (see
[Process supervision and reload](supervision-and-reload.md)).

## Interfaces

- Python: `ConfigLoader`, `PrismariumConfig` and the section models.
- Environment: `PRISMARIUM_CONFIG`, and every variable a `*_env` setting names.
- Reference: [Configuration](../../wiki/reference/configuration.md), `config.example.toml`.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_the_lookup_order_is_env_then_home_then_config_toml_then_prismarium_config_toml`, `test_a_named_file_that_does_not_exist_falls_through_to_the_default_places`, `test_with_no_file_anywhere_the_defaults_apply`, `test_config_path_constructor_arg_overrides_env_var`, and the supervisor's `test_read_raw_config_*` |
| R2 | `test_default_config_loading`, `test_config_file_loading` |
| R3 | `test_validation_errors` (the model rejects a value), `test_an_invalid_value_currently_resets_every_setting_to_its_default`, `test_a_file_that_is_not_valid_toml_currently_gives_the_defaults` (these two record the known gap) |
| R4 | `test_the_vault_root_expands_the_home_directory_and_defaults_to_prismarium_vault`, `test_get_vault_root_defaults_to_home_prismarium_vault`, `test_get_vault_root_and_kg_config_from_file` |
| R5 | `test_get_method_with_dot_notation`, `test_get_returns_the_default_for_a_key_that_does_not_exist` |
| R6 | `test_server_auth_mode_oidc_is_refused_with_a_message_that_says_it_is_not_implemented`, `test_server_auth_mode_none_and_password_are_accepted`, `test_server_auth_mode_must_be_one_of_the_three_names`, `test_each_section_rejects_a_value_outside_its_list`, `test_each_section_accepts_its_listed_values`, `test_the_log_level_is_accepted_in_any_case_and_stored_in_upper_case`, `test_search_limits_are_bounded`, `test_a_source_override_needs_a_positive_rate_and_a_cap_of_at_least_one`, `test_unknown_keys_in_the_search_and_source_sections_are_ignored`, `test_search_config_accepts_real_discovery_sources`, `test_search_config_accepts_zotero_as_a_special_case`, `test_search_config_rejects_google_scholar`, `test_search_config_rejects_unknown_source`, `test_llm_config_invalid_provider_still_rejected` |
| R7 | `test_server_defaults_trust_only_loopback_proxies_and_a_thirty_day_session` |
| R8 | `test_zotero_resolve_api_key_*`, `test_zotero_resolve_library_id_*`, `test_llm_resolve_api_key_*`, `test_a_source_key_comes_from_the_named_variable_and_a_missing_variable_names_the_source` |
| R9 | `test_zotero_credentials_check`, `test_zotero_has_no_enabled_switch_and_a_file_that_sets_one_still_loads` (`test_config_loading.py`), `test_has_zotero_credentials_false_when_api_key_env_missing`, `test_has_zotero_credentials_false_when_library_id_env_missing` |

## Known gaps

- An invalid file silently resets every setting (R3); see
  [suspected bugs](../suspected-bugs.md#an-invalid-config-file-silently-resets-every-setting).
- `chat.provider = "anthropic"` passes the check and is not implemented; see
  [suspected bugs](../suspected-bugs.md#chatprovider--anthropic-is-accepted-but-not-implemented).
- `[llm]` ignores `api_key_env` unless the provider is `openrouter`; see
  [suspected bugs](../suspected-bugs.md#llm-ignores-api_key_env-unless-the-provider-is-openrouter).
- These settings exist in the models and nothing reads them: `sources.zotero.default_collections`,
  `sources.zotero.include_notes`, `sources.zotero.include_attachments`, `sources.zotero.library_path`,
  `sources.zotero.data_directory`, `chat.max_tokens` and `logging.file`; see
  [suspected bugs](../suspected-bugs.md#configuration-that-nothing-reads).
- `prismarium status` looks for the file with a slightly different rule: a missing `PRISMARIUM_CONFIG` file is
  reported as no file at all, where the loader would go on to the default places.

## Related

[Configuration](../../wiki/reference/configuration.md), [Process supervision and reload](supervision-and-reload.md),
[Access control](access-control.md), [Compute pools](compute-pools.md).
