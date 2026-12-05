# Status, logs and the home page

- **Status:** implemented
- **Modules:** `server/log_setup.py`, `server/access_log.py`, `server/static.py`, `server/web_app.py`, `server/app.py`
- **Verified against code:** `main` at `d16891d`; read `/status`, `/logs`, `/home`, `/render` and `/chats` in
  `server/app.py`, `server/log_setup.py`, `server/access_log.py`, the supervisor's logging setup and the web
  process's UI-development routes. Ran `GET /logs` once to check the file it reads (see Known gaps). Checked against
  `tests/unit/server/test_ui_watcher_logic.py` and the other server tests that touch these routes.

## Goal

Let the operator see what the server is doing, from a browser or a script, without a shell on the host: whether each
part is healthy, what it logged, and a first page that is useful when the vault is new.

## Requirements

**Status**

- **R1.** `GET /status` returns, in one object: `online`; `config` as `{ok, error}`; `pending_jobs`, the number of
  review and duplicate-detection jobs that are pending or running; `knowledge_graph` (the indexer's status, see
  [Knowledge-graph indexer](knowledge-graph-indexer.md), R15); `chroma` (the semantic index's status); `vault` with
  its root and the number of notes, sources, chats and streams; `zotero`; `llm_backend`; `resources` and
  `processes` from the supervisor; and `chat_config` with the provider, model and pool.
- **R2.** A part that cannot be read does not make `/status` fail: a vault that cannot be listed reports zero counts,
  Zotero that cannot be probed reports nothing, and a supervisor that cannot be reached gives empty `resources` and
  `processes`.
- **R3.** `llm_backend` is `{provider, reachable}` for the `ollama` and `llama_cpp` providers, with `reachable`
  false when the probe raises, and absent for a cloud provider.
- **R4.** `GET /health` answers `{status: "ok", online}` and needs no authentication; the web process has its own
  `/health` that answers `{status: "ok"}`.

**Logs**

- **R5.** The server writes `server.log` (everything the server logs, also to the console) and one file each for
  `access`, `maintenance`, `ollama`, `activity`, `chroma` and the knowledge graph under
  `~/.local/share/prismarium/logs/`, and the supervisor writes `supervisor.log` there. Each rotates at 5 MiB and keeps
  three older files. Each stream also has its own log, `streams/<slug>.log`, rotating at 2 MiB with five older files.
- **R6.** The access log records one line per request: method, path, status and milliseconds.
- **R7.** `GET /logs?concern=&slug=&n=` returns `{path, lines, total}`: the last `n` lines (default 200, 1 to 5000)
  of the log named by `concern` (`server`, `access`, `maintenance`, `ollama`, `activity`, `chroma`, `kg`,
  `supervisor`, or `stream`). An unknown concern is 400; `stream` without a `slug` is 400; a log that does not exist
  yet gives no lines.

**Home and small routes**

- **R8.** `GET /home` renders `notes/home.md` when it exists. Otherwise it renders a welcome page with the number of
  sources, notes and chats and links to up to five recently changed notes and sources, or a prompt to create a note or
  run a stream when there are none.
- **R9.** `POST /render` renders the Markdown in the request as sanitized HTML (see
  [Rendering](rendering-and-safety.md)) and changes nothing. `POST /chats` creates a chat; an empty title becomes
  `Chat — <date and time>`.
- **R10.** When the web process runs with UI development enabled, it rebuilds the UI when files under `ui/src`
  change, and `GET /ui/dev/version` returns `{version, building}` so an open page can reload itself.

- **R11.** The web process serves the built UI under `/app`. A path with no extension that is not a file is served
  from the built file of the same name with `.html` (`/foo` from `foo.html`), as a static host would; a missing file
  that has an extension is a 404. `POST /reload/ui` mounts the built UI again, so a new build is served without
  restarting the process.

## Non-goals

Metrics, alerts, log shipping, and log levels per request.

## Interfaces

- Routes: `GET /status`, `GET /health`, `GET /logs`, `GET /home`, `POST /render`, `POST /chats`,
  `GET /ui/dev/version` (web process).
- Files: the logs named in R5.
- Command: `prismarium status` checks the same things from a terminal; see the [CLI reference](../../wiki/reference/cli.md).

## Acceptance

All tests are in `tests/unit/server/test_operations_routes.py` unless another file is named.

| Requirement | Test |
|---|---|
| R1 | `test_status_reports_every_part`, `test_status_counts_only_pending_and_running_jobs` |
| R2 | `test_status_survives_a_vault_that_cannot_be_listed`, `test_status_survives_zotero_that_cannot_be_probed`, `test_status_gives_empty_resources_when_the_supervisor_cannot_be_reached` |
| R3 | `test_status_reports_every_part`, `test_status_reports_an_unreachable_local_backend_when_the_probe_raises`, `test_status_has_no_backend_entry_for_a_cloud_provider` |
| R4 | `test_health_reports_ok_and_the_online_flag`, `test_the_web_process_answers_health_without_the_online_flag`, `test_health_always_reachable_regardless_of_zone` (`test_auth.py`) |
| R5 | `test_configure_creates_the_log_files_and_keeps_the_access_log_separate`, `test_a_stream_logger_writes_to_its_own_rotating_file` |
| R6 | `test_the_access_log_records_method_path_status_and_milliseconds` |
| R7 | `test_logs_reads_the_file_for_each_concern`, `test_logs_defaults_to_the_server_log_and_the_last_200_lines`, `test_logs_returns_the_last_n_lines`, `test_logs_n_must_be_between_1_and_5000`, `test_logs_for_a_file_that_does_not_exist_yet_is_empty`, `test_logs_rejects_an_unknown_concern`, `test_logs_for_a_stream_needs_its_slug`, `test_logs_reads_one_streams_log` |
| R8 | `test_home_renders_the_users_own_home_note_when_there_is_one`, `test_home_for_a_new_vault_invites_creating_a_note`, `test_home_counts_and_lists_recent_notes_and_sources` |
| R9 | `test_render_turns_markdown_into_sanitized_html_and_changes_nothing`, `test_create_chat_titles_an_untitled_chat_with_the_date_and_time`, `test_create_chat_falls_back_to_auto_title_for_whitespace_only_title` (`test_chat_route.py`) |
| R10 | `test_src_hash_*`, `test_watcher_increments_version_on_change`, `test_watcher_no_build_when_unchanged`, `test_dev_version_endpoint_initial`, `test_dev_version_endpoint_reflects_state` (`test_ui_watcher_logic.py`), `test_reload_ui_mounts_the_built_ui_when_it_exists` |
| R11 | `test_an_extension_less_url_serves_the_built_html_file`, `test_a_real_file_and_the_index_are_served_as_they_are`, `test_a_missing_path_is_a_404_and_a_missing_file_with_an_extension_is_not_retried_as_html` |

## Known gaps

- `GET /logs` with `concern=stream` builds the file name from `slug` without checking it, so a slug containing `../`
  reads any file whose name ends in `.log` on the host; see
  [suspected bugs](../suspected-bugs.md#get-logs-reads-any-log-file-through-the-stream-slug).
- `config.ok` in `/status` is almost always true: loading an invalid configuration file falls back to the defaults
  without raising; see [suspected bugs](../suspected-bugs.md#an-invalid-config-file-silently-resets-every-setting).

## Related

[Process supervision and reload](supervision-and-reload.md), [Access control](access-control.md),
[Compute pools](compute-pools.md).
