# Zotero agent (review pipeline)

- **Status:** partly implemented: the criteria, filters and exports work, but the agent cannot reach Zotero
- **Modules:** `agents/zotero_agent.py`, `storage/models/zotero_models.py`
- **Verified against code:** `main` at `76aa6fd`; the module was read in full and run once to confirm that it cannot
  reach Zotero; the rest was checked against `tests/unit/agents/test_zotero_agent.py`, which replaces the client
  with a stand-in.

## Goal

Give the literature-review pipeline a way to search a Zotero library by topic, collection, type, tag and years, and
to export what it finds in one standard record. [Zotero access, import and promotion](zotero-import.md) is the
working route to Zotero used by the rest of the server; this agent is the review pipeline's older path.

## Requirements

- **R1.** An agent is built from a Zotero configuration that has both an API key and a library identifier, and
  refuses to be built otherwise.
- **R2.** Search criteria hold an optional query, collection keys, item types, tags, a year range and a limit. The
  limit is 1 to 1000 and defaults to 100. An item type must be a Zotero item type. A year range must have its start
  no later than its end, with years between 1000 and 3000.
- **R3.** To search, the agent reads, in this order of preference, the named collections, or the items matching the
  query, or the library's items; then applies the filters: item type; tag, compared without regard to case; and
  year, inclusive, which drops items with no year.
- **R4.** `find_collections_by_name` returns the collections whose name contains the text, without regard to case.
- **R5.** `get_academic_papers` asks for journal articles, conference papers, preprints and theses.
  `get_recent_papers(years_back)` asks for the years from `years_back` years ago to this year.
  `get_papers_by_topic(topic)` searches for the topic and adds up to three collections whose name contains it.
- **R6.** `export_papers_metadata` returns one record per paper with its key, type, title, authors, abstract,
  publication, volume, issue, pages, date, year, DOI, URL, tags, collections, citation key and whether it is an
  academic paper.
- **R7.** A Zotero error while searching or listing collections gives an empty list, and one while summarizing the
  library gives a summary that carries the error.

## Non-goals

Writing to Zotero, and anything the server's own Zotero client already offers.

## Interfaces

- Python: `ZoteroAgent`, `ZoteroSearchCriteria`, `ZoteroLibrarySummary`, `ZoteroItemExport`. Used only by the
  coordinator; see [Literature review](literature-review.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_an_agent_needs_both_an_api_key_and_a_library_id` |
| R2 | `test_criteria_default_to_a_limit_of_100`, `test_criteria_limit_must_be_between_1_and_1000`, `test_criteria_reject_an_unknown_item_type`, `test_criteria_reject_a_bad_date_range`, `test_criteria_accept_a_valid_date_range` |
| R3 | `test_filters_keep_only_the_requested_item_types`, `test_filters_match_tags_case_insensitively`, `test_filters_by_year_inclusive_and_drop_undated_items`, `test_filters_leave_everything_when_no_criteria_are_set`, `test_named_collections_are_read_before_the_query_and_the_library`, `test_with_no_collections_the_query_is_searched_with_the_limit`, `test_with_neither_the_librarys_items_are_read_and_then_filtered` (these use a stand-in client that returns raw records, because the real agent has no client) |
| R4 | `test_find_collections_matches_a_case_insensitive_substring` |
| R5 | `test_academic_papers_ask_for_the_four_paper_types`, `test_recent_papers_asks_for_the_last_n_years`, `test_topic_search_adds_up_to_three_matching_collections` |
| R6 | `test_export_returns_one_standard_record_per_paper` |
| R7 | `test_a_zotero_error_while_searching_gives_no_papers`, `test_a_zotero_error_while_listing_collections_gives_none`, `test_a_zotero_error_while_summarizing_gives_a_summary_that_carries_the_error`, `test_a_library_summary_counts_collections_item_types_academic_papers_and_the_year_range` |

## Known gaps

- The agent's client is never set, so it cannot read Zotero at all; the coordinator hides this. See
  [suspected bugs](../suspected-bugs.md#zoteroagent-cannot-run-its-client-is-never-set).

## Related

[Literature review](literature-review.md), [Zotero access, import and promotion](zotero-import.md),
[Zotero item](../concepts/zotero-item.md).
