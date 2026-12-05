# Source adapters

- **Status:** implemented
- **Modules:** `integrations/sources/__init__.py`, `integrations/sources/base.py`, `integrations/sources/arxiv.py`,
  `integrations/sources/semantic_scholar.py`, `integrations/sources/pubmed.py`, `integrations/sources/ieee_xplore.py`,
  `integrations/sources/openlibrary.py`, `integrations/sources/googlebooks.py`,
  `storage/models/api_response_models.py`
- **Verified against code:** `main` at `76aa6fd`; every adapter was read in full and checked against
  `tests/unit/integrations/sources/`. No adapter was called against its real service: the requests and replies are
  the ones in the tests, so a change a service makes to its own format is not caught here.

## Goal

Say exactly what each external service is asked and how its answer becomes a paper or a book, so a new adapter
follows the same contract and a service's quirks are written down. How the adapters are combined, validated and
ranked is in [Source discovery](source-discovery.md).

## Requirements

**Common to every adapter**

- **R1.** An adapter has a `name`, `search(query, limit, published_after)` returning papers and books, and
  `probe(timeout)`. It makes every request through its own rate limiter (see [Source discovery](source-discovery.md),
  R3).
- **R2.** `probe` makes one small request. It is true when the service answers with a status below 500, including
  404, and false for a status of 500 or more, for a request that raises, and, without sending anything, when the
  limiter denies it.
- **R3.** `search` never raises. A limiter denial, a failed request or a reply that cannot be read gives an empty
  result, with a log line.
- **R4.** A single item in a reply that does not validate or parse is skipped and the others are kept. An item with a
  blank title is dropped.
- **R5.** `published_after` is used only where the service can filter by it, and only to the precision it offers
  (R7 to R10). It is ignored by the two book adapters.

**arXiv** (papers; Atom feed, no key; one request per 3 seconds by default)

- **R6.** The query is `all:<query>`, sorted by submission date, newest first, asking for `limit` entries. With a
  date, `submittedDate` is bounded below by that moment to the second. Each entry becomes a paper with the arXiv
  identifier, the abstract page as its URL, `https://arxiv.org/pdf/<id>.pdf`, the date to the day, the journal
  `arXiv` (so validation sees a venue) and no DOI.

**Semantic Scholar** (papers; Graph API; one request per second, with or without a key)

- **R7.** It asks for at most 100 results and the fields id, title, abstract, authors, venue, year, DOI and URL. A
  key is sent as the header `x-api-key`; without one, no header. A date filters by year only (`year=<year>-`).
- **R8.** A paper's date is the year followed by `-01-01`, its URL is the service's own page for the paper id when
  the reply has none, its journal is the venue, authors with an empty name are left out, and it has no PDF address.

**PubMed** (papers; NCBI E-utilities; 3 requests per second, 10 with a key)

- **R9.** A search is three requests, each taking a limiter token: `esearch` for identifiers (sorted by date, at most
  `limit`; with a date, `pdat` from that day to `3000/12/31`), `esummary` for the metadata, and `efetch` for the
  abstract. No identifiers ends the search after the first request. The key, when there is one, goes with every
  request.
- **R10.** The abstract is the text of every abstract part joined by a space, including text inside inline tags; a
  reply that is not valid XML leaves the abstracts empty and still returns the papers. The DOI comes from the
  identifier list, the journal is the full journal name or else the abbreviation, the URL is the PubMed page, and the
  publication date, which PubMed writes freely (`2026 Jul 5`), becomes `YYYY-MM-DD`, `YYYY-MM` or `YYYY`.

**IEEE Xplore** (papers; Metadata API; one request per two seconds; key required)

- **R11.** Without a key `search` returns nothing and `probe` is false, with no request. The key is sent as
  `apikey`, at most 200 records are requested, and a date is sent as `start_year`.
- **R12.** Authors may arrive as a list or as an object holding a list, each by `full_name` or `name`. The URL is the
  reply's own, or `https://ieeexplore.ieee.org/document/<article number>`; an article with neither is dropped. Pages
  are `<start>-<end>` when both exist, and the date falls back to the year.

**Open Library** (books; 3 requests per second, with an identifying User-Agent)

- **R13.** The request carries a User-Agent that names the project. A book's ISBNs are classified by their length after
  hyphens and spaces are removed (10 and 13 digits; others are ignored), its publisher and language are the first
  listed, at most ten subjects are kept, the date is the first publication year, and the URL is the work's page.

**Google Books** (books; no key needed; one request per 2 seconds, with a daily cap of 10,000 when a key is set)

- **R14.** It asks for at most 40 volumes, and sends the key as `key` when there is one. ISBN-10 and ISBN-13 are read
  from the identifiers by type, the cover is the thumbnail or else the small thumbnail, and the URL is the
  volume's info link or else a Google Books search for the title. An item without volume information is skipped.

## Non-goals

Full-text retrieval, following citations, and querying a service more than once to fill a page.

## Interfaces

- Python: `build_sources(search_config)` builds one instance of each; `SOURCE_NAMES` lists them. Configuration and
  keys are in [Sources](../../wiki/using/sources.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_every_built_source_name_matches_its_registry_key` (`test_registry.py`) |
| R2 | `test_probe_is_true_below_500_and_false_at_500`, `test_probe_is_false_when_the_request_raises`, `test_probe_is_false_without_a_request_when_the_limiter_denies` in `test_source_contract.py` |
| R3 | `test_search_returns_nothing_when_the_limiter_denies`, `test_search_returns_nothing_when_the_request_raises`, `test_search_returns_empty_on_http_error` |
| R4 | `test_semantic_scholar_skips_an_item_that_does_not_validate_and_keeps_the_rest`, `test_semantic_scholar_drops_an_item_with_a_blank_title`, `test_arxiv_keeps_good_entries_when_another_is_malformed`, `test_google_books_skips_an_item_without_volume_info`, `test_doc_with_no_language_returns_none` |
| R5 | `test_book_sources_ignore_published_after` |
| R6 | `test_arxiv_filters_by_submission_date_and_sorts_newest_first`, `test_arxiv_without_a_date_sends_no_date_filter`, `test_search_parses_entries`, `test_arxiv_keeps_good_entries_when_another_is_malformed` |
| R7 | `test_semantic_scholar_asks_for_at_most_100`, `test_semantic_scholar_filters_by_year_only`, `test_semantic_scholar_without_a_date_sends_no_year`, `test_api_key_sets_header`, `test_no_key_sends_no_auth_header` |
| R8 | `test_semantic_scholar_reads_year_url_and_has_no_pdf`, `test_search_parses_papers` |
| R9 | `test_search_makes_three_calls_and_parses`, `test_empty_esearch_short_circuits`, `test_pubmed_filters_by_publication_date_and_sorts_by_date`, `test_pubmed_takes_a_rate_limit_token_for_each_of_its_three_requests`, `test_api_key_added_to_every_call` |
| R10 | `test_pubmed_joins_abstract_parts_and_reads_doi_and_journal`, `test_pubmed_without_an_abstract_response_still_returns_the_paper`, `test_normalize_pubdate_variants` |
| R11 | `test_no_api_key_skips_entirely_without_network`, `test_no_api_key_fails_probe`, `test_ieee_sends_the_key_as_a_parameter_named_apikey`, `test_ieee_asks_for_at_most_200`, `test_ieee_filters_by_start_year` |
| R12 | `test_ieee_builds_pages_url_and_date_fallbacks`, `test_parse_article_flat_authors_list`, `test_parse_article_missing_title_returns_none`, `test_parse_article_no_url_returns_none`, `test_search_with_key_parses_articles` |
| R13 | `test_sends_identifying_user_agent`, `test_open_library_classifies_isbns_caps_subjects_and_takes_the_first_publisher`, `test_search_parses_docs` |
| R14 | `test_google_books_asks_for_at_most_40`, `test_api_key_added_to_params`, `test_daily_cap_exhausted_skips_request`, `test_google_books_reads_isbns_cover_and_falls_back_to_a_search_url`, `test_search_parses_items` |

## Known gaps

- The IEEE adapter was written from IEEE's published field names, not from a live reply, and has never run against a
  real key; its rate limit is a placeholder.
- Semantic Scholar and IEEE filter by year, so a stream's "newer than the last run" can still return papers from
  earlier in that year.

## Related

[Source discovery](source-discovery.md), [Sources](../../wiki/using/sources.md),
[Paper metadata](../concepts/paper-metadata.md).
