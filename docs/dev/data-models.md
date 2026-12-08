# Data Models

Prismarium uses **Pydantic v2** for all internal data models. Every API response, search result, and Zotero object is validated at runtime.

## Model Files

| File | Models |
|------|--------|
| `storage/models/agent_models.py` | `PaperMetadata`, `BookMetadata`, `SearchResult`, `CoordinatorResult` |
| `storage/models/zotero_models.py` | `ZoteroItem`, `ZoteroCreator`, `ZoteroTag`, `ZoteroCollection`, `ZoteroSearchQuery` |
| `storage/models/vault_models.py` | Vault nodes (`Note`, `Source`, `Stream`, `StreamStatus`, `RefreshFrequency`) and the chat session graph (`Chat`, `TurnNode`, `ToolCallNode`, `ThinkingNode`, `CitedClaimNode`/`InferenceNode`, `MediaNode`) — see [Chat Session Graph](#chat-session-graph) below and `docs/dev/specs/chat-session-graph.md` for the full design |
| `storage/models/api_response_models.py` | `OpenLibraryResponse`, `SemanticScholarResponse`, `GoogleBooksResponse`, `ArXivEntry`, `LLMRelevanceResult` |
| `storage/models/source_quality.py` | `SourceQuality`, `SourceMetadata`, `AcademicValidationCriteria`, `SOURCE_REGISTRY` |
| `storage/models/chroma_models.py` | `ChromaStatus` |
| `storage/models/kg_models.py` | `KGStatus`, `GraphQueryResult` |

---

## Common vault node fields

Every vault node (`Note`, `Source`, `Chat`, `Stream`) inherits these from `VaultNodeBase`.

| Field | Type | Description |
|---|---|---|
| `slug` | str | Stable identifier; never changes once assigned |
| `title` | str | Display name |
| `node_type` | `NodeType` | `note`, `source`, `chat` or `stream` |
| `tags` | list[str] | Vault tags |
| `created_at`, `modified_at` | datetime | Creation and last-modification time |
| `path` | `Path` | Where the file lives; filled in when the node is loaded, never part of the stored file |

---

## Entity fields

The fields of each entity in the [ontology](ontology.md#entities). A test (`tests/unit/docs/test_entity_fields.py`) checks every table against its Pydantic model, so a field that is added or removed in the code fails it until the table is updated.

### Stream

#### Fields

| Field | Type | Description |
|---|---|---|
| `slug` | str | URL-safe identifier, derived from title at creation |
| `title` | str | Human name |
| `query` | str | Search string sent to all search sources on each run |
| `description` | str \| None | Optional longer description |
| `status` | `StreamStatus` | `active` \| `paused` \| `archived` |
| `refresh_frequency` | `RefreshFrequency` | `daily` \| `weekly` \| `monthly` \| `manual` |
| `collection_key` | str \| None | Zotero collection key (set on first run) |
| `total_papers` | int | Cumulative count of items accepted into the collection |
| `last_updated` | datetime \| None | Timestamp of last completed run |
| `next_update` | datetime \| None | Scheduled timestamp for next automatic run |
| `body` | str | Always empty: a stream's data lives in its YAML file, not in a Markdown body |

#### Status values

| Status | Meaning |
|---|---|
| `active` | Scheduler will run this stream when due |
| `paused` | Skipped by scheduler; can be resumed |
| `archived` | Permanently inactive; kept for history |

### Note

#### Fields

| Field | Type | Description |
|---|---|---|
| `slug` | str | URL-safe identifier |
| `title` | str | Display name |
| `body` | str | Raw markdown with DSL notation |
| `status` | `NoteStatus` | `draft` \| `active` \| `archived` |
| `excerpt_of_chat` | str \| None | Chat slug if this note is that chat's Excerpt (see [Chat](ontology.md#chat)) |
| `original_ext` | str \| None | Extension of the companion file alongside this Note's `.md` (`.html`, `.jpg`, `.pdf`, `.svg`, `.tex`, `.drawio`, …), `None` if there isn't one. Computed the same way `Source.original_ext` already was (`vault.py`'s `_companion_ext()`) — `get_note()` didn't do this until 2026-08-17, found while building attachment promotion, whose whole point is a servable companion |
| `tags` | list[str] | `#tag` markers |

### Source

#### Fields

| Field | Type | Description |
|---|---|---|
| `slug` | str | URL-safe identifier, stable forever |
| `title` | str | Paper/document title |
| `citekey` | str | Used in `[[@citekey]]` DSL |
| `zotero_key` | str \| None | Back-link to the originating `ZoteroItem` |
| `stream_id` | str \| None | Stream that originally discovered this source (informational) |
| `source_kind` | `SourceKind` | `paper` \| `document` \| `web` \| `media` |
| `origin` | `SourceOrigin` | `zotero` \| `upload` \| `url` |
| `authors` | list[str] | Author names |
| `year` | int \| None | Publication year |
| `doi` | str \| None | DOI |
| `abstract` | str \| None | Abstract |
| `body` | str | Full content of the `.md` file (extracted/converted text) |
| `original_ext` | str \| None | Extension of the companion file (`.pdf`, `.html`, etc.) |
| `journal` | str \| None | Journal or venue |
| `volume` | str \| None | Volume |
| `issue` | str \| None | Issue |
| `pages` | str \| None | Page range |
| `publisher` | str \| None | Publisher |
| `url` | str \| None | Primary URL |
| `item_type` | str \| None | Zotero item type (`journalArticle`, `preprint`, `book`, …) |

`journal` through `item_type` are the bibliographic fields APA citation formatting uses
([ADR-020](adr/ADR-020-apa-citation-formatting.md)); `prismarium backfill-source-metadata` fills them in for
Sources imported before they existed. Fields shared by every vault node (`node_type`, `tags`, `created_at`,
`modified_at`, `path`) are in [Data models](data-models.md#common-vault-node-fields).

### Chat

#### Fields

| Field | Type | Description |
|---|---|---|
| `slug` | str | URL-safe identifier |
| `title` | str | Display name |
| `messages` | list[`TurnNode`] | The main line of the [session graph](specs/chat-session-graph.md) — full turn history, list order = `NEXT` |
| `context_slugs` | list[str] | Vault node slugs used as context for this session |
| `model` | str | The model this chat is *currently* configured to use — overwritten on every turn, not a historical record (see `TurnNode.model` below for that) |
| `pinned_turns` | list[int] | Indices into `messages` currently pinned into the Excerpt |
| `excerpt_slug` | str \| null | Slug of this chat's single Excerpt note, once one exists |
| `schema_version` | int | Version of the persisted format; an older file is migrated when it is loaded ([ADR-019](adr/ADR-019-persisted-format-governance-and-migrations.md)) |
| `system_prompts` | list[str] | Deduplicated pool of every distinct system prompt used across the chat's turns; assistant turns point into it with `system_prompt_index` |
| `excerpt_regenerating` | bool | API-response-only — true while a background job regenerates the Excerpt after a pin or unpin; the UI keeps showing the previous Excerpt meanwhile |
| `excerpt_summary_html` | str \| null | Rendered HTML of the Summary part of the Excerpt note; null when there is no Excerpt or it has no Summary |
| `context_tokens_used` / `context_tokens_max` | int | API-response-only (never persisted) — how full the session's configured history budget is, see [Context management](specs/chat.md) |

##### TurnNode fields

The main-line node type of the [session graph](specs/chat-session-graph.md) — everything else a turn
produces (tool calls, claims, past regeneration attempts, session-graph recalls) branches off it
rather than sharing its position in `messages`. See that page for the full node/edge taxonomy;
this table is just the fields directly on `TurnNode` itself.

| Field | Type | Description |
|---|---|---|
| `id` | str | Stable node id (uuid4) — how branches and `RecallRef`s address a specific turn regardless of its position in `messages` |
| `role` | `ChatRole` | `user` \| `assistant` |
| `content` | `RichContent` | `{format, value, rendered_html}` — the text layer (ADR-019's two-layer model). `format` supports `md`/`html`/`svg`/`latex`; only `md` is actually rendered today. `rendered_html` is API-response-only (sanitized HTML of `value`, computed fresh on every read, never persisted) — the UI deliberately does not use it for chat turns (see [Rendering](specs/chat.md)), it exists for future format support and any other consumer |
| `timestamp` | datetime | |
| `tool_calls` | list[`ToolCallNode`] | Which tools (see [Tool use](specs/chat.md)) this turn invoked, with what args, and — unlike the pre-ADR-019 model — the persisted `result` too, so a later turn's `RECALL` can find it |
| `thoughts` | list[`ThinkingNode`] | Reasoning steps, populated by the `THINK:` marker tool when the active model's `has_native_reasoning` is `false`. `revises`/`branches_from` (referencing another thought's id) are still schema only — nothing generates those, see [Chat session graph](specs/chat-session-graph.md#status) |
| `claims` | list[[Claim](ontology.md#claim)] (`CitedClaimNode` \| `InferenceNode`) | Per-claim attribution — what kind of sourcing backs each claim, and which document(s) |
| `model` | str \| null | The model that actually generated *this* message. `null` for user messages. Distinct from `Chat.model` (the chat's current setting): this is what generated this specific historical reply, so it stays correct even after the chat's active model changes |
| `alternates` | list[`TurnNode`] | Prior attempts at this same turn, preserved (not discarded) when regenerated via `POST /chats/{slug}/turns/{index}/regenerate` — each alternate keeps its own `model`, so different models' answers to the same prompt stay comparable |
| `recalls` | list[`RecallRef`] | Pointers to session-graph nodes this turn's `RECALL` calls pulled in beyond the default rolling history — a reference, never a duplicate of the recalled content, see [Chat session graph](specs/chat-session-graph.md) |
| `media` | list[`MediaNode`] | v3 — media the *assistant* generated this turn (`PRODUCES` edge). Schema only, no generator exists for any kind yet — see [Chat session graph](specs/chat-session-graph.md#media-nodes) |
| `attachments` | list[`MediaNode`] | v3 — media the *human* attached as input this turn (`ATTACHES` edge). See [Attachments](specs/chat.md) |
| `system_prompt_index` | int \| null | Index into `Chat.system_prompts` of the system prompt this turn was generated with, so an unchanged prompt is stored once per chat and not once per turn |
| `system_prompt_text` | str \| null | Transient carrier for that prompt's text, set when a reply is generated and never persisted; the resolved answer lives in `system_prompt_index` |
| `attached_slugs` | list[str] | v3 — vault `Note`/`Source`/`Chat` slugs the human referenced as input this turn (conceptually `REFERENCES`, not a graph edge — see [Chat session graph](specs/chat-session-graph.md#attachments-human-turn-input)) |

### Claim

#### Fields

##### `CitedClaimNode`

| Field | Type | Description |
|---|---|---|
| `id` | str | Stable node id (uuid4) — this and every other node type in the session graph got one 2026-08-05 so branches can be referenced without positional fragility |
| `kind` | `"claim"` | Discriminator that tells a `CitedClaimNode` from an `InferenceNode` when a turn's `claims` are loaded |
| `index` | int | Sequential per turn, 1-based — the superscript number shown inline |
| `claim_text` | str | The specific span of the turn's content this claim covers — extracted deterministically (the sentence preceding the `[^N]` marker), not model self-reported. Used as `faithfulness_checked`'s verification input; not separately rendered |
| `sources` | list[str] | Vault node slugs (`Note`/`Source`) this claim ties to |
| `relation` | `citation` \| `paraphrase` \| `attribution` \| `relational` | What kind of sourcing this claim has — see below. Self-reported by the model, then corrected post-hoc by the same LLM-judge call that sets `faithfulness_checked` (single-source claims) or forced structurally (2+ sources always become `relational`) — not purely self-reported |
| `faithfulness_checked` | bool \| None | Whether an automated check confirmed the claim accurately represents the cited source(s): `True`/`False` from an LLM-judge verification call run automatically every turn, `None` when there was nothing to check (no `claim_text`, or an unresolvable source slug). Orthogonal to `relation`, not a relation value itself |
| `qualifier` | `Qualifier` \| None | Toulmin model's epistemic-strength modifier — `certain`\|`probable`\|`possible`\|`tentative` (the last also covers "this is a hypothesis"). Optionally self-reported in `FOOTNOTES_JSON`; an unrecognized value fails that entry, same as a bad `relation` |
| `warrant` | `WarrantNode` \| None | Toulmin model's Warrant — the reasoning bridge explaining *why* the evidence behind this claim supports it: for this class, that's why `sources` support it (see the `InferenceNode` row below for the no-`sources` case). `{id, text, backing: list[str]}`; `backing` is Toulmin's Backing (support for the warrant itself), same shape as `sources` since it's the same kind of thing, and hard-validated the same way (`ChatAgent._warrant_resolves`) — an unresolvable `backing` slug drops the claim |
| `rebuts` | str \| None | Another `CitedClaimNode`/`InferenceNode`'s `id` this one contradicts or states an exception to (Toulmin's Rebuttal — also covers a self-authored "limitation"). The model self-reports the *index* of another `[^N]` footnote in the same answer (it has no other handle); `_resolve_rebuts` resolves that to the target's real `id`. Same-turn only — an index with no match in this turn, or equal to the claim's own, drops the claim; if the target claim itself later drops (for any reason), `_prune_dangling_rebuts` drops this one too, rather than leave `rebuts` pointing at nothing |

| `relation` value | Meaning | `sources` |
|---|---|---|
| `citation` | An exact/verbatim quote of a specific passage | exactly one |
| `paraphrase` | A close restatement in different words, same scope as the source | exactly one |
| `attribution` | Broader synthesis/interpretation from one specific document, going beyond a close restatement (e.g. hedged language: "could relate to," "may suggest") | exactly one |
| `relational` | Claim connects or synthesizes across multiple documents (this is what the knowledge graph's `GRAPH_CONTEXT` chat tool inherently produces, and what any 2+-source claim is forced to regardless of self-report) | two or more |

##### `InferenceNode`

| Field | Type | Description |
|---|---|---|
| `id` | str | Stable node id (uuid4) |
| `kind` | `"inference"` | Discriminator, as on `CitedClaimNode` |
| `index` | int | Sequential per turn, 1-based, same numbering space as `CitedClaimNode.index` on the same turn |
| `claim_text` | str | The model's own reasoning/generalization this marker covers |
| `qualifier` | `Qualifier` \| None | Same Toulmin field as `CitedClaimNode.qualifier` above |
| `warrant` | `WarrantNode` \| None | Same Toulmin field as `CitedClaimNode.warrant` above — an inference can have a warrant too, even with no `sources` to ground it, but `backing` must be empty: an `InferenceNode` has no document behind it, so citing one there is rejected as a self-contradiction |
| `rebuts` | str \| None | Same as `CitedClaimNode.rebuts` above |

No `sources`, no `faithfulness_checked` — there's structurally nothing to check or cite. This is
what replaced the old, single-class `Footnote`'s `relation == "ai-inference"` case (see "Relations"
below).

### ZoteroItem

#### Fields

| Field | Type | Description |
|---|---|---|
| `key` | str | Globally unique Zotero item key |
| `item_type` | str | Zotero item type (`journalArticle`, `preprint`, `book`, …); API name `itemType` |
| `title` | str \| None | Paper or document title |
| `creators` | list[`ZoteroCreator`] | Authors, editors and other creators |
| `abstract_note` | str \| None | Abstract or note; API name `abstractNote` |
| `publication_title` | str \| None | Journal or venue; API name `publicationTitle` |
| `volume`, `issue`, `pages` | str \| None | Volume, issue and page range |
| `date` | str \| None | Publication date as Zotero stores it |
| `doi` | str \| None | DOI; API name `DOI` |
| `url` | str \| None | Primary URL |
| `tags` | list[`ZoteroTag`] | Zotero tags |
| `collections` | list[str] | Keys of the collections that contain this item; a stream's collection membership is its acceptance record |
| `date_added`, `date_modified` | str \| None | Zotero timestamps; API names `dateAdded`, `dateModified` |
| `version` | int \| None | Item version |
| `library` | str \| None | Library identifier |
| `raw_data` | dict | The original Zotero payload |

Computed properties, not stored: `authors` (list of author names), `first_author`, `year` (taken from
`date`), `citation_key` (for example `Doe2024MachineLearningApplications`) and `is_academic_paper`.

### ZoteroCollection

#### Fields

| Field | Type | Description |
|---|---|---|
| `key` | str | Zotero collection key |
| `name` | str | Collection name (matches `Stream.title`) |
| `parent_collection` | str \| None | Parent collection key if nested (Zotero API name `parentCollection`) |
| `version` | int \| None | Collection version |
| `library` | str \| None | Library identifier |
| `links` | dict | Links from the Zotero API response |
| `meta` | dict | Meta block from the Zotero API response |

### PaperMetadata

#### Fields

| Field | Type | Description |
|---|---|---|
| `title` | str | Paper title |
| `authors` | list[str] | Author names |
| `abstract` | str | Abstract |
| `source` | str | Source identifier: `arxiv`, `semanticscholar`, `zotero`, etc. |
| `url` | str | Primary URL |
| `pdf_url` | str \| None | Direct PDF URL |
| `published_date` | str \| None | `YYYY-MM-DD` |
| `arxiv_id` | str \| None | arXiv identifier |
| `doi` | str \| None | DOI |
| `journal` | str \| None | Journal or venue |
| `volume` | str \| None | Volume number |
| `issue` | str \| None | Issue number |
| `pages` | str \| None | Page range |
| `connected_papers_url` | str \| None | Connected Papers exploration URL |
| `confidence_score` | float \| None | Academic confidence score the search gave this paper, 0 to 1 (set by `SearchAgent`) |

### PaperSummary

#### Fields

| Field | Type | Description |
|---|---|---|
| `title` | str | Paper title |
| `authors` | list[str] | Author names |
| `abstract` | str | Original abstract |
| `summary` | str | AI-generated concise summary |
| `key_findings` | list[str] | Key contributions extracted by the LLM |
| `methodology` | str | Research methodology description |
| `url` | str | Paper URL |
| `analysis_confidence` | float \| None | 0.0–1.0 score for the LLM analysis quality |
| `processing_time` | float \| None | Seconds taken to analyse |
| `connected_papers_url` | str \| None | Connected Papers exploration URL |

### LiteratureReviewReport

#### Fields

| Field | Type | Description |
|---|---|---|
| `title` | str | Report title |
| `content` | str | Full formatted report in Markdown |
| `summary_count` | int | Number of papers summarised |
| `bibliography` | list[str] \| None | Bibliography entries |
| `executive_summary` | str \| None | Short overview |
| `metadata` | `ReportMetadata` | Generation timestamp, query, sources used, timing |
| `export_formats` | list[str] | Available export formats; defaults to `["markdown"]` |

##### ReportMetadata fields

| Field | Type | Description |
|---|---|---|
| `search_query` | str | Original search query |
| `sources_used` | list[str] | Academic sources queried (arxiv, semanticscholar, etc.) |
| `papers_analyzed` | int | Number of papers that went through `AnalysisAgent` |
| `total_processing_time` | float \| None | Wall-clock seconds for the full pipeline |
| `search_time` | float \| None | Seconds spent in the search phase |
| `analysis_time` | float \| None | Seconds spent in the analysis phase |
| `report_time` | float \| None | Seconds spent generating the report |
| `generation_timestamp` | datetime | When the report was generated |
| `prismarium_version` | str | Prismarium version that produced it; defaults to `0.1.0-mvp` |

### Job

#### Fields

| Field | Type | Description |
|---|---|---|
| `job_id` | str | UUID assigned at creation |
| `status` | str | `pending` \| `running` \| `done` \| `error` |
| `papers_analyzed` | int | Papers that completed analysis |
| `authors_found` | int | Unique authors across all analyzed papers |
| `output_file` | str | Path to the saved `.md` report file |
| `content_html` | str | HTML-rendered report content (for the UI) |
| `errors` | list[str] | Any errors encountered during the run |

### WikiLink

#### Fields

| Field | Type | Description |
|---|---|---|
| `source_slug` | str | Node containing the link |
| `target_slug` | str | Node being linked to |
| `section` | str \| None | Heading anchor in the target |
| `resolved` | bool | `False` if the target slug does not exist |

### Transclusion

#### Fields

| Field | Type | Description |
|---|---|---|
| `source_slug` | str | Node containing the transclusion directive |
| `target_slug` | str | Node whose content is embedded |
| `section` | str \| None | Heading section to embed (None = full content) |
| `depth` | int | Current recursion depth (renderer enforces max 5) |

### Citation

#### Fields

| Field | Type | Description |
|---|---|---|
| `source_slug` | str | Note or chat containing the citation |
| `citekey` | str | Must match `Source.citekey` |
| `resolved` | bool | `False` if no Source has this citekey |

---

## Zotero Models

### `ZoteroCreator`

Supports both Python-style and Zotero API field names via aliases:

```python
# Python style
creator = ZoteroCreator(creator_type="author", first_name="Jane", last_name="Doe")

# Zotero API style (also accepted)
creator = ZoteroCreator(creator_type="author", firstName="Jane", lastName="Doe")
```

### `ZoteroItem`

```python
item = ZoteroItem(
    key="ITEM123",
    item_type="journalArticle",
    title="Machine Learning Applications",
    creators=[creator],
    tags=[ZoteroTag(tag="ML")],
    date="2024-01-15"
)

# Computed properties
item.year              # 2024
item.citation_key      # "Doe2024MachineLearningApplications"
item.is_academic_paper # True
```

Supports `itemType` / `item_type` field aliases for direct Zotero API round-trips.

### `ZoteroCollection`

```python
collection = ZoteroCollection(
    key="COLL123",
    name="AI Research",
    parent_collection="PARENT456"
)
```

---

## Search / Pipeline Models

### `PaperMetadata`

Required fields: `title`, `authors`, `abstract`, `source`, `url`  
Optional: `doi`, `arxiv_id`, `journal`, `volume`, `issue`, `pages`, `published_date`, `pdf_url`, `connected_papers_url`, `confidence_score`

### `BookMetadata`

Required: `title`, `authors`, `source`, `url`  
Optional: `isbn_10`, `isbn_13`, `publisher`, `published_date`, `page_count`, `subjects`, `language`, `preview_url`, `cover_url`

### `SearchResult`

```python
SearchResult(
    papers=[...],        # List[PaperMetadata]
    books=[...],         # List[BookMetadata]
    total_found=23,
    sources_searched=["arxiv", "semanticscholar"],
    query="neural networks",
    timestamp=datetime.now()
)
```

### `CoordinatorResult`

Returned by `PrismariumCoordinator.run_review()`:

```python
CoordinatorResult(
    success=True,
    papers_analyzed=12,
    authors_found=8,
    output_file="./outputs/review.md",
    total_duration=142.3,
    pipeline_metadata={
        "papers_found": 20,
        "papers_discarded": 5,
        "papers_relevant": 15,
        "papers_existing": 3,
        "papers_new": 12,
        "saved_to_zotero": 10,
        ...
    },
    errors=[],
    warnings=[]
)
```

---

## Chat Session Graph

A `Chat` is stored as pure JSON (`.sess` files, `CHAT_SCHEMA_VERSION`, versioned via
`schema_gov.VersionedModel` with a migration chain), not `.md` — full design in
`docs/dev/specs/chat-session-graph.md` (see its Status section for the exact, dated history of
what shipped when; `CHAT_SCHEMA_VERSION` is at 5 as of this page). `Chat.messages` is a main line of `TurnNode`s; everything
else (tool calls, reasoning, claims, media) is a typed branch off the turn that produced it,
built with `SessionOrchestrator`/`session_graph.py` into an in-memory `networkx.MultiDiGraph` per
active session, not stored as explicit edge objects on disk:

```python
TurnNode(
    role=ChatRole.assistant,
    content=RichContent(format=ContentFormat.markdown, value="..."),
    tool_calls=[ToolCallNode(tool="search_vault", args={"query": "..."}, result="...", status="ok")],
    thoughts=[ThinkingNode(thought="...", thought_number=1)],       # THINK: tool, gated by has_native_reasoning
    claims=[CitedClaimNode(index=1, claim_text="...", sources=["some-slug"], relation="citation")],
    recalls=[RecallRef(node_id="...", node_kind="turn")],           # RECALL tool hits
    alternates=[...],                                                # prior regeneration attempts
)
```

`relation` on `CitedClaimNode` is one of `citation` (verbatim quote), `paraphrase` (close
restatement), `attribution` (paraphrased/synthesized), or `relational` (connects 2+ sources);
content the model can't trace to any source becomes an `InferenceNode` instead (no `relation`
field — the `kind` discriminator already says so).

---

## Serialization

All models use standard Pydantic v2:

```python
# To dict
data = item.model_dump()

# To JSON
json_str = item.model_dump_json(indent=2)

# From dict (with validation)
item = ZoteroItem.model_validate(data)
```

---

## Running Model Tests

```bash
pytest tests/unit/integrations/zotero/test_models.py -v
```
