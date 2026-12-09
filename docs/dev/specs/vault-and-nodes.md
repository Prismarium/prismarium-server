# Vault and nodes

- **Status:** implemented
- **Modules:** `services/vault.py`, `server/notes_routes.py`, `services/source_reader.py`, `server/upload_utils.py`
- **Verified against code:** `main` at `d16891d`; read `services/vault.py` (identity, resolution, create, save,
  move, rename, delete, path safety, locking), `server/notes_routes.py` and the `/tree`, `/nodes/*`, `/dirs` and
  `/vault/assets` routes in `server/app.py`, and checked against `tests/unit/services/test_vault_public_surface.py`
  and `tests/unit/server/test_notes_routes.py`

## Goal

Keep the user's knowledge as plain files in a folder they own and can edit with any tool, and give the server and
the clients one consistent way to address, read and change those files without losing or corrupting them.

## Requirements

**Layout and identity**

- **R1.** The vault is a directory (`vault_root`, default `~/prismarium-vault`). Notes and sources are `.md` files,
  chats are `.sess` files under `chats/`, streams are `.yaml` files under `streams/`. New nodes are created in
  `notes/`, `Zotero Imported/`, `chats/` and `streams/`; notes and sources can be arranged in any folder afterwards.
- **R2.** A node's front-matter `type` (`note`, `source`, `chat`, `stream`) says what it is; a missing or unknown
  type is `note`. A `.md` file with `type: chat` or `type: stream` is not listed as one.
- **R3.** A node's slug is its file name without the extension, compared case-insensitively after replacing
  characters outside letters, digits, `-`, `_` and `.` by `-`. A file inside a folder can also be addressed by a
  compound slug that writes each `/` as `--` (`papers--smith2020`). A slug that would resolve outside the vault, or
  to a directory, resolves to nothing.
- **R4.** The first file found matches a bare slug when two files in different folders share a stem. The compound
  slug is the unambiguous form, and it is what `move`, `rename` and the sync protocol return.
- **R5.** Directories whose name starts with `.` and the build and version-control directories (`.git`, `.svn`,
  `__pycache__`, `node_modules`, `.venv`, `venv`, `dist`, `build`) are never walked, listed or written to. Index data
  lives in `.vault-files/` for that reason.

**Creating and saving**

- **R6.** A new note's slug is its title lower-cased with every run of other characters turned into `-`, at most 200
  characters, `untitled` when nothing is left. A slug already used by any `.md` or `.sess` is made unique with `-1`,
  `-2`, and so on.
- **R7.** `POST /notes` creates `notes/<slug>.md` with front-matter and returns it rendered. `PUT /notes/{slug}`
  replaces the body and keeps the front-matter, writing through a temporary file so a failed write leaves the
  original; a missing slug is 404.
- **R8.** A Source's citekey is unique across the vault; creating one by hand whose citekey exists is a 409, and an
  import whose citekey exists is given the next free one (see [Zotero access, import and promotion](zotero-import.md), R11).
  `PATCH /notes/{slug}/type` changes a node's type in place.
- **R9.** A Source can have one companion file stored next to its `.md`, with the extension `.pdf`, `.html`, `.htm`,
  `.svg`, `.epub`, `.docx`, `.tex`, `.drawio`, `.jpg` or `.jpeg`. `POST /notes/{slug}/companion` replaces the previous
  companion, answers 400 for another extension or for a node that is not a Source, 413 for a file over 50 MiB, and keeps
  the old companion if the new write fails.

**Moving, renaming, deleting**

- **R10.** `POST /nodes/{slug}/move` with `dest_dir` and `POST /nodes/{slug}/rename` with `title` return the new
  slug. A destination or companion that already exists is a 409 and nothing moves. A `dest_dir` that is absolute,
  contains `..`, or lies in a reserved directory is refused. A companion moves with its node, and a failure moving
  the companion puts the primary file back.
- **R11.** A rename changes the file name from the new title's slug and the `title` in the front-matter. A chat's
  `.sess` is renamed the same way. Links written elsewhere in the vault to the old name (`[[old]]`, `[[old#section]]`,
  `![[old]]`, in the bare, `dir--name` and `vault:/dir/name` forms) are rewritten to the new name, each changed file
  atomically, and connected clients get a `vault_change` for each. Citations (`[[@citekey]]`) and links to other nodes
  are left as they are. Only Markdown files are scanned: a link typed inside a saved chat (a `.sess` file) is not
  rewritten, and would render as broken.
- **R12.** `DELETE /nodes/{slug}` removes the file and its companion; a missing slug is 404.
- **R13.** `POST /dirs` creates a folder inside the vault, and `GET /tree` lists the vault as a tree of folders and
  files, including folders that hold nothing the tree lists; it leaves out hidden entries, the chats and streams
  folders (shown in their own sidebar sections) and the version-control and build folders.
  `GET /vault/assets/{path}` serves a file from the vault only when its extension is one of the allowed asset types
  (images, fonts, `.css`, `.js`, `.map`), 403 when it is not or when the path escapes the vault, 404 when missing.

**Safety**

- **R14.** Every operation that reads and rewrites a file holds a lock on that file's resolved path, taking locks in
  sorted order, and re-resolves the slug after acquiring the lock. Two requests changing the same node therefore
  never lose each other's edit, and a move or delete racing an edit ends in a clean 404 or the new state.
- **R15.** A write is a temporary file renamed into place, so a failure partway leaves the previous content.
- **R16.** After a change, indexing is marked stale and connected clients receive a `vault_change` message with the
  old and new paths (see [Sync](sync.md)).

## Non-goals

Version history, per-node permissions, and folders outside the vault root (symbolic links
inside the vault are followed when walking).

## Interfaces

- Routes: `GET/POST /notes`, `GET/PUT /notes/{slug}`, `POST /notes/sources`, `PATCH /notes/{slug}/source`,
  `PATCH /notes/{slug}/type`, `POST /notes/{slug}/companion`, `GET /notes/{slug}/original`, `GET /notes/{slug}/read`,
  `GET /notes/{slug}/view`, `POST /notes/{slug}/md`, `GET /notes/apa`, `GET /tree`, `POST /nodes/{slug}/move`,
  `POST /nodes/{slug}/rename`, `DELETE /nodes/{slug}`, `POST /nodes/{slug}/taint`, `POST /dirs`,
  `GET /vault/assets/{path}`.
- Concepts: [Note](../ontology.md#note), [Source](../ontology.md#source), [Chat](../ontology.md#chat),
  [Stream](../ontology.md#stream).

## Acceptance

Tests are in `tests/unit/server/test_vault_routes_gaps.py` unless another file is named.

| Requirement | Test |
|---|---|
| R1, R2 | `test_list_notes_empty`, `test_create_note_then_list` (`test_notes_routes.py`), `TestNodeTypeFromFrontmatter`, `test_a_markdown_file_typed_chat_or_stream_is_not_listed_as_a_note`, `test_a_missing_or_unknown_type_is_a_note`, `test_new_nodes_are_created_in_the_default_folders` |
| R3 | `test_finds_md_file_by_slug`, `test_finds_html_file_by_slug`, `test_finds_md_file_by_serialized_dir_slug`, `test_slug_for_relpath_round_trips_*`, `test_compound_slug_*` |
| R4 | `test_bare_slug_still_resolves_when_a_dir_slug_also_exists`, `test_a_bare_slug_finds_the_first_of_two_files_with_the_same_name_and_the_compound_slug_finds_either` |
| R5 | `test_files_in_version_control_build_and_hidden_folders_are_never_found`, `test_nothing_can_be_written_into_a_reserved_or_hidden_folder`, `test_cannot_escape_the_vault_root` |
| R6 | `test_slugifies_title`, `test_slug_disambiguated_on_citekey_collision`, `test_two_long_titles_sharing_a_slugified_prefix_dont_collide` |
| R7 | `test_create_note_then_list`, `test_save_note_updates_body`, `test_save_note_not_found` (`test_notes_routes.py`), `test_saving_a_note_keeps_the_old_text_when_the_write_fails` |
| R8 | `test_concurrent_creates_with_the_same_citekey_lock_out_one_of_them`, `test_finds_citekey_even_with_a_huge_frontmatter_block`, the 409 on `POST /notes/sources` (`test_notes_routes.py`) |
| R9 | `test_upload_companion_rejects_bad_extension`, `_rejects_an_oversized_file`, `_rejects_non_source_slug`, `_attaches_svg`, `test_replacing_extension_removes_stale_companion`, `test_*_reupload_preserves_old_companion_if_write_fails` |
| R10 | `test_absolute_dest_dir_is_rejected`, `test_dotdot_dest_dir_is_still_rejected`, `test_move_node_*`, `test_rename_node_*companion*`, `test_*_rolls_back_the_primary_if_the_companion_rename_fails`, `test_moving_a_node_onto_an_existing_file_is_409_and_nothing_moves`, `test_renaming_onto_an_existing_name_is_409`, `test_renaming_or_moving_a_node_that_does_not_exist_is_404` |
| R11 | `test_rename_node_*`, `test_renaming_a_note_points_links_to_it_at_the_new_name` (`test_vault_routes_gaps.py`); `tests/unit/services/test_vault_rename_links.py` (every link form, sections and transclusions, folders, citations left alone, the route and its broadcasts, a chat rename) |
| R12 | `test_deletes_a_source_companion_too`, `test_deleting_a_node_that_does_not_exist_is_404` |
| R13 | `test_creating_a_folder_makes_it_inside_the_vault`, `test_creating_a_folder_outside_the_vault_or_in_a_reserved_place_is_400`, `test_the_tree_lists_folders_and_files_and_leaves_out_chats_streams_and_hidden_folders`, `test_a_folder_just_created_appears_in_the_tree_before_it_holds_anything`, `test_a_nested_empty_folder_appears_under_its_parent`, `test_a_folder_holding_only_files_the_tree_does_not_list_still_appears`, `test_assets_of_an_allowed_type_are_served`, `test_an_asset_of_another_type_is_403_and_a_missing_one_is_404`, `test_an_asset_path_that_leaves_the_vault_or_enters_a_reserved_folder_is_403` |
| R14 | `test_*_holds_its_file_lock_for_its_whole_duration`, `test_resolves_the_companion_again_after_acquiring_its_lock`, `test_*_reresolves_the_chat_path_after_acquiring_the_lock`, `test_edit_source_returns_404_not_500_on_concurrent_delete` |
| R15 | `test_replacing_extension_preserves_old_companion_if_write_fails`, `test_temp_file_is_removed_when_docu_craft_render_raises`, `test_saving_a_note_keeps_the_old_text_when_the_write_fails` |
| R16 | `test_sync_ws_messages.py` for the message shape, `test_put_new_file_creates_and_broadcasts` (`test_sync_routes.py`); marking stale is covered by the knowledge-graph tests |

## Known gaps

- Two nodes with the same stem in different folders are reachable by the bare slug only as whichever the directory
  walk meets first (R4).
- Moving a node leaves links written with its folder (`dir--name`, `vault:/dir/name`) pointing at the old place, and
  the renderer reports them as broken; bare `[[name]]` links keep working. A rename rewrites them (R11).
- A slug is meant to hold several files in different forms (text, original, image, dashboard), but the code knows one
  companion per Source or Note, so R9, R10 and R12 move and delete only that one. See
  [Slugs and forms](slugs-and-forms.md) and [Suspected bugs](../suspected-bugs.md).
- Creating a node checks only `.md` and `.sess` files for a free slug (R6), so a stray file with the same stem and
  another extension becomes its companion.
- ADR-021 describes an `.html` file as a node with a companion `.md`; this spec and the ontology describe the `.md` as
  the node with an optional `.html` companion. The code resolves both; [Slugs and forms](slugs-and-forms.md) treats
  both as forms of one slug.

## Related

[Sync](sync.md), [Search](search.md), [Zotero import](zotero-import.md), [ADR-021](../adr/ADR-021-vault-node-identifiers.md),
[Ontology](../ontology.md).
