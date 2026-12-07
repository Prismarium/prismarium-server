# Search

- **Status:** implemented
- **Modules:** `server/search_routes.py`, `services/chroma_service.py`
- **Verified against code:** `main` at `d16891d`; read `server/search_routes.py`, `services/chroma_service.py`,
  and `ollama_deep_search` in `services/knowledge_graph_client.py`, and checked against
  `tests/unit/server/test_search_routes.py` and `tests/unit/services/test_chroma_service.py`

## Goal

Find the notes and papers in the vault that answer a question: quickly by words, and by meaning when words do not
match. Search reads the vault; it never changes it.

## Requirements

**Keyword search**

- **R1.** `GET /search?q=` requires a non-empty `q`. It returns at most 30 results, each `{slug, title, excerpt,
  score}`, best first. A query with no usable terms returns an empty list.
- **R2.** Only Markdown files in the vault are searched (`.md`; hidden and build directories are skipped). A file
  that cannot be read is skipped.
- **R3.** The query is split on whitespace, lower-cased and stripped of double quotes. A file scores one point per
  term found in its text, four more per term found in its title, three more when every term is found, and half a
  point per word-stem it shares with the query (title plus the first 500 characters of the text). A file scoring zero
  is not returned.
- **R4.** The excerpt is the first line, trimmed to 200 characters, that contains any term, or empty. The text searched
  is the whole file including its front-matter, so a `title:` line can be the excerpt and a term in it counts as a hit.
- **R5.** The title is the node's title, or the file name when the node cannot be parsed.
- **R6.** The index is rebuilt at search time: a file is re-read only when its modification time changed, and
  deleted files are dropped.

**Deep search**

- **R7.** `GET /search/deep?q=` requires a non-empty `q`. It combines the knowledge graph's ranking with the semantic
  index and returns `{slug, title, excerpt, score, reason}`. No language model is called.
- **R8.** Candidates come from the top 30 knowledge-graph nodes (scores divided by the highest) and from the semantic
  index's top results; a file in both keeps the higher score. The best 15 files are kept, each file once.
- **R9.** Each result's score is raised by 0.05 per word-stem its title or first 500 characters share with the
  query. The title is the node's, falling back to the slug; the excerpt is the first 200 characters of the body.
- **R10.** When that produces nothing, the result falls back to the graph's ranked nodes, padded with up to 10 keyword
  results at 30 % of their score, cut to 20. When the graph has nothing either, the result is keyword search alone,
  cut to 20.

**Semantic index**

- **R11.** The semantic index holds an embedding per chunk of each Markdown file, except files under `chats/`. A
  chunk is at most about 200 tokens (4 characters each), split at sentence and paragraph boundaries. After a file is
  re-embedded the index holds exactly its current chunks: a file that became shorter loses the chunks past its new
  end, and when those cannot be removed the edit is not recorded and is retried.
- **R12.** Embeddings come from the configured provider: Ollama's `/api/embed`, or an OpenAI-compatible
  `/v1/embeddings` when the provider is `llama_cpp`. A failure returns nothing and skips that file.
- **R13.** 20 seconds after start the whole vault is scanned; afterwards files changed on disk are re-embedded
  within a minute. A file is skipped when its modification time equals the one recorded in the manifest, and a
  deleted file's chunks are removed.
- **R14.** Indexing needs a compute lease from the supervisor. When none is granted the scan or batch is skipped
  and the files are retried on the next cycle; deletions never wait for a lease.
- **R15.** A query is embedded with interactive priority, matched against the chunks, and each file takes its best
  chunk's cosine similarity as its score. Files scoring under 0.5 are dropped, so a topic the vault does not cover
  returns nothing.
- **R16.** When the embedding model in use differs from the one the index was built with, the index is not used:
  queries return nothing and files are not re-embedded.

## Non-goals

Searching attachments (PDF, HTML) directly, phrase or boolean syntax, per-user result filtering, and relevance
feedback.

## Interfaces

- Routes: `GET /search`, `GET /search/deep`. The chat tools `search_vault` and `recall` use the same indexes.
- Configuration: `[retrieval]` with `retrieval.provider`, `retrieval.embedding_model`, `retrieval.ollama_base_url`
  (the host that serves embeddings) and `retrieval.chroma_port`; the compute pools.
- Files: the Chroma store, and beside it in `<vault>/.vault-files/chromadb/` the indexer's `manifest.json` (file to
  modification time) and `embedding_model.json` (the model that built the collection). Deleting the folder resets the
  index and the manifest together; a manifest left in the old visible `<vault>/chromadb/` folder is not read.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `TestTextSearch` (empty vault, body match, no match, non-empty `q`), `test_returns_at_most_30_results_best_first` |
| R2 | `test_only_markdown_files_are_searched`, `test_hidden_directories_are_skipped` |
| R3 | `test_title_match_scores_higher_than_body_only_match`, `test_scores_are_a_point_per_term_four_for_a_term_in_the_title_three_when_every_term_matches_and_half_a_point_per_shared_stem`, `test_quotes_around_a_term_are_ignored` |
| R4 | `test_the_text_searched_includes_the_front_matter_so_a_title_line_can_be_the_excerpt`, `test_the_excerpt_is_the_first_line_with_a_term_cut_to_200_characters` |
| R5 | `test_the_title_is_the_nodes_title_and_the_file_name_when_it_cannot_be_read` |
| R6 | `test_a_file_is_reread_only_when_it_changed_and_deleted_files_disappear`, `test_an_unchanged_file_is_not_read_again_by_the_next_search` |
| R7, R10 | `test_uses_ollama_results_when_available` (the name is out of date: no model is called), `test_falls_back_to_graph_ranked_nodes_when_ollama_empty`, `test_falls_back_to_text_search_when_graph_not_built`, `test_the_graph_fallback_adds_up_to_ten_keyword_results_at_30_percent`, `test_with_nothing_from_the_graph_the_answer_is_keyword_search_alone_cut_to_20` |
| R8 | `test_each_file_appears_once_with_the_better_of_its_scores_and_the_best_15_are_kept`, `test_two_candidates_for_the_same_file_give_one_result` |
| R9 | `test_a_stem_shared_with_the_query_raises_the_score_by_five_hundredths_each`, `test_the_title_falls_back_to_the_slug_and_the_excerpt_is_the_first_200_characters_of_the_body` |
| R11 | `test_chunk_markdown_*`, `test_full_index_skips_chats_directory`, `test_a_file_that_gets_shorter_loses_the_chunks_past_its_new_end`, `test_editing_one_file_leaves_another_files_chunks_alone`, `test_a_file_that_grows_gains_chunks_and_keeps_none_stale`, `test_when_the_old_chunks_cannot_be_removed_the_edit_is_retried_not_recorded` (on a real in-memory Chroma) |
| R12 | `test_embed_texts_*`, `test_upsert_file_skips_on_embedding_failure` |
| R13 | `test_the_manifest_and_the_embedding_model_record_are_kept_under_the_hidden_state_folder`, `test_indexing_leaves_no_chromadb_folder_among_the_vaults_own`, `test_a_manifest_in_the_hidden_folder_is_read_when_the_client_starts`, `test_a_manifest_left_in_the_old_visible_folder_is_not_read`, `test_upsert_file_skips_when_mtime_unchanged`, `test_delete_file_removes_from_manifest`, `test_loop_requeues_the_batch_when_a_cycle_raises`, `test_process_incremental_*` |
| R14 | `test_full_index_skips_when_lease_denied`, `test_process_incremental_requeues_files_when_lease_denied`, `test_process_incremental_deletion_unaffected_by_lease_denial` |
| R15 | `test_query_returns_ranked_file_scores`, `test_query_drops_hits_below_relevance_floor`, `test_query_leases_with_interactive_priority`, `test_query_empty_collection_returns_empty` |
| R16 | `test_check_embedding_model_*`, `test_query_returns_empty_without_embedding_when_mismatched`, `test_upsert_file_skips_when_mismatched` |

## Known gaps

- The docstring of `GET /search/deep` said that Ollama reasons over the graph; no model is involved.

## Related

[Knowledge graph indexer](knowledge-graph-indexer.md), [Chat](chat.md), [ADR-009](../adr/ADR-009-hybrid-retrieval-architecture.md).
