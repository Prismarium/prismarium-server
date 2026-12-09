# Persisted formats and their schemas

- **Status:** implemented
- **Modules:** `schema_gov/__init__.py`, `schema_gov/versioning.py`, `schema_gov/registry.py`, `schema_gov/export.py`, `storage/models/__init__.py`,
  `schema_gov/content.py`, `storage/type_registry.py`, `storage/schema_export.py`, `cli/commands/schema.py`,
  `storage/models/vault_models.py`
- **Verified against code:** `main` at `76aa6fd`; read every module named above except the body of
  `vault_models.py`, whose field tables are guarded by `tests/unit/docs/test_entity_fields.py`; checked against
  `tests/unit/schema_gov/`, `tests/unit/storage/` and `tests/unit/cli/`.

## Goal

Let the stored shape of a note, source, chat or stream change over time without breaking files that were written
earlier, and publish the current shape as JSON Schema so other tools can read the files.

## Requirements

**Versioned models**

- **R1.** A versioned model has an integer `schema_version`, and the version it was built for. A stored document with
  no `schema_version` is version 1.
- **R2.** Before any field is validated, a stored document is upgraded one version at a time through the model's
  migration steps, each keyed by the version it upgrades from, until it reaches the current version, and is stamped
  with the current version.
- **R3.** A document whose version is newer than the build supports is refused with an error that names both
  versions. A missing step in the chain is an error that names the version it was missing from. A value that is
  not a dictionary is left to Pydantic's own validation: a model instance is returned as it is, anything else is
  rejected.
- **R4.** Once shipped, a migration step is never changed: each version's upgrade path stays correct for data
  frozen at that version.

**Registry and content**

- **R5.** A registry maps a key to the model class behind it. It can return the class, report whether a key is
  registered, list its keys, and give the JSON Schema of one class or of all, keyed by the stringified key.
- **R6.** The product registers `note`, `source`, `chat` and `stream` under their node types. `get_by_type` loads one
  node by type and slug, and `find` yields the full typed objects of one type, optionally filtered, by listing the
  vault and loading each.
- **R7.** Rich content carries a `format` (`md` by default, `html`, `svg` or `latex`), the text, and the rendered HTML
  when known. SVG and LaTeX are accepted as formats and not rendered.

**Schema export**

- **R8.** `prismarium schema export` writes one `<name>.schema.json` file for every registered type and for the
  chat's sub-document models (rich content, turn, tool call, thinking step, cited claim, inference claim, recall
  reference, warrant, inline and asset media) and for the stream run record (see [Research streams](research-streams.md), R21) into the `schemas/` folder of the repository, with sorted keys, and
  reports how many it wrote. A file's name is the part of its key after the last dot.
- **R9.** In an exported node schema `path` is not required: it is derived from where the file is stored, not part of
  its content.
- **R10.** The committed files must equal the live export, and no committed schema file may be left over from a
  model that no longer exists.

## Non-goals

Migrating files on disk in bulk (a file is upgraded when it is read), downgrading, and validating files with the
published schemas (that is for other tools).

## Interfaces

- Python: `VersionedModel`, `TypeRegistry`, `export_schemas`, `RichContent`, `REGISTRY`, `get_by_type`, `find`,
  `storage.schema_export.export_schemas`, `schema_filename`.
- Command: `prismarium schema export`.
- Decision record: [ADR-019](../adr/ADR-019-persisted-format-governance-and-migrations.md).

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_absent_schema_version_is_treated_as_v1` |
| R2 | `test_migration_chain_upgrades_an_old_shape`, `test_current_version_passes_through_unchanged`, `test_migrated_document_is_stamped_with_the_current_version` |
| R3 | `test_raises_for_a_version_newer_than_this_build_supports`, `test_missing_migration_step_raises`, `test_a_model_instance_is_passed_through_untouched`, `test_a_non_dictionary_is_left_to_pydantic_to_reject` |
| R4 | `test_a_shipped_migration_is_unchanged` (one test per shipped chat migration, comparing a hash of its source), `test_every_version_below_the_current_one_has_a_migration_and_each_is_in_the_frozen_list` (`test_migrations_frozen.py`) |
| R5 | `test_get_returns_the_registered_class`, `test_contains`, `test_iterates_registered_keys`, `test_schema_for_returns_json_schema`, `test_all_schemas_keys_by_stringified_key` |
| R6 | `test_registry_maps_every_node_type`, `test_get_by_type_resolves_a_real_note`, `test_get_by_type_resolves_a_real_chat`, `test_find_returns_full_typed_instances_not_summaries`, `test_find_applies_predicate` |
| R7 | `test_defaults_to_markdown_format`, `test_accepts_all_declared_formats`, `test_round_trips_through_model_dump_and_validate` |
| R8 | `test_export_schemas_covers_every_registered_type`, `test_export_schemas_includes_extra_sub_document_models`, `test_schema_filename_uses_the_part_after_the_last_dot`, `test_schema_export_command_writes_one_file_per_schema` |
| R9 | `test_path_is_not_required_in_node_schemas` |
| R10 | `test_committed_schemas_match_the_live_models`, `test_no_orphaned_committed_schema_files` |

## Known gaps

None known.

## Related

[Vault and nodes](vault-and-nodes.md), [Chat session graph](chat-session-graph.md), [Data models](../data-models.md).
