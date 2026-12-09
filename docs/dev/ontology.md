# Prismarium — Application Ontology

The ontology is the shared language of the system. It defines what exists, what it is called,
how it relates to everything else, and which rules are always true.
It is the contract between the developer, the user, Zotero, and the research domain.

Implementation is incremental — the ontology is not.

Pydantic v2 `BaseModel` is the source of truth for all entities. Documentation describes
invariants; code enforces them.

---

## Mental model

```
                   DISCOVERY LAYER (automatic)
        ┌──────────────────────────────────────────┐
        │  internet sources: arxiv, semanticscholar │
        │  library search: Zotero (shared cache)    │
        └──────────────────┬───────────────────────┘
                           │  PaperMetadata (transient)
                           │  ① bookmark-first: save to library
                           │  ② relevance gate: LLM evaluates vs stream.query
                           ▼
        ┌─────────────────────────────────────────────────┐
        │  Zotero Library (shared across ALL streams)      │
        │                                                   │
        │   ZoteroItem ──── ZoteroCollection (stream A)    │
        │       │       └── ZoteroCollection (stream B)    │
        │       │                                           │
        │  same item, different collections = different    │
        │  perspectives on the same paper                  │
        └───────────────────┬─────────────────────────────┘
                            │  deliberate import: POST /zotero/import/{key}
                            ▼
        ┌─────────────────────────────────────────────────┐
        │  Vault (personal second brain)                   │
        │  Source  Note  Chat                              │
        │                                                   │
        │  WikiLink · Transclusion · Citation              │
        └──────────────────────────────────────────────────┘
```

The key separation:

| Layer | What it holds | Who writes | Who reads |
|---|---|---|---|
| Internet / library | raw academic papers | external APIs | SearchAgent |
| Zotero library | bookmarks of discovered papers | streams (automatic) | user, streams |
| Zotero collection | papers accepted by ONE stream | stream run | user |
| Vault | things you actively work with | user (via import) | Knowledge graph indexer, Chat |

---

## Entities

| Entity | What it is |
|---|---|
| [Stream](#stream) | Named, persistent search subscription |
| [SearchCriteria](#searchcriteria) | Query and source filters for a stream |
| [PaperMetadata](#papermetadata) | Raw search result from any source (transient) |
| [SmartTag](#smarttag) | Auto-applied label derived from paper content (design) |
| [ZoteroItem](#zoteroitem) | Bookmark: "we know this paper exists" |
| [ZoteroCollection](#zoterocollection) | Stream acceptance journal: papers a stream's LLM gate approved |
| [Source](#source) | External content deliberately imported into the vault |
| [Note](#note) | Personal, editable synthesis: the intellectual layer |
| [Chat](#chat) | Saved LLM session grounded in vault nodes |
| [Claim](#claim) | Per-claim attribution node (`CitedClaimNode` or `InferenceNode`) on a chat turn |
| [Dashboard](#dashboard) | Design: a `.mdd` file, Markdown with domain blocks that load live data |
| [GraphNode](#graphnode) | Design: a vault node as a vertex of the knowledge graph. The code builds a graph of LLM-extracted entities instead |
| [WikiLink](#wikilink) | `[[slug]]`: navigate to a vault node |
| [Transclusion](#transclusion) | `![[slug]]`: embed a node's content inline |
| [Citation](#citation) | `[[@citekey]]`: reference a Source |

The chat's own internal flow, as nodes and edges (turns, tool calls, claims, thinking steps), is the
[chat session graph](specs/chat-session-graph.md). It is distinct from the knowledge graph.
Each entity's fields are in [Data models](data-models.md#entity-fields).

### Names and forms

A **slug** is the name of a node: its file name without the extension, with the folders in front of it written with
`--` when needed (`papers--smith2020`). It names a place, not a file. The same slug can hold several files, each a
different **form** of one thing, told apart by extension. A person walks the vault by slug and picks a form.

One slug, `resume`, with four forms:

| File | Form | Role |
|---|---|---|
| resume.md | text | What the indexers, search and chat read, and what `[[resume]]` links to |
| resume.pdf | original | The PDF version, for reading; not indexed |
| resume.mdd | dashboard | A [dashboard](#dashboard) about the same subject, for example how its content changes over time |
| resume.png | image | A graphical print of it; not indexed |

The rules of the model:

1. A form is told by its extension, and a slug has at most one file per extension.
2. The **text form**, `.md`, is the node as the program reads it. A `[[slug]]`, a `![[slug]]` and a `[[@citekey]]`
   resolve to it. A Source must have one ([Axiom 10](#axioms)); for anything else it is optional.
3. The other forms are not read by the knowledge graph or search, whatever they contain.
4. An operation on a slug acts on all of its forms: renaming, moving or deleting a slug takes every file with that
   stem along, and none is left behind under the old name or place.
5. Creating a node reserves its slug against every existing file with that stem, whatever the extension, so a new
   node never adopts an unrelated file.

This is the model, and the code does not follow all of it yet:

- Only one original is recognized per slug, from a fixed list of extensions (`COMPANION_EXTS`, which has `.jpg` and
  `.jpeg` but not `.png`). Rules 1 and 4 fail for the other files: rename, move and delete take the text form and
  that one original, and leave the rest behind.
- Creating a node checks only `.md` and `.sess` files, so rule 5 fails: a stray `resume.pdf` becomes the original of
  a new note called Resume.
- Dashboards are not built.

Both failures are in [Suspected bugs](suspected-bugs.md). The first user-visible statement of the model is in the
[Glossary](../wiki/using/glossary.md); it says only what works today.

### Discovery

#### Stream

A **Stream** is a named, persistent search subscription. You define a topic and a query once; the stream
remembers it and re-runs on a schedule, accumulating papers over time. It is the only entity that drives automatic
discovery.

- Each run adds items to the stream's [ZoteroCollection](#zoterocollection) and never removes what an earlier run
  found.
- Streams are vault nodes (`NodeType.stream`) stored as `.yaml` in `vault/streams/`, deliberately not Markdown:
  the knowledge graph indexes only Markdown, and stream metadata should not pollute it.
- A stream owns one collection, created on its first run, and does not create [Source](#source) nodes: that is a
  deliberate user action.
- A run reports each paper it accepted with a model-written summary and the model's reason for why it matches the
  query ([AcceptedPaper](data-models.md#acceptedpaper)). Every attempted run is also written to a record file under
  `.vault-files/` ([StreamRunRecord](data-models.md#streamrunrecord)), which the program never deletes.
- Behavior: [Research streams](specs/research-streams.md). Axioms 2, 4, 12, 13, 14.

#### SearchCriteria

**SearchCriteria** is the query and filter configuration that drives `SearchAgent` on each run. In the code it is a
plain `query` string on the [Stream](#stream), plus `sources` and `default_limit` from `SearchConfig`. Unreachable
sources are skipped and listed in `StreamRunResult.sources_skipped`.

Designed, not built: a richer model with tags, date and item-type filters.

| Field | Type | Description |
|---|---|---|
| `query` | str | Free-text search string |
| `tags` | list[str] | Must-have tags to filter results |
| `exclude_tags` | list[str] | Tags that disqualify a result |
| `item_types` | list[str] | Zotero item types to include (`journalArticle`, `preprint`, ...) |
| `since_date` | date \| None | Only results published after this date |
| `max_results` | int | Upper bound per run (default `SearchConfig.default_limit`) |

#### PaperMetadata

**PaperMetadata** is the transient, normalised output of `SearchAgent` for one academic paper. It is never stored.
It exists between the moment a source returns it and the moment it is bookmarked as a [ZoteroItem](#zoteroitem) or
discarded. `BookMetadata` plays the same role for books (`openlibrary`, `googlebooks`).

The Zotero library is not a `SearchAgent` source. The stream runner searches the library itself and handles the
results as ZoteroItems, which go through the same relevance check as papers found on the internet.

Produced by `SearchAgent.search()`. Screening and the per-candidate pipeline: [Source discovery](specs/source-discovery.md),
[Research streams](specs/research-streams.md).

#### SmartTag

A **SmartTag** is a label applied automatically to a [ZoteroItem](#zoteroitem) or [Source](#source) from content
analysis, so items are categorised without manual tagging. It is a design: nothing applies SmartTags, and the
`SmartTag` model and `TagCategory` enum do not exist in the code.

| Field | Type | Description |
|---|---|---|
| `name` | str | Tag value |
| `category` | `TagCategory` | Classification of the tag |
| `auto_generated` | bool | `True` for SmartTags, `False` for tags applied by hand |
| `description` | str \| None | Why the tag was applied |

| Category | Examples |
|---|---|
| `prismarium` | Internal labels (`prismarium-stream`, `prismarium-reviewed`) |
| `temporal` | `recent-2024`, `foundational-pre-2010` |
| `methodology` | `empirical`, `survey`, `theoretical`, `benchmark` |
| `status` | `to-read`, `in-progress`, `archived` |
| `quality` | `high-citation`, `peer-reviewed`, `preprint` |
| `source` | `arxiv`, `semanticscholar`, `pubmed` |

### Zotero

#### ZoteroItem

A **ZoteroItem** is a bookmark in the Zotero library: the record that a paper exists and one of Prismarium's
searches found it. It does not mean you have read it, that any stream finds it relevant, or that you are working
with it.

- The library is a **shared cache across all streams**. A later stream can find a bookmarked paper by library
  search instead of calling external APIs again, and the item is already enriched with abstract, authors and often a
  PDF.
- Its `collections` field lists the streams that accepted it. In the library with no collection means found but not
  accepted by any stream.
- **Bookmark-first:** a paper is saved to the library as soon as an academic search finds it, before the relevance
  gate. Bookmarking records discovery, not acceptance.
- **Promotion:** `POST /zotero/import/{key}` turns an item into a [Source](#source) with `zotero_key` pointing back.
  It is a deliberate action.
- Created from a [PaperMetadata](#papermetadata) at the bookmark step of a stream run.
- Triage: `GET /zotero/items/relevance` scores items by how many knowledge-graph entity labels appear in their
  text. An item is scored, never written to the graph.
- Axioms 11, 12, 13, 14.

#### ZoteroCollection

A **ZoteroCollection** is a stream's acceptance journal in Zotero. It records which papers the stream's relevance
gate approved. It is not a folder of everything about a topic; it is the record of what this stream judged relevant
to its own query.

```
Zotero library (global, shared)
├── ZoteroItem "Attention Is All You Need"
│     in collection "Transformers"  (stream A accepted it)
│     in collection "NLP Survey"    (stream B also accepted it)
└── ZoteroItem "U-Net for Image Segmentation"
      in collection "Super Resolution"  (stream C accepted it)
      not in "NLP Survey"  (stream B rejected it or has not seen it)
```

In the library means discovered. In a collection means accepted by that stream.

- Owned 1-to-1 by a [Stream](#stream); its key is stored as `Stream.collection_key`.
- An item in another collection does not affect whether it belongs here: each collection is evaluated on its own.
- Items can be imported as [Sources](#source); the collection itself stays in Zotero.
- Axioms 4, 13, 15.

### Vault

#### Source

A **Source** is external content deliberately imported into the vault. It is the second-brain layer: it means *I am
actively working with this.* It normally comes from a [ZoteroItem](#zoteroitem); it can also be made by hand
(`POST /notes/sources`), in which case it has no `zotero_key`. From then on the vault owns a local, searchable,
linkable copy.

- Every Source has exactly one `.md` file (new ones in `vault/Zotero Imported/`). It is what the knowledge graph
  indexes and what `[[@citekey]]` points to. An optional companion (`<slug>.pdf`, `.html`, `.svg`, ...) is the
  original rich format, served by `GET /notes/{slug}/original`.
- Its bibliographic fields can be edited in place (`PATCH /notes/{slug}/source`). You annotate and synthesise in
  [Notes](#note).
- Created by `POST /zotero/import/{key}`: [Zotero import](specs/zotero-import.md).
- Optionally tied to a [Stream](#stream) by `stream_id` (informational).
- Cited by [Notes](#note) and [Chats](#chat) through [Citations](#citation); indexed by the knowledge graph.
- Axioms 1, 10, 11.

#### Note

A **Note** is personal, editable content in the vault: synthesis, ideas, connections, working hypotheses. Notes are
what *you* produce; Sources are what others produced. It is the only vault entity routinely written and revised by
the user.

- Created in `vault/notes/` as `.md`. It can carry a companion file: an HTML output produced by docu-craft, or a
  `.jpg`, `.pdf`, `.svg`, `.tex` or `.drawio` promoted from a chat attachment
  (`POST /chats/{slug}/attachments/promote`). `COMPANION_EXTS` in `prismarium/services/vault.py` is the authoritative
  list, and `original_ext` reports which one exists.
- Cites Sources with `[[@citekey]]`, links with `[[slug]]`, embeds with `![[slug]]`.
- Promoted from a [Chat](#chat) in two unrelated ways: as the chat's Excerpt (pointed to by `Chat.excerpt_slug`),
  or as a plain Note carrying a promoted attachment, which is not linked back to the chat.
- Indexed by the knowledge graph.
- Axioms 3, 8.

#### Chat

A **Chat** is a saved LLM session grounded in vault nodes. You bring Sources and Notes as context; the model reasons
over them and can pull in more of the vault at answer time through tool calls. The tools search your vault, and
`zotero_search` also queries your Zotero library; nothing else is fetched from the internet at chat time.

- Stored as JSON in a `.sess` file in `vault/chats/`, one of two vault node types that are not Markdown (streams
  are the other). Only the Excerpt is prose; everything else a chat persists is structured, typed data.
- Pinned turns are distilled into a single [Note](#note), the chat's **Excerpt**, not promoted piecemeal.
- `messages` is the main line of the [chat session graph](specs/chat-session-graph.md); tool calls, reasoning,
  claims, regeneration attempts and recalls branch off each turn. Behavior: [Chat](specs/chat.md).
- Not indexed by the knowledge graph (it walks `.md` only). Chat-derived knowledge reaches the graph through the
  Excerpt Note.
- Axioms 5, 16. Persisted format: [ADR-019](adr/ADR-019-persisted-format-governance-and-migrations.md).

Designed, not built: rendering of `svg`, `latex` and `drawio` media (they show as an unstyled code block, and nothing
generates media); vision input (an image attachment is stored and shown, but the model cannot see it); a sticky
per-chat model override (only a one-off regenerate override exists).

#### Claim

A **Claim** is a per-claim attribution record on a turn of a [Chat](#chat): a branch node off the turn that asserted
it (`ASSERTS` edge), not flat data. Where the chat's grounding (Axiom 5) limits what context the model may draw on,
a claim makes visible, for each claim, *what kind* of sourcing backs it and *which* documents. What is self-made is
never left indistinguishable from what belongs to someone else.

Two node types, not one class with a variant field ([why](specs/chat-session-graph.md#node-types)):

- **`CitedClaimNode`**: traceable to specific vault documents. Always has `sources` and a meaningful
  `faithfulness_checked`.
- **`InferenceNode`**: the model's own reasoning, traceable to no document. It has neither `sources` nor anything
  for `faithfulness_checked` to check.

A claim renders as a superscript marker inline (`...prior work[^1]`) and as an entry in a claim list at the end of
the turn:

| Rendered | Meaning |
|---|---|
| `...prior work[^1]` | Inline marker: the claim ending here is claim 1, coloured by its relation or kind; clickable, it jumps to the list entry |
| `1. [citation] Smith 2024, "Attention..."` | List entry: relation or kind, and the linked document (clickable, opens the source) |

The `sources` of a `CitedClaimNode` are the same vault nodes a [Citation](#citation) or [WikiLink](#wikilink) would
resolve to. How claims are produced, validated and checked is specified in [Chat](specs/chat.md) and the
[chat session graph](specs/chat-session-graph.md); the history is in
[ADR-017](adr/ADR-017-claim-attribution-and-footnote-model.md) and
[ADR-019](adr/ADR-019-persisted-format-governance-and-migrations.md). Axioms 5, 16.

#### Dashboard

A **Dashboard** is the dashboard form of a slug (see [Names and forms](#names-and-forms)): a `.mdd` file, Markdown
with fenced blocks, each block a first-party type (recent items, stream
findings, vault stats) that loads its own data and shows progress or an error. The welcome page is the built-in root
dashboard; users add their own anywhere in the vault. It is a design: no `.mdd` file is read, and no block type exists
in the code. It is not indexed by the knowledge graph or search, because those take `.md` files. See
[Dashboards](specs/dashboards.md) and [ADR-022](adr/ADR-022-dashboards-as-mdd-files.md).

#### GraphNode

The ontology's idea of a vault node as a vertex of the knowledge graph is a design. The code does not model vault
nodes as vertices, and it does not turn `[[links]]`, transclusions or citations into edges.

What the code builds instead: `KnowledgeGraphService`, in the `kg` process, extracts **entities** and the
**relationships** between them with an LLM, from each Markdown file of the vault (`kg.index_extensions`), one section
at a time, and stores them in an embedded Kùzu database. The chat tools `graph_context`, `expand_node`, `god_nodes`,
`surprising_connections` and `suggest_questions`, `GET /search/deep`, `GET /zotero/items/relevance` and the status
panel use it. See [Knowledge graph indexer](specs/knowledge-graph-indexer.md).

- Built from the `.md` files of [Sources](#source), [Notes](#note) and Chat Excerpts. Chats (`.sess`) and streams
  (`.yaml`) are not indexed.
- Re-indexed when `mark_stale()` is called after a vault write (Axiom 8).

Designed, not built: semantic-similarity edges ([ADR-009](adr/ADR-009-hybrid-retrieval-architecture.md)), graph
clusters, and edges derived from links, citations or co-authorship.

### Notation

The DSL is written in Markdown bodies of Notes, Sources and Chats and resolved by the server before display. See
[Rendering and safety](specs/rendering-and-safety.md).

#### WikiLink

A **WikiLink** is a navigational link from one vault node to another, `[[slug]]` or `[[slug#section]]`. If the
target does not exist, it renders as a visible broken-link warning and is listed in `RenderedNode.broken_links`.
The form `[[slug|Display text]]` is not supported: the whole text is taken as the slug, so it renders as a broken
link. Axioms 6, 9.

#### Transclusion

A **Transclusion** embeds the content, or one named section, of another vault node inline: `![[slug]]` or
`![[slug#section]]`. The renderer resolves transclusions recursively, to a depth of at most 5, so circular embeds
cannot crash it. Axiom 7.

#### Citation

A **Citation** references a [Source](#source) by its citekey, `[[@citekey]]`, and connects personal synthesis
([Note](#note), [Chat](#chat)) to the literature. With no matching Source it renders as a visible warning and is
listed in `RenderedNode.broken_citations`. A page locator such as `[[@smith2024, p. 42]]` is not supported: the whole
text is taken as the citekey, so it renders as a broken citation, on purpose. Citekeys come from the first author's
last name and the year (`vaswani2017`), or the first word of the title when there is no author
([Zotero import](specs/zotero-import.md)). Axiom 6.

---

## Mechanics

| Mechanic | What it does |
|---|---|
| **Stream run** | `Stream.query` → search sources (internet + Zotero library) → per-candidate pipeline → `ZoteroCollection` updated; see [Research streams](specs/research-streams.md) |
| **Per-candidate pipeline** | ① collection check (already in this stream?) → ② bookmark (add to Zotero library if new) → ③ LLM relevance gate (title + abstract vs stream.query) → ④ add to stream's collection |
| **Library search** | `ZoteroClient.search_items(query)` — queries the Zotero library before (or in parallel with) internet sources; results already have enriched metadata; used as a cheap first pass |
| **Vault import** | `POST /zotero/import/{key}` → `ZoteroItem` + PDF (from Zotero, else fetched from the item's URL or DOI) → `Source` (.md + companion) |
| **DSL rendering** | markdown body → resolve `WikiLink` / `Transclusion` / `Citation` → HTML (server-side, before display) |
| **Knowledge graph indexing** | any vault write → `KnowledgeGraphService.mark_stale()` → background re-index of the entity graph (see [GraphNode](ontology.md#graphnode)) |
| **Excerpt** | pinning or unpinning turns in a chat regenerates that chat's single Excerpt `Note` (ADR-015); `POST /chats/{slug}/attachments/promote` turns an attachment into a `Note` |
| **Stream scheduling** | `StreamScheduler` daemon checks every 5 min; runs any `Stream` whose `next_update` is empty or `≤ now`, with `status == active` and `refresh_frequency != manual` |
| **docu-craft conversion** | companion file (PDF, HTML, …) → docu-craft → `.md` body for the knowledge graph indexer + HTML view for UI |
| **Claim rendering** | assistant turn generated → each claim needing attribution gets a sequential `[^N]` marker inline in `TurnNode.content` (clickable, colored by relation/kind) → a claim list is appended at the end of the turn, each entry showing the `CitedClaimNode.relation` (or `InferenceNode`'s kind) + the linked `Note`/`Source`(s) → persisted per turn (`TurnNode.claims`) alongside the transcript so it survives reload |

### Stream run — per-candidate pipeline

The step-by-step pipeline, with its exact gates and failure behavior, is specified in
[Research streams](specs/research-streams.md).

---

## Axioms

Rules that are always true. Not preferences — invariants.

1. **Sources hold external content.** A `Source` is imported from a Zotero item, or made by hand when there is none. The program does not rewrite what it holds, apart from extracting the text of a companion file when asked. Its bibliographic fields can be corrected (`PATCH /notes/{slug}/source`), and like any vault file it can be edited by a person. Personal synthesis belongs in a `Note` derived from it.

2. **Streams expand, never contract.** Each run adds items to the `ZoteroCollection`. Nothing is removed from a prior run.

3. *Retired.* It concerned the literature review report, which no longer exists. Numbers are kept so that references to the other axioms stay valid.

4. **Stream runs write to Zotero, not to the vault.** The `ZoteroCollection` is the canonical store for stream papers. Vault `Source` nodes only come from deliberate import (`POST /zotero/import/{key}`). Do not auto-populate the vault from stream runs.

5. **Chats are grounded in the vault, with one explicit exception.** A chat session's context is vault nodes and the chat's own history (and recent other chats, through `RECALL`). The `zotero_search` tool is the single exception: it searches the user's Zotero library, including items never imported into the vault, and is offered only when a Zotero library is configured. No other external retrieval happens at chat time.

6. **Broken citations surface.** A `[[@citekey]]` with no matching `Source` renders as a visible warning, never silently dropped.

7. **Transclusion depth ≤ 5.** Guards against circular embeds crashing the renderer.

8. **The knowledge graph indexer re-indexes on save.** After any `Note` or `Source` write, `mark_stale()` is called — the graph is always fresh within one cycle.

9. **DSL links stay valid.** A node's slug changes only when it is renamed, and a rename rewrites every link to the old slug in the vault, so no link is left broken.

10. **Every `Source` has a `.md`; the companion is optional.** The `.md` is always created (manually or via docu-craft). It is what the knowledge graph indexer indexes and what DSL links point to. The companion (`.pdf`, `.html`, `.svg`, …) is the original rich format for human reading. See [Names and forms](#names-and-forms) for the general model.

11. **A `Source` imported from Zotero has a `zotero_key`.** The key is the permanent back-link to the `ZoteroItem`. A `Source` made by hand (`POST /notes/sources`) has none.

12. **Bookmark-first.** Any paper discovered via academic search (internet or library) is saved to the Zotero library before relevance evaluation. Discovery via a targeted query is sufficient evidence of academic value. The relevance gate decides which collection the paper joins — not whether it gets bookmarked.

13. **Relevance is per-stream.** A `ZoteroItem` in collection A is not assumed relevant to stream B. Every stream evaluates every candidate independently against its own query, even if the paper is already bookmarked or in another collection. The same paper can and should appear in multiple collections if relevant to multiple perspectives.

14. **Library search is a first-class source.** The Zotero library is a valid search source for stream runs, equivalent to internet sources. It is preferred for re-runs because its results are already enriched (metadata populated, PDFs attached). New streams should search the library first — a relevant paper may already be bookmarked from another stream.

15. **Collection membership is the acceptance record.** A `ZoteroItem` being in a stream's collection is the only record that the stream's LLM gate accepted it. Absence from a collection means either: the stream hasn't run yet, the paper wasn't found, or the LLM rejected it. These three cases are not distinguished — they are all "not accepted by this stream."

16. **Claims are footnoted.** Distinct from Axiom 5 (`grounded` = the *chat's context is scoped to vault nodes*), every claim in an assistant turn that asserts something must carry a [Claim](ontology.md#claim) node marking *what kind* of sourcing backs it — a direct citation, an attributed paraphrase, a cross-document synthesis, or the model's own inference with no vault source at all — and *which* `Note`/`Source` document(s), if any. Mirrors the academic-writing norm the ontology is named for: what is self-made is never left indistinguishable from what belongs to someone else. See ADR-017, ADR-019.

---

## Not yet implemented (in ontology, not in code)

Concepts that belong to the domain and are defined here, but whose code support is partial or missing:

- **SmartTag** — defined in the ontology; not applied during stream runs or import.
- **Async rewrite** — the agents are synchronous; `ThreadPoolExecutor` offloads blocking I/O.
- **Encryption at rest** — vault files are plaintext; `fscrypt`, `gocryptfs` and `age` are deferred.
