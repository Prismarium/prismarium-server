# Roadmap

## Current State

Prismarium is a production system, not a prototype — the phases below track
active feature work, not "is this usable yet." Core pipeline:

| Feature | Status |
|---------|--------|
| arXiv, Semantic Scholar, OpenLibrary, Google Books search | ✅ Done |
| PubMed, IEEE Xplore search | ✅ Done |
| Academic validation + confidence scoring | ✅ Done |
| LLM relevance assessment (Ollama) | ✅ Done |
| Duplicate detection | ✅ Done |
| Research Streams | ✅ Done |
| Zotero Web API client (Web API only, everywhere — no local Desktop API path) | ✅ Done |
| Academia.edu, ResearchGate, JSTOR/Web of Science, grey literature | 🚫 Not planned — no reliable API for any of them, see Phase 3 |

---

## Next, in order

The order of the next work, and why. Each step names what it depends on.

1. **Upgrade tests of the whole app on a real deployment.** Nothing merged since `v0.4.1` has run on a real deployment: the bug-fix
   series, the stricter configuration loading (an invalid file now refuses to start), the removal of the review
   pipeline and the stream run records. They are tested together on a clean baseline, before a large refactor is
   stacked on top. Before the upgrade:
   - an image of current `main` is needed, because the chart still points at `0.4.1`;
   - the configuration is checked against the new loader (`prismarium status` and `prismarium serve` refuse an invalid
     file, `chat.provider = "anthropic"` is refused, and `[output]` and the auto-save keys are ignored);
   - the vault is backed up.

   After it: a smoke test (the server starts, `GET /status`, a manual stream run returns `accepted` and writes a record
   under `.vault-files/stream-runs/`, chat, a Zotero import), and a read-only scan of the vault for the cases in
   [Suspected bugs](suspected-bugs.md): files with a node's stem that are not its companion, and nodes with several
   files. Findings are fixed before the next step.
2. **Tests for the vault's operations, in parallel with step 1.** Through the real entry points, against a real vault,
   for create, resolve, rename, move and delete with a companion and with links to the node. They pin the behavior
   that must survive the refactor. Cases where the code is wrong today are not pinned: their tests are written as the
   intended behavior and arrive with the fix in step 3, each checked to fail on the old code.
3. **Slugs and forms, stage 1** ([Slugs and forms](specs/slugs-and-forms.md)). One unit answers which files belong to a
   slug, and create, rename, move and delete use it. This fixes the stray file adopted by a new node, the files left
   behind, and the links that carry the folder after a move. It changes no route and no stored file, so an existing
   vault needs no migration. The vault is backed up before it reaches a real deployment. One pull request.
4. **Slugs and forms, stage 2.** Recording which form is primary, the registry of converters, explicit conversions in
   the UI, and client-made renditions. It waits for the open questions in the spec: how the primary is recorded, where
   a dashboard sits, the word companion, and bundles.
5. **Welcome page and dashboards** ([Welcome page](specs/welcome-page.md), [Dashboards](specs/dashboards.md)). They
   depend on the `.mdd` extension being handled by the vault tree and the open and save routes, and on the run records,
   which exist.

---

## Phase 1 — Enhanced Analysis

- Better comparative analysis and trend detection across papers
- Improved deduplication (fuzzy matching, DOI-based)
- Multiple output formats: HTML, PDF, LaTeX, Word
- Performance: concurrent source search, LLM batching
- Better CLI error messages and progress output
- **Ollama resilience** — graceful degradation when Ollama is unavailable at startup or drops mid-session. ✅ Both indexers now handle the manifest side correctly: ChromaDB's `_upsert_file` and the knowledge graph's `_extract_file` only advance their manifest on genuine success (a section that legitimately found nothing still counts; a denied lease/connection error/bad status doesn't) — a file that changed while Ollama was unreachable is retried next cycle instead of silently skipped forever. Remaining: expose clear Ollama-reachability status on the server health endpoint (not just the indexers' own retry behavior) at startup and mid-session.
- **WebSocket push events** — ✅ Done (see ADR-010). Rather than replacing REST, the server keeps REST for all CRUD/search/asset endpoints and adds one `/ws` channel purely for server-initiated push: `hot_reload`, `vault_change`, `stream_progress`. This replaces the old 2 s `/ui/dev/version` poll (kept only as a fallback when WS is unavailable — e.g. a restrictive proxy). Full REST→WS replacement was considered and rejected: it would cost `curl`-ability of the API for a use case (single client, localhost/LAN) where REST's caching/CDN advantages don't matter anyway. Remaining work: extend push coverage to note-content live-updates across multiple open clients, and stream the future chat feature's LLM tokens over the same channel.

---

## Phase 2 — Conversational Chat & On-Demand Knowledge Graphs

- **Chat** — ✅ Done on `main`: ask Prismarium questions about your vault (papers, notes,
  sources), grounded via ChromaDB semantic retrieval + native knowledge-graph context,
  synthesized by a backend-agnostic LLM interface (Ollama, llama.cpp, or OpenRouter —
  ADR-014), with tool-calling (`SEARCH_VAULT`/`GRAPH_CONTEXT`/`RECALL`), injection
  sanitization, and trust tiers (chat content is never citable as fact material). Chat
  sessions persist to the vault (`chats/*.sess`, pure JSON, versioned) as a session graph,
  not flat prose — a main line of turns with tool calls and per-claim citations as branches
  off each one, plus a pinning/Excerpt model (ADR-015) that compresses or keeps pinned turns
  verbatim depending on the backend's real context budget.
  Also on `main`: per-claim citations with real APA formatting (ADR-020, PR #74). The
  `THINK` tool + reasoning-step branches, Toulmin argumentation fields (populated as of PR
  #105), media attachments (human-input direction; no generator yet for assistant-produced
  media), and the `citation`/`paraphrase` relation split have all since merged too
  (`CHAT_SCHEMA_VERSION=5`) — see `docs/dev/specs/chat-session-graph.md`'s Status section for
  the exact, dated history.
- **Native knowledge graph module** — ✅ Done. Entity/relationship extraction
  (Instructor-based structured LLM output, ADR-016) and storage (Kùzu, an
  embedded graph DB) are no longer a third-party dependency — see ADR-013
  for the replacement and ADR-009's follow-up section for why, plus a
  progress UI page (sync status, chunk stats, dead-letter queue for failed
  extractions). `TODO.md` has what's still deferred
  (`ranked_nodes`/`surprising_connections` sophistication, image extraction).
- **Knowledge graphs from chat context** — ask Prismarium to generate a knowledge graph
  for a chat's subject. The knowledge graph module builds this internally to
  re-rank search results; this exposes that capability as a user-facing artifact
  scoped to a specific topic/conversation, rather than only an internal search index.

---

## Phase 3 — Sources

Done as of 2026-07-29: **PubMed** and **IEEE Xplore** are implemented (see
`docs/wiki/using/sources.md`), alongside a real per-source quota-control system
(`prismarium.services.rate_limiter.RateLimiter`) and a source-module registry
(`prismarium/integrations/sources/`) that replaced the old monolithic
`SearchAgent` dispatch. IEEE Xplore's rate limit is a conservative,
unverified placeholder until the user has a registered key and IEEE's real
API user guide — don't advertise it as fully reliable until that's
confirmed.

Not planned initially: Academia.edu, ResearchGate, JSTOR/Web of Science, and
grey literature were all considered and dropped (2026-07-29) — no reliable
API for any of them (HTML scraping / anti-bot measures / institutional-only
access), not worth the maintenance burden versus the API-backed sources
above. The half-implemented Academia.edu stub and the aspirational
`academia_rss`/`academia_search`/`researchgate` `SOURCE_REGISTRY` entries
were removed from the codebase the same day. Research Rabbit was also
evaluated and dropped the same day — no public API and no viable
integration path exists.

---

## Phase 4 — Zotero & Library

- Scheduled stream updates (cron-based, not just on-demand)
- **Welcome page: what's new** — the welcome page (`GET /home`) is the built-in root dashboard (next item). It shows
  recent notes, sources and chats and what streams found in the last 7 days: the papers each run accepted, a short
  summary of each and why it matches the stream's query. This replaces the planned email newsletter. Every run already
  reports each accepted paper with a summary and a reason and keeps them in a record file; what is missing is the page.
  Spec: [Welcome page](specs/welcome-page.md).
- **Slugs and forms** — a slug names a node that holds several forms: exactly one primary form, renditions made on
  demand (an HTML view, a diagram's image, a PDF from LaTeX, an EPUB's reader view) and preserved originals of what
  arrived rendered; a form can be a main file plus its assets. Conversions are explicit and standardized, and nothing
  converts automatically at intake yet. Staged: first reserve slugs and make rename, move and delete act on the whole
  node (this fixes the suspected bugs about stray files and left-behind files), then record the primary form and add a
  registry of converters, then the explicit conversions in the UI. Not built. Spec:
  [Slugs and forms](specs/slugs-and-forms.md); decision: [ADR-023](adr/ADR-023-slugs-and-forms.md).
- **Dashboards** — a dashboard is a `.mdd` file: Markdown with fenced blocks, each block a first-party type from a
  server registry (recent items, stream findings, vault stats) that loads on its own with progress and error
  display. The user adds dashboards anywhere in the vault; the welcome page is the built-in one and is not editable.
  Plugins that add block types wait for a trust model (see [known limitations](known-limitations.md)), and a Zotero
  block belongs to a Zotero plugin. Not built; implementation follows the upgrade tests of the whole app.
  Spec: [Dashboards](specs/dashboards.md); decision: [ADR-022](adr/ADR-022-dashboards-as-mdd-files.md).
- Better collection hierarchy management
- Mendeley, EndNote, RefWorks integration

---

## Phase 5 — Analytics & Visualization

- **Author analysis** — a per-author profile (paper count, specialization keywords, key publications) was built for
  the old literature review report and removed with it. It is to come back as an enrichment of the welcome page's
  "what's new": who wrote the papers a stream found. No institutional affiliation: no source Prismarium indexes
  captures it, and guessing it from an abstract would risk inventing it.
- **ConnectedPapers integration** — auto-generate links using DOI/arXiv ID/Semantic Scholar URL for citation network visualization. ConnectedPapers has no public API, but direct URL construction works
- Citation network analysis
- Author intelligence (extended): collaboration networks, research trajectories, institution mapping — builds on the author-analysis MVP above
- Trend monitoring: emerging topics, topic drift detection across updates
- Geographic distribution of research activity

---

## Phase 6 — Multi-platform (Long-term)

Platform matrix:

| Target | Client |
|--------|--------|
| Linux | Tauri desktop (primary) |
| Windows / macOS | Planned, native Tauri builds once I've got hardware to test on — not started |
| iOS / iPadOS / Android | Web client — browser points at a Linux host |

`prismarium-desktop` briefly supported WSL2 as a stopgap before native Linux hardware was
available, then dropped it (2026-07-30) once that stopgap was no longer needed — Linux-only
for now. That was never a real multi-platform story (WSL2 just runs the same Linux binary
under Windows), so it isn't a step toward this Phase; genuine native Windows/macOS builds
are separate, not-yet-started work.

- **Server** (`prismarium serve`) — Linux only. No macOS or Windows native server planned.
- **Tauri desktop** — Linux only today. Native Windows/macOS builds planned once hardware
  exists to build/test them on — not a port of the old WSL2-aware code.
- **Web client (PWA)** — ✅ Done. SvelteKit static build with `@vite-pwa/sveltekit` (manifest + Workbox service worker), served alongside `prismarium serve` at `/app`. On Android, iOS, and macOS, users install it from the browser ("Add to home screen") and it runs as a standalone app — own icon, no browser chrome, appears in the app launcher. No store, no fee, no review. Remote access (outside the home LAN) is covered by the zone-based deployment model — see [deployment-models.md](../wiki/setup/deployment-models.md) and ADR-011 — rather than Tailscale specifically.
- Shared research projects and multi-user Zotero group support
- Distributed processing for large-scale searches

---

## Phase 7 — Generation and productivity (future)

Not started, and not goals yet (see [Vision](vision.md)): they wait until finding, organizing, keeping and
consulting hold up.

- **Productivity tools for production** — tools that help turn what the vault holds into work you produce. What they
  are depends on the delivery: a video script, a magazine article, a conference talk, a class and a tutorial each have a
  different pipeline (structure, length, citation style, media, output format) and different tools. So production is
  organized per delivery target, not as one generic export. What the targets share is the vault side: gathering
  and citing material, and checking it against the sources. Which targets come first, and whether each is a plugin, wait
  for a real need and for the plugin trust model (see [known limitations](known-limitations.md)). They support the
  user's work; they do not write it.
- **Generation** — drafting text from the vault, with each statement traceable to a source. The chat stays
  consultative until this is designed.

---

## Development Principles

- Core first — get a feature solidly working before layering the next one on
- No cloud dependencies for core functionality — local LLM, local Zotero reads
- Simple by default — complex features are opt-in via config
- Academic integrity — maintain reproducibility and source attribution
