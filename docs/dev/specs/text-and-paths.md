# Text helpers and indexed paths

- **Status:** implemented
- **Modules:** `utils/text.py`, `utils/vault_paths.py`, `utils/__init__.py`
- **Verified against code:** `main` at `76aa6fd`; both modules read in full and checked against
  `tests/unit/utils/`.

## Goal

Give the rest of the server one definition of three small rules that must not drift apart: how text is hashed, which
words of a title carry meaning, how a citation key is made, and which vault files an indexer looks at.

## Requirements

- **R1.** `content_hash(text)` is the SHA-256 of the text's UTF-8 bytes as a lower-case hexadecimal string. The same
  algorithm runs in the desktop app, so a change here changes sync.
- **R2.** `significant_words(text)` returns the set of word stems in a text: words are split with the NLTK tokenizer
  after lower-casing, only alphabetic words of more than two letters are kept, English stop-words are dropped, and each
  word is reduced to its Porter stem, so `quantization` and `quantize` give the same stem. The NLTK data is downloaded
  the first time it is missing.
- **R3.** `stem_overlap(a, b)` is the number of stems the two texts share.
- **R4.** `make_citekey(authors, year, title)` is the first named author's last name, lower-cased with everything but
  `a` to `z` removed, followed by the year when there is one (a year of 0 counts). With no named author it uses the
  first word of the title in the same way, and `unknown` when there is no title word either. Blank author names are
  ignored.
- **R5.** `is_relevant_vault_path(path, extensions, extra_exclude_dirs)` is true when the file's extension is one of
  `extensions`, its name does not start with a dot, and no folder in its path is `.vault-files` or `streams` or one of
  the extra folders. The extra folders add to the two always excluded, never replace them.

## Non-goals

Language detection, stemming for languages other than English, and deciding which files an indexer chooses beyond
these exclusions.

## Interfaces

- Python: `content_hash`, `significant_words`, `stem_overlap`, `make_citekey`, `is_relevant_vault_path`.
- Used by [Duplicate detection](deduplication.md), [Sync](sync.md), [Search](search.md),
  [Knowledge-graph indexer](knowledge-graph-indexer.md) and [Zotero import](zotero-import.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_content_hash_matches_known_digest`, `test_content_hash_is_deterministic`, `test_content_hash_is_content_sensitive`, `test_content_hash_handles_non_ascii` |
| R2 | `test_significant_words_stems_and_drops_stop_words_and_short_words`, `test_significant_words_ignores_non_alphabetic_tokens` |
| R3 | `test_stem_overlap_counts_shared_stems` |
| R4 | `test_make_citekey_uses_first_author_last_name`, `test_make_citekey_does_not_drop_year_zero`, `test_make_citekey_falls_back_to_title_first_word_when_no_authors`, `test_make_citekey_falls_back_to_unknown_when_no_authors_and_no_title`, `test_make_citekey_does_not_raise_on_whitespace_only_title_with_no_authors`, `test_make_citekey_ignores_blank_author_strings` |
| R5 | `test_accepts_matching_extension_in_scope`, `test_rejects_non_matching_extension`, `test_rejects_dotfile`, `test_rejects_vault_files_dir`, `test_rejects_streams_dir`, `test_extra_exclude_dirs_are_additive_not_replacing_base_set`, `test_chats_dir_allowed_when_no_extra_exclusion_given`, `test_multiple_extensions_supported` |

## Known gaps

None known.

## Related

[Duplicate detection](deduplication.md), [Sync](sync.md), [Source](../ontology.md#source).
