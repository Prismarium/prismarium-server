# Offline mode and the write queue

- **Status:** partly implemented; the queue is built and tested but nothing fills it
- **Modules:** `connectivity.py`, `storage/pending_queue.py`, `services/backoff.py`
- **Verified against code:** `main` at `d16891d`; read `connectivity.py`, `storage/pending_queue.py`,
  `services/backoff.py`, and every place that reads the online flag, and checked against
  `tests/unit/test_connectivity.py` and `tests/unit/storage/test_pending_queue.py`

## Goal

Know whether the server can reach the internet, refuse work that needs it instead of hanging, and keep Zotero writes
that could not be made so they can be replayed later without creating duplicates.

## Requirements

**Connectivity**

- **R1.** The server counts itself online when it can open a TCP connection to `1.1.1.1:53` within 3 seconds. The
  monitor makes this check once when it starts and again every 30 seconds; it assumes offline until the first check
  succeeds. Importing the module starts nothing; the monitor starts on first use.
- **R2.** A change of state calls every registered callback with the new state; a callback that raises is logged and
  does not stop the others or the monitor.
- **R3.** `GET /health` and `GET /status` report `online`. `prismarium status` reports it. A literature review that
  needs an internet source refuses to start while offline (see [Literature review](literature-review.md), R4), and
  `POST /zotero/sync-pending` is 503 while offline when there is anything queued.

**The queue**

- **R4.** The queue is a JSON file, `./data/pending_writes.json` relative to the server's working directory, holding
  `{version, actions}`. Each action has an id, a type, a timestamp, its data, an optional collection key, an attempt
  count and the last error. A file that cannot be parsed, or has no `actions`, becomes an empty queue.
- **R5.** `enqueue(type, data, collection_key)` appends an action and writes the file at once. The types are
  `save_paper`, `create_collection` and `add_to_collection`.
- **R6.** `flush(client)` tries each action in order. A `save_paper` whose DOI, or whose normalized title, already
  matches an item in Zotero is dropped and counted as done: Zotero wins. Otherwise the action counts one attempt and
  is carried out; success removes it, failure keeps it with the error, and an unknown type fails. An action that has
  already used three attempts is dropped with a warning when the next flush meets it. `flush` returns the number
  that succeeded and the number that failed.
- **R7.** A failed Zotero lookup during that duplicate check does not stop the write.

**Retrying**

- **R8.** `retry_with_backoff(attempt, is_success, max_wait, base_delay, max_delay, jitter)` calls `attempt` at
  least once, then again after delays that start at 0.25 s, double up to 2 s and vary by ±20 %, until it succeeds or
  `max_wait` (default 10 s) has passed, and returns the last result either way. Compute leases use it
  (see [Compute pools](compute-pools.md), R13).

## Non-goals

Queuing anything other than Zotero writes, working offline in the browser (that is the PWA's job), and detecting a
partial outage such as a source that is down while the internet is up.

## Interfaces

- Python: `connectivity.monitor`, `PendingWriteQueue`, `retry_with_backoff`.
- Routes: `GET /health`, `GET /status`, `POST /zotero/sync-pending`.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_returns_true_when_socket_connects`, `test_returns_false_on_oserror`, `test_initial_state_before_start`, `test_start_probes_and_sets_is_online_true`, `_false`, `test_start_launches_daemon_thread`, `test_start_idempotent`, `test_does_not_start_on_construction`, `test_starts_on_first_attribute_access`, `test_reachability_is_checked_against_one_one_one_one_port_53_with_a_three_second_timeout`, `test_the_monitor_checks_again_every_thirty_seconds` |
| R2 | `test_callbacks_fired_on_status_change`, `test_callback_exception_does_not_propagate`, `test_on_change_registers_callback` |
| R3 | `test_sync_pending_offline_returns_503` (`test_zotero_routes.py`), `test_health_reports_ok_and_the_online_flag`, `test_status_reports_every_part` (`test_operations_routes.py`) |
| R4 | `test_corrupt_json_resets_to_empty_queue_instead_of_raising`, `test_json_missing_actions_key_resets_to_empty_queue` |
| R5 | `test_enqueue_writes_the_file_at_once_and_a_new_queue_reads_it_back`, `test_save_paper_dispatched` and its siblings |
| R6 | `test_duplicate_doi_action_dropped_not_written`, `test_new_paper_is_written`, `test_empty_queue_returns_zeros`, `test_save_returns_none_raises_and_retains_action`, `test_create_collection_returns_none_raises_and_retains`, `test_unknown_action_type_is_dropped_as_failure`, `test_exceeded_attempts_dropped`, `test_doi_match_returns_true`, `_title_match_returns_true`, `_case_insensitive` |
| R7 | `test_zotero_error_falls_through_to_write` |
| R8 | `test_it_calls_the_attempt_once_and_returns_when_it_succeeds_at_once`, `test_it_retries_until_the_attempt_succeeds`, `test_the_delay_starts_at_the_base_and_doubles_up_to_the_maximum`, `test_it_gives_up_after_max_wait_and_returns_the_last_result`, `test_the_last_sleep_never_goes_past_max_wait`, `test_the_delay_varies_by_the_jitter_fraction_in_both_directions`, `test_it_always_calls_the_attempt_at_least_once_even_with_no_time_to_wait` (`test_backoff.py`) |

## Known gaps

- Nothing adds an action to the queue and nothing flushes it at startup, so the queue stays empty in practice; see
  [suspected bugs](../suspected-bugs.md#the-offline-write-queue-is-never-filled-and-never-flushed-at-startup).
- The queue file path is relative to the working directory, so it moves with wherever the server was started.

## Related

[Zotero access, import and promotion](zotero-import.md), [Research streams](research-streams.md),
[Literature review](literature-review.md).
