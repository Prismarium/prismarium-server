# Process supervision and configuration reload

- **Status:** implemented
- **Modules:** `server/supervisor.py`, `services/config_reload.py`, `utils/config.py`
- **Verified against code:** `main` at `d16891d`; read `server/supervisor.py` (workers, monitor loop, control API,
  `main`), `/reload*` and `/supervisor/restart/{name}` in `server/app.py`, `services/config_reload.py` and the
  client helpers in `services/resource_lock.py`, and checked against `tests/unit/server/test_supervisor_monitor.py`,
  `test_supervisor_restart_route.py`, `test_reload_routes.py` and `tests/unit/services/test_config_reload.py`

## Goal

Run the server as a few independent processes so that one failing does not take the others down, restart what
crashes without hiding a configuration error, and let the operator change settings without stopping the whole
server.

## Requirements

**Processes**

- **R1.** `prismarium serve` starts a supervisor that runs four workers: `api` (REST and WebSocket, port 8765),
  `web` (the built UI at `/app`, port 8766), `chroma` (ChromaDB, port 8767) and `kg` (the knowledge graph, port
  8768), and its own control API on `127.0.0.1:8760`. The ports and the bind host are options of the command.
- **R2.** `chroma` always binds to `127.0.0.1`. `api`, `web` and `kg` bind to `--host`. The control API always binds
  to `127.0.0.1`.
- **R3.** The `api` and `web` workers are started with the proxy-header options enabled so URLs built behind a
  TLS-terminating proxy use the original scheme and host. The `api` and `kg` workers are told the supervisor's
  port, and `api` the knowledge-graph port, through environment variables.
- **R4.** Each worker runs in its own session and is stopped when its parent dies. Stopping a worker sends a
  terminate signal and kills it when it has not exited within its stop timeout (10 s for `api`, 15 s for `kg`, 5 s
  for the others).
- **R5.** ChromaDB's data directory is `<vault>/.vault-files/chromadb`, created at start.

**Crash handling**

- **R6.** The supervisor checks the workers every 2 seconds. A worker that died is restarted after a delay that
  starts at 1 second and doubles after each restart, up to 30 seconds; the delay resets when the worker is seen
  alive.
- **R7.** A worker that dies within 5 seconds of starting three times in a row is given up on: it is not restarted
  again, the log says so, and `/supervisor/status` shows `given_up`. A worker that ran longer before dying resets
  the count.
- **R8.** Compute leases held by a worker are released when it is restarted, whether after a crash or on request.

**Control API** (loopback only)

- **R9.** `GET /supervisor/status` returns, per worker, `pid`, `alive`, `restart_count`, `memory_mb` and
  `given_up`, plus the compute-pool state and system information (CPU count, memory).
- **R10.** `POST /supervisor/restart/{name}` restarts the named worker, releases its leases, clears its given-up
  state and resets its backoff; an unknown name is 404. The API process exposes it to clients as
  `POST /supervisor/restart/{name}`; a restart of `api` answers before restarting.
- **R11.** The control API's leasing routes are specified in [Compute pools](compute-pools.md).

**Configuration reload**

- **R12.** `POST /reload` reads the configuration file again. A file that does not parse or validate, or whose
  `[[compute_pools]]` the supervisor refuses, is answered with 422 before anything is applied, and the running
  configuration and pools are unchanged. At startup the same faults stop `prismarium serve`.
- **R13.** It compares the new configuration with the active one and rebuilds only the parts that changed: the
  vault (`vault_root`), Zotero (`sources.zotero`), the retrieval and semantic index (`retrieval`), and chat (`chat`,
  or `llm.host`). Everything else is read when it is used and needs no rebuild. The response lists the sections that
  changed and those reloaded.
- **R14.** `POST /reload` always asks the supervisor to re-read the compute pools. The response says whether that
  succeeded; an unreachable supervisor is reported, not an error.
- **R15.** `POST /reload/vault`, `/reload/zotero`, `/reload/indexer`, `/reload/chroma` and `/reload/chat` rebuild
  one part unconditionally, and `POST /reload/ui` remounts the built UI.
- **R16.** The supervisor and the workers use the same order to find the configuration file: the file named by
  `PRISMARIUM_CONFIG`, then `~/.config/prismarium/config.toml`, then `./config.toml`, then
  `./prismarium-config.toml`.

## Non-goals

Restarting the supervisor itself, supervising more than one server, and reloading the bind host or ports (these are
options of the command and need a restart).

## Interfaces

- Command: `prismarium serve --host --port --web-port --chroma-port --kg-port --supervisor-port --reload`.
- Control API: `GET /supervisor/status`, `POST /supervisor/restart/{name}`, `POST /supervisor/resources/*`.
- API routes: `POST /reload`, `POST /reload/{vault,zotero,indexer,chroma,chat,ui}`, `POST /supervisor/restart/{name}`.

## Acceptance

Tests are in `tests/unit/server/test_supervisor_processes.py` unless another file is named.

| Requirement | Test |
|---|---|
| R1, R2, R3, R5 | `test_main_starts_the_four_workers_with_their_hosts_ports_and_environment` |
| R4 | `test_a_worker_starts_in_its_own_session_and_dies_with_its_parent`, `test_stopping_a_worker_terminates_it_and_kills_it_only_after_the_timeout`, `test_stopping_a_worker_that_is_not_running_does_nothing`, and the stop timeouts in the `main` test |
| R6 | `test_the_restart_delay_doubles_after_each_restart_up_to_30_seconds`, `test_monitor_loop_does_not_pile_on_a_restart_already_in_progress`, `test_monitor_loop_releases_the_lock_during_its_backoff_wait` (`test_supervisor_monitor.py`) |
| R7 | `test_monitor_loop_gives_up_after_repeated_fast_deaths`, `test_monitor_loop_does_not_give_up_on_slow_deaths`, `test_manual_restart_reset_prevents_immediate_re_give_up` (`test_supervisor_monitor.py`) |
| R8 | `test_a_crash_restart_releases_the_dead_workers_leases`, `test_restart_restarts_releases_leases_and_clears_the_give_up_state` |
| R9 | `test_status_lists_each_worker_the_pools_and_the_system`, `test_an_unknown_path_is_404_for_get_and_post` |
| R10 | `test_restart_of_an_unknown_worker_is_404`, `test_restart_restarts_releases_leases_and_clears_the_give_up_state`, `test_restart_api_worker_responds_before_restarting`, `test_restart_non_api_worker_is_synchronous` (`test_supervisor_restart_route.py`) |
| R11 | see [Compute pools](compute-pools.md) |
| R12 | `test_reload_invalid_config_returns_422_and_leaves_active_config`, `test_reload_with_malformed_compute_pools_is_refused_and_applies_nothing` (`test_reload_routes.py`); `test_reload_with_a_malformed_pool_section_answers_422_and_keeps_the_pools`, `test_the_supervisor_does_not_start_with_a_malformed_pool_section` (`test_supervisor_processes.py`); `test_reload_config_reports_a_refused_configuration_and_that_nothing_was_reloaded` (`test_cli_commands.py`) |
| R13 | `test_reload_single_section_change_calls_only_that_helper`, `test_reload_no_changes_reports_empty`, `test_reload_chat_rebuilds_chat_agent` (`test_reload_routes.py`), `test_config_reload.py` (eight tests) |
| R14 | `test_reload_supervisor_unreachable_reports_false` (`test_reload_routes.py`) |
| R15 | `test_reload_vault_points_the_server_at_the_configured_vault`, `test_reload_zotero_rebuilds_the_client_and_reports_its_state`, `test_reload_indexer_stops_the_old_client_and_starts_a_new_one`, `test_reload_chroma_stops_the_old_indexer_and_starts_a_new_one`, `test_reload_chat_rebuilds_chat_agent` (`test_reload_routes.py`), `test_reload_ui_mounts_the_built_ui_when_it_exists` (`test_operations_routes.py`) |
| R16 | `test_read_raw_config_*` in `test_supervisor_resources.py` |

## Known gaps

- After a reload removes a pool, the supervisor's status answers with an error; see
  [suspected bugs](../suspected-bugs.md#removing-a-compute-pool-by-reload-breaks-supervisorstatus).
- The module docstring of `supervisor.py` listed three workers; there are four.

## Related

[Compute pools](compute-pools.md), [Access control](access-control.md), [ADR-012](../adr/ADR-012-process-supervision.md).
