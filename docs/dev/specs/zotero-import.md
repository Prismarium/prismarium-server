# Zotero access, import and promotion

- **Status:** implemented
- **Modules:** `server/zotero_routes.py`, `integrations/zotero/client.py`, `integrations/zotero/__init__.py`
- **Verified against code:** `main` at `d16891d`; read `server/zotero_routes.py`, the attachment routes in
  `server/app.py`, and the read methods of `integrations/zotero/client.py`, and checked against
  `tests/unit/server/test_zotero_routes.py` and `tests/unit/server/test_chat_route.py`. No real Zotero library was
  contacted.

## Goal

Let a researcher browse their Zotero library from Prismarium and bring an item into the vault as a source note, and
let them keep a file a chat produced or received as a permanent note.

## Requirements

**Reading Zotero**

- **R1.** Zotero counts as available when an API key and a library are configured, and `GET /zotero/status` reports
  `{mode: "web-api", available, reachable}`; `reachable` is a live check made only when available. A key or library
  named through `api_key_env` or `library_id_env` whose variable is not set makes the configuration unresolvable: the
  server still starts, logs a warning and runs with Zotero not configured (Zotero is optional, and a deployment may
  leave the secret out), while `prismarium status` names the missing variable.
- **R2.** `GET /zotero/collections` returns the library's collections, at most 100 and without trashed ones. A
  failure is 503.
- **R3.** `GET /zotero/items` returns every item of the library, or of `collection`, or the items matching `q`; with
  both, `q` is applied by Zotero within the collection. Each item has the fields `to_dict()` gives, including
  `authors` and `year`. A failure is 503.
- **R4.** `GET /zotero/items/relevance` returns the same items with a `graph_relevance_score` and
  `graph_relevance_matched` entities, highest first. The score is how much the item's title, abstract and tags
  overlap entity labels already in the knowledge graph. Nothing is added to the graph. An empty library makes no
  graph call, and a Zotero failure is 503.
- **R5.** `GET /zotero/stats` returns the item count, counts per item type, the number of items without a DOI,
  without an abstract and without authors, and `quality_score = 100 - (missing / (3 × items)) × 100`; an empty
  library scores 100.
- **R6.** `POST /zotero/sync-pending` writes the queued offline Zotero actions: 0 and nothing to do when the queue
  is empty, 503 when offline, otherwise `{synced, failed, pending_before}`.

**Import**

- **R7.** `POST /zotero/import/{key}` is 404 when Zotero has no such item, and also when the lookup itself fails.
- **R8.** An item already in the vault, recognized by the `zotero_key` in a source's front-matter, is returned as it
  is, with status 201, and nothing is created.
- **R9.** Otherwise the item's PDF is taken from its Zotero child attachment. When there is none, a PDF is tried from
  the item's URL when that is an arXiv abstract page or ends in `.pdf`, and from the DOI when it is an arXiv DOI. A
  download counts only when it starts with `%PDF`.
- **R10.** With a PDF the source's body is the PDF converted to Markdown. Without one it is the abstract, then the
  publication title in bold, the authors, `DOI:` and `URL:` lines, each only when present.
- **R11.** The source is created in `Zotero Imported/` with a citekey made from authors, year and title (when that
  citekey is taken, the first free one made by adding `a`, `b`, ... `z`, `aa`, ... to it, so two papers by the same
  first author in the same year are `smith2024` and `smith2024a`), the item's
  key, authors, tags, year, DOI, URL, journal, volume, issue, pages, item type and publisher. The knowledge graph is
  marked stale, a `vault_change` message with action `create` and the file's path is broadcast to connected clients,
  and the response is the rendered source. Nothing is broadcast when the item is already in the vault or the import
  fails.

**Promoting a chat attachment**

- **R12.** `POST /chats/{slug}/attachments/upload` accepts a JPEG, PDF, SVG, LaTeX or draw.io file (400 for any
  other, checked by content as well as name; 404 for an unknown chat). A JPEG or PDF is stored under the chat's
  `<slug>-attachments/` folder and returned as an asset; the three text kinds are returned inline. No note is
  created.
- **R13.** `POST /chats/{slug}/attachments/promote` creates a note, titled from the request, the caption, or
  `Attachment (<kind>)`, and stores the attachment as its companion file next to it, copied from the stored asset or
  written from the inline value. For a PDF or HTML companion the note's body is generated from it. The note stays
  `type: note`; it is never made a source. A `vault_change` message for the new note is broadcast. A missing chat or
  stored file is 404.

## Non-goals

Writing items back to Zotero from this feature (stream runs do that, see [Research streams](research-streams.md)),
importing a whole collection in one call, and syncing Zotero notes or annotations.

## Interfaces

- Routes: `GET /zotero/status`, `/zotero/collections`, `/zotero/items`, `/zotero/items/relevance`, `/zotero/stats`,
  `POST /zotero/sync-pending`, `POST /zotero/import/{key}`, `POST /chats/{slug}/attachments/upload`,
  `POST /chats/{slug}/attachments/promote`.
- Configuration: `[sources.zotero]`: the key and library identifier are `sources.zotero.api_key` and
  `sources.zotero.library_id`, or the environment variables named by `sources.zotero.api_key_env` and
  `sources.zotero.library_id_env`, which win. See [Zotero](../../wiki/using/zotero.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_zotero_status`, `test_a_missing_zotero_variable_starts_the_server_with_zotero_not_configured`, `test_the_resolver_raises_for_a_missing_variable_which_is_what_status_reports` |
| R2 | `test_zotero_collections_success`, `test_zotero_collections_failure_returns_503`, `test_collections_are_requested_with_a_limit_of_100`, `test_trashed_collections_are_left_out`, `test_a_failure_listing_collections_is_a_zotero_client_error` (`test_zotero_client_reads.py`) |
| R3 | `test_zotero_items_passes_query_through_when_scoped_to_collection`, `test_zotero_items_response_includes_authors_and_year` |
| R4 | `test_zotero_items_relevance_*` (five tests) |
| R5 | `test_zotero_stats_empty_library`, `test_zotero_stats_counts_and_quality` |
| R6 | `test_sync_pending_no_actions_queued`, `test_sync_pending_offline_returns_503`, `test_sync_pending_online_flushes_queue` |
| R7 | `test_zotero_import_404_when_item_not_found`, `test_a_lookup_that_fails_inside_the_client_is_404_not_500`, `test_a_missing_item_and_a_failed_lookup_are_both_none` (`test_zotero_client_reads.py`) |
| R8 | `test_zotero_import_returns_existing_source_if_already_imported`, `_existing_source_response_echoes_original_ext`, `_also_echoes_fields` |
| R9 | `test_the_pdf_is_the_first_child_attachment_with_a_pdf_content_type`, `test_an_item_with_no_pdf_child_has_no_pdf_bytes`, `test_a_failure_finding_or_fetching_the_pdf_is_none` (`test_zotero_client_reads.py`), `test_an_arxiv_abstract_page_url_becomes_the_arxiv_pdf_url`, `test_a_url_ending_in_pdf_is_fetched_as_it_is`, `test_an_arxiv_doi_gives_the_arxiv_pdf_url`, `test_a_download_that_is_not_a_pdf_is_ignored_and_the_next_candidate_is_tried`, `test_a_failed_download_is_skipped_and_nothing_found_is_none`, `test_a_pdf_found_by_url_is_used_when_zotero_has_none` |
| R10 | `test_zotero_import_creates_source_from_abstract_when_no_pdf`, `test_with_a_pdf_the_source_body_is_the_pdf_converted_to_markdown`, `test_without_a_pdf_the_body_is_the_abstract_then_publication_authors_doi_and_url`, `test_a_missing_part_of_the_fallback_body_is_left_out` |
| R11 | `test_zotero_import_creates_source_from_abstract_when_no_pdf`, `test_importing_a_second_paper_with_the_same_first_author_and_year_gets_its_own_citekey` (`test_zotero_routes.py`); `test_a_free_citekey_is_used_as_it_is`, `test_a_taken_citekey_gets_the_next_letter`, `test_the_suffixes_run_from_none_through_a_to_z_and_on_to_aa`, `test_a_gap_left_by_a_deleted_source_is_reused_before_a_later_letter`, `test_the_files_carry_their_own_citekey_and_slug`, `test_the_citation_index_maps_each_citekey_to_its_own_source`, `test_imports_running_at_the_same_time_never_share_a_citekey`, `test_the_manual_create_path_still_refuses_a_taken_citekey` (`test_vault_unique_citekeys.py`), `test_an_import_tells_connected_clients_about_the_new_file`, `test_importing_an_item_already_in_the_vault_broadcasts_nothing`, `test_a_failed_import_broadcasts_nothing` |
| R12 | `test_upload_attachment_writes_file_and_returns_asset_media_node`, `_svg_file_returns_inline_media_node`, `_drawio_file_returns_inline_media_node`, `_tex_file_falls_back_to_filename`, `_rejects_non_jpg_bytes`, `_404_when_chat_not_found`, `test_a_pdf_upload_is_stored_under_the_chats_attachments_folder_and_returned_as_an_asset` |
| R13 | `test_promote_asset_media_node_copies_file_and_returns_note_slug`, `test_promote_inline_media_node_writes_companion_text`, `test_promote_pdf_attachment_generates_real_md_body`, `test_promote_attachment_404_when_chat_not_found`, `test_promoting_an_attachment_tells_connected_clients_about_the_new_note` (`test_chat_route.py`) |

## Known gaps


## Related

[Source](../concepts/source.md), [Zotero item](../concepts/zotero-item.md),
[Vault and nodes](vault-and-nodes.md), [Sync](sync.md).
