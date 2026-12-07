# Offline mode and retrying

- **Status:** implemented
- **Modules:** `connectivity.py`, `services/backoff.py`
- **Verified against code:** `connectivity.py`, `services/backoff.py`, and every place that reads the online flag,
  checked against `tests/unit/test_connectivity.py` and `tests/unit/services/test_backoff.py`

## Goal

Know whether the server can reach the internet, and refuse work that needs it instead of hanging. Work that needs
Zotero while it is unreachable is not queued for later.

## Requirements

**Connectivity**

- **R1.** The server counts itself online when it can open a TCP connection to `1.1.1.1:53` within 3 seconds. The
  monitor makes this check once when it starts and again every 30 seconds; it assumes offline until the first check
  succeeds. Importing the module starts nothing; the monitor starts on first use.
- **R2.** A change of state calls every registered callback with the new state; a callback that raises is logged and
  does not stop the others or the monitor.
- **R3.** `GET /health` and `GET /status` report `online`. `prismarium status` reports it. A literature review that
  needs an internet source refuses to start while offline (see [Literature review](literature-review.md), R4).

**Retrying**

- **R4.** `retry_with_backoff(attempt, is_success, max_wait, base_delay, max_delay, jitter)` calls `attempt` at
  least once, then again after delays that start at 0.25 s, double up to 2 s and vary by ±20 %, until it succeeds or
  `max_wait` (default 10 s) has passed, and returns the last result either way. Compute leases use it
  (see [Compute pools](compute-pools.md), R13).

## Non-goals

Queuing writes for later (there is no write queue), working offline in the browser (that is the PWA's job), and
detecting a partial outage such as a source that is down while the internet is up.

## Interfaces

- Python: `connectivity.monitor`, `retry_with_backoff`.
- Routes: `GET /health`, `GET /status`.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_returns_true_when_socket_connects`, `test_returns_false_on_oserror`, `test_initial_state_before_start`, `test_start_probes_and_sets_is_online_true`, `_false`, `test_start_launches_daemon_thread`, `test_start_idempotent`, `test_does_not_start_on_construction`, `test_starts_on_first_attribute_access`, `test_reachability_is_checked_against_one_one_one_one_port_53_with_a_three_second_timeout`, `test_the_monitor_checks_again_every_thirty_seconds` |
| R2 | `test_callbacks_fired_on_status_change`, `test_callback_exception_does_not_propagate`, `test_on_change_registers_callback` |
| R3 | `test_health_reports_ok_and_the_online_flag`, `test_status_reports_every_part` (`test_operations_routes.py`) |
| R4 | `test_it_calls_the_attempt_once_and_returns_when_it_succeeds_at_once`, `test_it_retries_until_the_attempt_succeeds`, `test_the_delay_starts_at_the_base_and_doubles_up_to_the_maximum`, `test_it_gives_up_after_max_wait_and_returns_the_last_result`, `test_the_last_sleep_never_goes_past_max_wait`, `test_the_delay_varies_by_the_jitter_fraction_in_both_directions`, `test_it_always_calls_the_attempt_at_least_once_even_with_no_time_to_wait` (`test_backoff.py`) |

## Related

[Zotero access, import and promotion](zotero-import.md), [Research streams](research-streams.md),
[Literature review](literature-review.md).
