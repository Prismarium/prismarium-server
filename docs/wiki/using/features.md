# Features

Prismarium is a research workspace: a vault of Markdown notes and sources that you can search, chat
with, and grow automatically from Zotero and academic sources. Most of its work runs in the
background and takes a while.

## Vault

The vault is a folder of Markdown files on the server. New files are created in a folder for their type, and
you can reorganize them freely:

| Folder | Holds |
|---|---|
| `notes/` | free-form research notes |
| `Zotero Imported/` | imported papers and references (sources) |
| `chats/` | saved conversations |
| `streams/` | [research streams](streams.md) |

Everything goes through the REST API (`GET /notes`, `PUT /notes/{slug}`, …) and the UI. Links
between notes (`[[slug]]`) are resolved when a note is rendered. The search and graph indexes
Prismarium builds live in a hidden `.vault-files/` folder inside the vault, outside the vault's own
content. The desktop app keeps a synced copy of the vault; see
[Installation](../setup/installation.md).

## Chat

The chat assistant searches your notes and sources (the vault's Markdown files) and calls tools while
it answers:

| Tool | What it does |
|---|---|
| `search_vault` | Semantic search over the embedding index; the default first step |
| `graph_context` | Walks the knowledge graph to answer how things connect |
| `expand_node` | Shows one graph entity's direct neighbours and relationships |
| `god_nodes` | Lists the most-connected hub entities across the vault |
| `surprising_connections` | Lists two-step links between entities that no single document states |
| `suggest_questions` | Proposes follow-up questions, each tied to one vault document |
| `read_source` | Reads a bounded leading excerpt of one document, by slug; a last resort |
| `recall` | Searches the chat's own earlier turns, tool results and claims, and a limited number of the most recently modified other chats, which rank lower |
| `think` | An explicit reasoning step; offered only to models configured with `has_native_reasoning = false` |
| `zotero_search` | Searches your whole Zotero library, including items never imported; offered only when Zotero is available |

Past chats are not part of the search index: only `recall` reaches them.

Each claim in a reply is tagged with what supports it: a specific source in the vault, or an
inference. A chat is stored as a graph of turns, tool calls, claims and regenerated replies, not
a flat transcript; see [the chat session graph](../../dev/specs/chat-session-graph.md).

**Chat instructions.** Settings → Chat instructions is a standing set of your own preferences that
applies to every chat ("keep answers under 200 words"). It starts blank, only you edit it, and it
is stored as `~/.config/prismarium/chat_user_prompt.md` (`GET` and `PUT /chat/user-prompt`).

## Search

- **Search** (`GET /search?q=…`) matches your query against every Markdown file in the vault by keyword. A title match
  scores higher than a body match, a note containing every term gets a bonus, and words that
  share a stem count ("learning" matches "learned"). It returns up to 30 results with an excerpt.
- **Deep search** (`GET /search/deep?q=…`) finds semantically related content without needing
  exact words. It embeds the query, retrieves the closest chunks from the semantic index,
  re-ranks with the knowledge graph, and returns up to 20 results. It is slower.

## Knowledge graph

A background indexer reads the vault's Markdown files (`kg.index_extensions`, default `.md`) one
section at a time, extracts entities and relationships with the `[llm]` backend, and stores them
in an embedded Kùzu database. The graph re-ranks search results and backs the chat's graph
tools. Progress and failures appear in the UI's status panel and in `GET /status` under
`knowledge_graph`.

## Semantic index

A second background indexer embeds the vault's Markdown files in chunks, with the
`[retrieval]` embedding model, into ChromaDB. It keeps per-file modification times so only changed
files are re-embedded, and it records which embedding model built the index: if you later
configure a different model, the mismatch is flagged in `GET /status` under `chroma`.

## Research streams

A stream re-runs a saved search on a schedule and adds the relevant papers to a Zotero collection.
See [Research Streams](streams.md).

## Zotero

Zotero stays your reference library; Prismarium adds papers to it and can import items into the
vault as sources. See [Zotero](zotero.md).

## Duplicate detection

When a stream ingests a paper, it is compared with the existing collection through a cascade that
stops at the first match:

| Level | Method |
|---|---|
| 1 | Same DOI |
| 2 | Same title, normalized |
| 3 | Zotero's own identifier lookup |
| 4 | Title word-stem overlap above a "certain" threshold |
| 5 | Stem overlap above an "ambiguous" threshold, then the LLM decides whether they are the same paper |

`analysis.nltk_dedup_sensitivity` (`low`, `medium`, `high`) sets the levels 4–5 thresholds; see the
[configuration reference](../reference/configuration.md).

**Library cleanup.** `POST /maintenance/deduplicate` looks for duplicate groups across your whole
Zotero library and, for each group, keeps the best item (preferring one with an abstract, a DOI,
more authors and a newer version). Unless `dry_run=true`, **it deletes the others from Zotero.**

```bash
# Preview only: lists what would be deleted
curl -X POST "http://127.0.0.1:8765/maintenance/deduplicate?dry_run=true&sensitivity=medium"
# Poll: GET /maintenance/deduplicate/<job_id>
```

By default it uses levels 1–3, where level 3 is a publication year within one year plus a
matching author last name and first initial. Pass `max_level=5` to include the stem and LLM
levels. Always pass `sensitivity` explicitly: leaving it out currently fails; see
[suspected bugs](../../dev/suspected-bugs.md).

## When you are offline

Searching sources and Zotero both need the internet. A stream run needs a reachable Zotero library; see
[Research Streams](streams.md#without-zotero).
