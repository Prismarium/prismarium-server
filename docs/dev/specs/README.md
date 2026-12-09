# Specifications

A specification says what a feature does and must do, precisely enough that someone can build,
change or test it without reading the implementation first.

Each kind of knowledge has one home:

| Kind | Home | Answers |
|---|---|---|
| Ontology | [ontology.md](../ontology.md) | What exists, how it relates, and which rules always hold |
| **Specification** | **this folder** | **What each feature does and must do** |
| Decision | [adr/](../adr/README.md) | Why a significant choice was made |

A spec does not repeat an entity's fields (those are in [Data models](../data-models.md#entity-fields) and the model) and does
not argue for a decision (that is an ADR). It links to both.

## Index

| Spec | Status |
|---|---|
| [Access control](access-control.md) | implemented; read, with tests |
| [Search](search.md) | implemented; keyword, deep and semantic search |
| [Knowledge-graph indexer](knowledge-graph-indexer.md) | implemented; indexing read, queries in outline |
| [Vault and nodes](vault-and-nodes.md) | implemented; read, with tests |
| [Vault sync](sync.md) | implemented (server side) |
| [Zotero access, import and promotion](zotero-import.md) | implemented |
| [Literature review](literature-review.md) | deprecated; a legacy prototype, API only |
| [Welcome page](welcome-page.md) | draft; the page exists in basic form, the rest is design |
| [Source discovery and validation](source-discovery.md) | implemented |
| [Duplicate detection](deduplication.md) | implemented |
| [Rendering, citations and untrusted content](rendering-and-safety.md) | implemented |
| [Knowledge-graph views and diagnostics](knowledge-graph-api.md) | implemented |
| [Offline mode and retrying](offline-mode.md) | implemented |
| [Status, logs and the home page](operations.md) | implemented |
| [Process supervision and reload](supervision-and-reload.md) | implemented |
| [Compute pools](compute-pools.md) | implemented |
| [The `prismarium` command](cli.md) | implemented |
| [Configuration loading](configuration.md) | implemented |
| [Persisted formats and their schemas](persisted-formats.md) | implemented |
| [Source adapters](source-adapters.md) | implemented |
| [Text helpers and indexed paths](text-and-paths.md) | implemented |
| [Zotero agent (review pipeline)](zotero-agent.md) | partly implemented: the criteria, filters and exports work, but the agent cannot |
| [Research streams](research-streams.md) | implemented, verified |
| [Chat](chat.md) | implemented; read, with tests |
| [Chat session graph](chat-session-graph.md) | implemented; tables, graph and schema versions verified, the UI not |

How much of the code the specs cover is measured in [Specification coverage](../spec-coverage.md).

Each spec's header says which commit it was read against and which parts were only read in outline. A requirement
with no test says so in its Acceptance table; those gaps are the list of what to test next.

## Writing a spec

A new feature starts with a spec. Copy the structure below, one file per feature, named by the
feature (`research-streams.md`, not a number).

```markdown
# <Feature>

- **Status:** draft | partial | implemented | deprecated
- **Verified against code:** the commit it was last checked against, or "not verified"

## Goal
One or two sentences: what problem this solves and for whom.

## Requirements
Numbered, so tests and discussions can cite them. One observable behavior each.

## Non-goals
What this deliberately does not do.

## Interfaces
The routes, files, configuration keys and events this feature exposes or uses.

## Acceptance
A table of requirement → test. A requirement with no test says so.

## Known gaps
Behavior that differs from the requirements, linking to suspected-bugs.md.

## Related
The ontology, data models and ADRs.
```

Requirements describe behavior, not code structure. If the code and a requirement disagree, either
the code is wrong, which goes in [suspected bugs](../suspected-bugs.md), or the requirement is, which
is a spec change. Do not leave them silently different.
