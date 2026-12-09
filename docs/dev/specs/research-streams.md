# Research streams

- **Status:** implemented
- **Modules:** `services/stream_runner.py`, `services/stream_runs.py`, `server/streams_routes.py`, `agents/analysis_agent.py`
- **Verified against code:** `main` at `0447989`; read `stream_runner.py`, `streams_routes.py`,
  `search_agent.py` and `analysis_agent.py`, and checked against the tests listed below

## Goal

Keep a Zotero collection stocked with papers relevant to a standing query, without the user
repeating the search. Papers accumulate; a stream never removes what an earlier run accepted.

## Requirements

**The stream**

- **R1.** A stream is a vault node stored as `streams/<slug>.yaml` with `title`, `query`, `status`
  (`active`, `paused`, `archived`), `refresh_frequency` (`daily`, `weekly`, `monthly`, `manual`),
  `collection_key`, `total_papers`, `last_updated`, `next_update`, and optionally `description` and
  `tags`. See [Stream](../ontology.md#stream).
- **R2.** Creating a stream writes its file and does nothing else. It does not contact Zotero; the
  collection is created by the first run.
- **R3.** A stream's slug is derived from its title and is unique among streams.
- **R4.** `PATCH` changes `title`, `query`, `description`, `status`, `refresh_frequency` and `tags`;
  `DELETE` removes the stream's file and leaves its Zotero collection untouched. An unknown slug
  is a 404.

**Scheduling**

- **R5.** About 30 seconds after the server starts, and then every 5 minutes, the scheduler runs
  every stream whose status is `active`, whose frequency is not `manual`, and whose `next_update`
  is empty or not in the future. Streams run one after another, and a failure in one does not stop
  the others.
- **R6.** `POST /streams/{slug}/run` runs one stream. Unless `force=true`, a stream whose
  `next_update` is in the future is skipped and the result says it is not due.

**A run**

- **R7.** Each source in `search.sources` is checked first. A source that fails is skipped and
  listed in `sources_skipped`. If none is available the run stops with the error
  `all sources failed preflight`.
- **R8.** The internet sources are searched with the stream's query and `search.default_limit`.
  Results are validated and those under `search.min_confidence_score` are dropped. Across sources,
  a paper is kept once when it shares an `arxiv_id`, a DOI, a normalized title, or at least five
  title word-stems with one already kept.
- **R9.** When Zotero is available the run ensures a collection named after the stream exists and
  stores its key in `collection_key`.
- **R10.** The Zotero library is searched with the query and the same limit. Items not already in
  the collection are filtered and judged for relevance (R12, R13); relevant ones are added to the
  collection.
- **R11.** Each internet result is compared with the collection using the five-level duplicate
  cascade, and one already in the collection is skipped. A paper already in the library is reused; any
  other is saved to the library with no tags. Saving happens before the relevance check, so a
  relevant-looking paper stays bookmarked even when this stream rejects it.
- **R12.** Before any LLM call, a candidate is dropped unless its title shares at least two
  significant word-stems with the query. The filter is off when the query has fewer than two.
- **R13.** The remaining candidates are judged in batches by the LLM against the query. Relevant
  ones are added to the stream's collection; irrelevant ones stay in the library but not in the
  collection. If the LLM fails for a batch, that batch is accepted.
- **R14.** A relevance verdict is per stream: a paper in another stream's collection is still a
  candidate for this one. A new stream therefore treats library items found by older streams as
  ordinary candidates, judges each against its own query, and the same item may sit in several
  collections.
- **R15.** A run never removes an item from a collection.
- **R16.** After a run, `total_papers` grows by the number saved, `last_updated` is now, and
  `next_update` is now plus 1, 7 or 30 days, or empty for `manual`. When nothing could be saved because Zotero was
  unreachable or the stream's collection could not be made, `last_updated` and `total_papers` are left alone and
  `next_update` is one hour from now (still empty for `manual`), so the stream is tried again soon; a forced run
  before the stream was due leaves a later `next_update` as it was.
- **R17.** The result reports `papers_found` (internet and library results), `papers_saved`,
  `papers_skipped_llm`, `sources_used`, `sources_skipped`, `errors` and `accepted`.

**What a run says about the papers it accepted**

- **R19.** `accepted` lists every paper the run added to the stream's collection: its Zotero item key, title, authors
  and URL, a `summary` and a `reason`. A paper the relevance check rejects, or that could not be added to the
  collection, is not listed, and the model is not asked about it again.
- **R21.** Every run that is attempted, whether it was started by the schedule or by `POST /streams/{slug}/run`, writes
  a record of itself as one JSON file, `<vault>/.vault-files/stream-runs/<slug>/<start time>-<id>.json`, with the
  stream's slug and query at the time, whether the run was forced, when it started and finished, its result (the
  fields of R17, so including `accepted`) and the papers the relevance check rejected, with their titles and URLs.
  A run that is skipped because it is not due writes nothing, and one that stops because no source answers is
  recorded. Each run gets its own file, and the program never changes or deletes one, including when the stream is
  deleted. When a record cannot be written the result's `errors` say so and the run is not failed.
- **R20.** The `summary` is written by the model from the paper's title and abstract, as long as
  `analysis.summary_length` asks: one sentence for `short`, 2-3 sentences for `medium`, 4-6 for `long`, 7-10 for
  `detailed`. The `reason` is the model's explanation of why the paper matches the stream's query, from a second
  relevance judgement of that paper on its own. When the model gives no answer, or that judgement is that the paper
  is not relevant, the `reason` is empty; a paper with no abstract has no `summary`. In none of these cases is the
  paper left out of the collection or the run failed.

**Without Zotero**

- **R18.** When Zotero is not available no collection is created and nothing is saved. The result
  carries the error "papers found but not saved", and writes are not queued for later.

## Non-goals

- Tagging saved papers. Streams save without tags; the tagging model in
  [SmartTag](../ontology.md#smarttag) is not built.
- Writing to the vault. Sources enter the vault only by deliberate import
  (`POST /zotero/import/{key}`).

## Interfaces

| Interface | |
|---|---|
| `POST /streams`, `GET /streams`, `GET /streams/{slug}`, `GET /streams/{slug}/view`, `PATCH /streams/{slug}`, `DELETE /streams/{slug}`, `POST /streams/{slug}/run?force=` | the API |
| `streams/<slug>.yaml` | storage |
| `.vault-files/stream-runs/<slug>/*.json` | the run records; internal state, not listed, indexed or synced |
| `search.sources`, `search.default_limit`, `search.min_confidence_score`, `analysis.nltk_dedup_sensitivity`, `llm.max_concurrent_inferences` (how many model calls the analysis agent makes at once) | configuration |
| WebSocket progress and `vault_change` messages | UI updates |

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_returns_stream_with_correct_fields`, `test_yaml_file_written`, `test_optional_fields` (`TestCreateStream`, `test_vault_streams.py`) |
| R2, R4 | `tests/unit/server/test_streams_routes.py` — create, list, get, patch, delete, not found |
| R3 | `test_slug_collision_generates_unique_slug`, `test_slug_collision_increments` (`test_vault_streams.py`) |
| R5 | `tests/unit/services/test_stream_scheduler_and_run.py` — skips paused, archived, manual and not-yet-due; runs overdue and never-run; mixed; continues after an error |
| R6 | `test_not_due_skips_without_force`, `test_force_bypasses_not_due` |
| R7 | `test_all_sources_fail_preflight`, `test_reports_skipped_sources` |
| R8 | `test_deduplicate_papers` (`test_search_agent.py`), `test_the_same_arxiv_id_is_one_paper_and_the_first_is_kept`, `test_the_same_doi_ignoring_case_and_spaces_is_one_paper`, `test_five_shared_word_stems_make_two_titles_one_paper_and_four_do_not` and the confidence and validation tests (`test_search_agent_contract.py`) |
| R9, R10 | `test_library_search_source_saves_relevant_existing_item` |
| R11 | `test_dedup_skips_paper_already_in_collection`, `test_saves_relevant_new_paper_via_zotero_online` |
| R12 | `test_stream_scheduler_and_run.py` |
| R13 | `test_llm_relevance_check_rejects_paper`, `test_the_batch_check_reads_the_numbers_of_the_relevant_items`, `test_the_batch_check_of_no_candidates_is_empty_and_makes_no_call`, `test_a_model_that_gives_no_answer_accepts_the_whole_batch`, `test_a_call_that_raises_accepts_the_whole_batch`, `test_candidates_are_judged_in_batches_with_one_call_each_and_a_failed_batch_accepts_only_itself`, `test_the_batch_prompt_names_the_topic_and_numbers_each_title_with_its_abstract_when_it_has_one` (`test_analysis_agent.py`) |
| R14 | `test_the_same_library_item_is_judged_for_each_stream_and_added_to_each_collection`, `test_library_search_source_saves_relevant_existing_item` |
| R15 | `test_a_run_never_removes_an_item_from_a_collection`, `test_a_library_item_already_in_the_collection_is_neither_judged_nor_added_again` |
| R16, R17 | `test_updates_stream_metadata_after_run`, `test_a_run_with_zotero_unreachable_retries_in_an_hour_and_records_no_update`, `test_a_run_whose_collection_could_not_be_made_retries_in_an_hour`, `test_a_manual_stream_stays_without_a_next_update_when_nothing_could_be_saved`, `test_a_run_that_could_save_still_waits_the_whole_period`, `test_a_forced_run_before_the_stream_is_due_does_not_bring_its_schedule_forward`, `test_a_stream_that_is_overdue_is_retried_in_an_hour_not_left_overdue`, `test_an_accepted_internet_paper_is_reported_with_a_summary_and_a_reason` (`test_stream_run_reports.py`) |
| R19 | `test_an_accepted_internet_paper_is_reported_with_a_summary_and_a_reason`, `test_an_accepted_library_item_is_reported_the_same_way`, `test_the_model_is_asked_about_the_stream_query_and_the_papers_title_and_abstract`, `test_a_paper_the_gate_rejects_is_not_reported_and_the_model_is_not_asked_about_it_again`, `test_a_paper_that_could_not_be_added_to_the_collection_is_not_reported` (`test_stream_run_reports.py`) |
| R20 | `test_the_summary_is_as_long_as_analysis_summary_length_asks`, `test_a_model_that_gives_no_summary_and_no_reason_still_gets_the_paper_reported_and_saved`, `test_a_second_opinion_that_the_paper_is_not_relevant_leaves_the_reason_empty_and_the_paper_accepted`, `test_a_paper_without_an_abstract_is_reported_without_asking_for_a_summary` (`test_stream_run_reports.py`) |
| R21 | `test_a_run_writes_a_record_of_what_it_did_with_the_accepted_and_the_rejected_papers`, `test_a_run_that_stops_because_no_source_answers_is_recorded_too`, `test_a_run_that_is_not_due_writes_no_record`, `test_every_run_gets_its_own_file_and_the_earlier_ones_are_left_as_they_were`, `test_deleting_a_stream_keeps_its_records`, `test_a_record_that_cannot_be_written_is_an_error_in_the_result_and_does_not_fail_the_run`, `test_a_scheduled_run_keeps_its_accepted_papers_in_a_record` (`test_stream_run_reports.py`) |
| R18 | `test_zotero_offline_finds_but_does_not_save` |

## Known gaps


## Related

[Stream](../ontology.md#stream), [ZoteroCollection](../ontology.md#zoterocollection),
[ZoteroItem](../ontology.md#zoteroitem); ontology axioms 2, 4, 12, 13, 14 and 15;
[ADR-007](../adr/ADR-007-research-streams-architecture.md). The user-facing description is
[Research streams](../../wiki/using/streams.md).
