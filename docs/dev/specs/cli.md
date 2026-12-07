# The `prismarium` command

- **Status:** implemented
- **Modules:** `cli/prismarium_cli.py`, `cli/commands/auth.py`, `cli/commands/schema.py`,
  `services/chat_migration.py`, `services/source_backfill.py`
- **Verified against code:** `main` at `76aa6fd`; read the command module and the two command groups, and checked
  against `tests/unit/cli/` (written for this spec), `test_chat_migration.py`, `test_source_backfill.py` and
  `tests/unit/docs/test_docs_cli.py`, which keeps the [CLI reference](../../wiki/reference/cli.md) in step with the
  commands and options. The commands were run only with their network and supervisor replaced.

## Goal

Give the operator a small set of local commands: start the server, check it is ready, reload its configuration,
make a password hash, and run the few one-time conversions. Everything else is done through the API.

## Requirements

- **R1.** `prismarium --version` prints the installed package's version and exits 0.
- **R2.** `prismarium serve` starts the supervisor with `--host` (default `127.0.0.1`), `--port` (8765),
  `--web-port` (8766), `--chroma-port` (8767), `--kg-port` (8768), `--supervisor-port` (8760) and `--reload`, and
  does not return until it stops. Without `uvicorn` installed it fails with a hint to install the server extra.
- **R3.** `prismarium status` runs these checks in order and prints a line for each: whether the internet is
  reachable (offline is a warning), the configuration file (`PRISMARIUM_CONFIG`, else
  `~/.config/prismarium/config.toml`; none found prints where to create it), the offline write queue, Zotero, the
  required Python packages, and the language-model backends. With `--verbose` it adds the model, output directory and
  whether Zotero credentials are set, and the number of models each backend lists.
- **R4.** The Zotero check reads the key and library from the configuration or the environment variables it names. A
  named variable that is not set is reported by name. With both present it checks the web API is reachable; with
  either missing it says which, and where to create a key.
- **R5.** The backend check covers `[llm]` (knowledge graph), `[chat]` and `[retrieval]`, each by its provider. Ollama
  is asked for `/api/tags` and llama.cpp for `/v1/models`, at the backend's own address (`llm.host` or its base URL; chat
  without a `base_url` uses `llm.host`; retrieval uses `retrieval.ollama_base_url`), and anything but 200 is a failure.
  OpenRouter is not contacted: it passes when its `api_key_env` names a variable that is set, and fails when none is
  named or the variable is empty. `chat.provider = "anthropic"` is reported as not implemented. Under WSL a failed
  Ollama check adds hints for reaching Ollama on the Windows host.
- **R6.** `status` exits 0 and prints that Prismarium is ready only when no check failed; any failed check, including
  a missing configuration, makes it exit 1. A missing internet connection and a non-empty queue do not fail it.
- **R7.** `prismarium reload-config [--port]` posts to the API's `/reload` and prints what changed, what was
  reloaded, and whether the compute pools were reloaded, or `No config sections changed.` It fails with a message
  naming the port when the API cannot be reached.
- **R8.** `prismarium auth hash-password` asks twice for a password without echoing it and prints a bcrypt hash. An
  empty password or two different entries fail without printing a hash.
- **R9.** `prismarium schema export` writes the JSON Schema files; see [Persisted formats](persisted-formats.md).
- **R10.** `prismarium migrate-chats-to-sess [--vault] [--apply] [--remove-md]` converts the Markdown chat files in the
  vault's chats folder into `.sess` files. By default it only reports `would write <name>.sess (<n> messages)` for
  each. `--apply` writes the file, and `--remove-md`, only together with `--apply`, then deletes the Markdown file
  that was converted. A file that cannot be converted is reported as an error and is never deleted. With no files
  it says so.
- **R11.** `prismarium backfill-source-metadata [--vault] [--apply]` fetches the journal, volume, issue, pages,
  publisher and item type from Zotero for each source that has a Zotero key and none of those fields yet. By
  default it only reports what it would update. A source with no Zotero key, or whose Zotero item is gone, is
  reported as skipped with the reason; a source that already has any of the fields is left alone and not
  reported as an update. Nothing is written without `--apply`.

## Non-goals

Any command that edits notes, runs a stream or a review (those are API calls), and an interactive setup wizard.

## Interfaces

- Command: `prismarium` and the subcommands above. Options and environment variables are in the
  [CLI reference](../../wiki/reference/cli.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_version_option_prints_the_installed_package_version_and_exits_zero` |
| R2 | `test_serve_passes_every_option_to_the_supervisor`, `test_serve_uses_the_documented_default_ports`, `test_serve_without_uvicorn_fails_with_an_install_hint` |
| R3 | `test_status_without_a_config_file_says_where_to_create_it_and_exits_one`, `test_status_uses_prismarium_config_when_it_is_set`, `test_status_exits_zero_when_every_check_passes`; the queue and package checks are `test_status_shows_queued_zotero_writes_without_failing` and `test_status_fails_when_a_required_package_is_missing` |
| R4 | `test_status_reports_missing_zotero_credentials`, `test_status_names_a_missing_zotero_environment_variable`, `test_status_reports_unreachable_zotero_and_exits_one` |
| R5 | `test_status_reports_an_unreachable_language_model_backend_and_exits_one`, `test_status_prints_windows_host_hints_only_under_wsl`, `test_a_cloud_setup_is_not_reported_as_an_ollama_failure`, `test_a_cloud_provider_with_its_key_variable_unset_fails_and_names_the_variable`, `test_a_cloud_provider_with_no_key_variable_configured_fails`, `test_a_llama_cpp_backend_is_asked_for_its_openai_model_list`, `test_a_local_chat_backend_is_probed_on_the_llm_host_unless_chat_has_its_own_url`, `test_an_unreachable_embeddings_backend_is_reported_and_fails_the_check`, `test_a_chat_provider_that_is_not_implemented_is_reported`, `test_a_server_error_from_a_backend_is_reported_with_its_code` |
| R6 | `test_status_exits_zero_when_every_check_passes` and the exit-one tests above |
| R7 | `test_reload_config_reports_what_changed_and_the_pools`, `test_reload_config_says_nothing_changed_and_when_the_supervisor_was_unreachable`, `test_reload_config_fails_clearly_when_the_api_is_down` |
| R8 | `test_hash_password_prints_a_bcrypt_hash_that_verifies`, `test_hash_password_refuses_an_empty_password`, `test_hash_password_refuses_when_the_confirmation_differs` |
| R9 | `test_schema_export_command_writes_one_file_per_schema` |
| R10 | `test_migrate_chats_with_no_files_says_so`, `test_migrate_chats_defaults_to_a_dry_run`, `test_migrate_chats_apply_writes_and_remove_md_deletes_the_source`, `test_dry_run_reports_without_writing_anything`, `test_apply_writes_sess_and_keeps_md_by_default`, `test_apply_with_remove_md_deletes_the_source_file`, `test_malformed_md_file_is_reported_not_raised` |
| R11 | `test_backfill_defaults_to_a_dry_run_and_writes_nothing`, `test_backfill_apply_writes_the_fields`, and the `test_source_backfill.py` tests |

## Known gaps

- The Windows host hints are for a platform that is no longer supported.
- The old Markdown chat format is read by markers that no longer match the renamed assistant heading, so
  `migrate-chats-to-sess` merges each reply into the user turn for files written before the rename.

## Related

[CLI reference](../../wiki/reference/cli.md), [Process supervision and reload](supervision-and-reload.md),
[Access control](access-control.md), [Persisted formats](persisted-formats.md).
