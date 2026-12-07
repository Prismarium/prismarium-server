# Source discovery and validation

- **Status:** implemented
- **Modules:** `agents/search_agent.py`, `storage/models/source_quality.py`, `services/rate_limiter.py`
- **Verified against code:** `main` at `d16891d`; read `agents/search_agent.py`, `integrations/sources/base.py` and
  `__init__.py`, `storage/models/source_quality.py` and `services/rate_limiter.py`; the individual source modules
  were not read beyond their tests. Checked against `tests/unit/agents/test_search_agent.py`,
  `tests/unit/integrations/sources/` and `tests/unit/services/test_rate_limiter.py`.

## Goal

Find candidate papers and books in several external academic sources through one interface, keep what looks like
real academic content, rank it by how much the source can be trusted, and remove the same work found twice, without
exceeding any source's published request limits.

## Requirements

**Sources**

- **R1.** A source is one module that implements `search(query, limit, published_after)` and `probe(timeout)`. The
  six built-in sources are `arxiv`, `semanticscholar`, `pubmed`, `ieee_xplore`, `openlibrary` and `googlebooks`. Each
  has a name that matches its entry in the source registry and in the configuration's valid source names, and a
  star rating from 1 to 5 in the registry.
- **R2.** A source's `search` returns at most `limit` items, and never raises on a network or parse failure: it logs
  and returns nothing. `probe` never raises and by default says the source is reachable.
- **R3.** Each source makes every request through its own rate limiter: a token bucket refilled at its configured
  rate with a burst of one, and an optional hard daily cap counted by UTC day. When the limiter denies a request
  because the wait would be too long or the daily cap is spent, the source logs a warning and returns nothing
  instead of waiting. A source's rate and key can be overridden with `search.source_overrides`; a key is read from
  the environment variable the override names, and `pubmed` runs at 10 requests per second with a key and 3 without.
- **R4.** A request limit of 0 or less is a configuration error.

**Searching**

- **R5.** `SearchAgent.search(query, sources, limit, published_after)` searches the named sources, or
  `search.sources` when none are named. With `search.prefer_high_quality` the sources are searched best-rated first.
  A source name that is not built in is skipped with a log line, and `zotero` is accepted and not searched.
- **R6.** `preflight(sources, timeout)` returns the requested sources whose `probe` says they answer, leaving out
  an unknown source, a source that does not answer in time or is over its quota, and a source whose probe raises.
- **R7.** Papers pass the validation in R8 and R9 when `search.require_academic_validation` is on; books are never
  validated. Each source's papers are scored with that source's own star rating.
- **R8.** A paper is rejected unless it has a title of at least 10 characters, at least one author, a venue, an
  abstract of at least 50 characters, and none of the words `blog post`, `social media`, `news article`,
  `advertisement`, `spam`, `duplicate`, `test document` or `placeholder` as a whole word in its venue or publisher,
  or as its entire title. These words are statements about the kind of content, so a title or abstract that merely
  mentions them (a paper about spam detection) is not rejected.
  Publication-year limits (1990 to 2030) exist in the criteria, but no caller passes a year, so they never apply.
- **R9.** A paper that passes is also rejected when its confidence is below `search.min_confidence_score`
  (default 0.5). Confidence is the share of 1.0 earned from the source's stars (0.06 each, up to 0.30), a long
  enough title (0.15), an author (0.15), a venue (0.10), venue words such as `journal`, `conference` or
  `proceedings` (0.05 each, up to 0.20), and a long enough abstract (0.10).
- **R10.** Across all sources, papers are de-duplicated in this order of signals: the same `arxiv_id`, the same DOI
  (case-insensitive), the same normalized title, or at least five word-stems in common with a paper already kept.
  The first paper seen is kept. Books are de-duplicated separately.
- **R11.** The result holds at most `limit` papers and at most `limit` books in total, not per source, and reports
  `total_found` before that cut, the sources searched, and the query. The per-source figures (quality, found,
  rejected) are printed, not returned.
- **R12.** `published_after`, when given, is passed to each source so a repeated search does not fetch papers older
  than the last run.

## Non-goals

Searching Zotero or the vault, full-text retrieval, ranking by citations, and choosing sources automatically from
the topic.

## Interfaces

- Python: `SearchAgent.search`, `SearchAgent.preflight`, `SearchAgent.available_sources`, `build_sources`,
  `validate_academic_content`, `get_academic_confidence_score`, `RateLimiter`.
- Configuration: `[search]` (`sources`, `default_limit`, `min_confidence_score`, `prefer_high_quality`,
  `require_academic_validation`, `source_overrides`). See [Sources](../../wiki/using/sources.md).
- Used by [Literature review](literature-review.md) and [Research streams](research-streams.md).

## Acceptance

Tests are in `tests/unit/agents/test_search_agent_contract.py` unless another file is named.

| Requirement | Test |
|---|---|
| R1 | `test_every_built_source_name_matches_its_registry_key` (`test_registry.py`) |
| R2 | `test_probe_*` and `test_search_returns_nothing_*` in `test_source_contract.py` (see [Source adapters](source-adapters.md)) |
| R3 | `test_smooths_to_configured_rate`, `test_timeout_denies_when_bucket_empty`, `test_daily_cap_denies_immediately_without_waiting`, `test_daily_cap_not_double_consumed_by_retry_loop`, `test_thread_safe_under_concurrent_callers` (`test_rate_limiter.py`), `test_defaults_without_overrides`, `test_pubmed_runs_ten_times_a_second_with_a_key_and_google_books_gets_its_daily_cap_with_a_key`, `test_an_override_sets_the_rate_and_the_daily_cap`, `test_a_key_named_by_an_unset_variable_stops_the_build_with_a_message_naming_the_source`, `test_a_literal_key_is_used_when_no_variable_is_named` |
| R4 | `test_rejects_non_positive_rate` (`test_rate_limiter.py`) |
| R5 | `test_sources_are_searched_best_rated_first_when_quality_is_preferred`, `test_the_given_order_is_kept_when_quality_is_not_preferred`, `test_an_unbuilt_source_name_and_zotero_are_skipped_without_a_search_or_an_error`, `test_the_search_uses_the_default_sources_when_none_are_named`, `test_an_unknown_source_counts_as_one_star` |
| R6 | `test_preflight_keeps_only_the_sources_that_answer`, `test_preflight_passes_its_timeout_to_each_probe` |
| R7 | `test_invalid_and_low_confidence_papers_are_dropped_and_books_are_never_validated`, `test_validation_can_be_switched_off`, `test_each_star_is_worth_six_hundredths` |
| R8 | `test_a_complete_paper_is_valid`, `test_each_missing_part_gives_its_own_reason`, `test_a_title_of_exactly_ten_characters_and_an_abstract_of_exactly_fifty_pass`, `test_each_excluded_word_as_a_whole_word_in_the_venue_or_publisher_rejects_the_paper`, `test_a_title_that_is_only_an_excluded_phrase_rejects_the_paper`, `test_an_excluded_word_in_a_title_or_abstract_does_not_reject_a_paper_about_it`, `test_papers_about_spam_and_duplicate_detection_are_accepted`, `test_an_excluded_word_inside_a_longer_word_in_the_venue_is_not_a_match`, `test_the_publication_year_limits_exist_but_only_apply_when_a_year_is_given` |
| R9 | `test_confidence_adds_stars_title_authors_venue_venue_words_and_abstract`, `test_venue_words_add_five_hundredths_each_up_to_twenty_hundredths`, `test_a_paper_missing_its_parts_scores_lower_by_exactly_their_weights`, `test_a_paper_under_the_minimum_confidence_is_dropped` |
| R10 | `test_the_same_arxiv_id_is_one_paper_and_the_first_is_kept`, `test_the_same_doi_ignoring_case_and_spaces_is_one_paper`, `test_the_same_title_ignoring_case_is_one_paper`, `test_five_shared_word_stems_make_two_titles_one_paper_and_four_do_not`, `test_books_are_deduplicated_apart_from_papers`, `test_deduplicate_papers` (`test_search_agent.py`) |
| R11 | `test_the_limit_applies_to_the_whole_result_and_total_found_counts_before_the_cut` |
| R12 | `test_published_after_is_passed_to_every_source` |

## Known gaps

- The docstring of `SearchAgent.search` says `limit` is per source; the final cut is overall (R11).

## Related

[Sources](../../wiki/using/sources.md), [Research streams](research-streams.md), [Literature review](literature-review.md),
[Source](../concepts/source.md), [Paper metadata](../concepts/paper-metadata.md).
