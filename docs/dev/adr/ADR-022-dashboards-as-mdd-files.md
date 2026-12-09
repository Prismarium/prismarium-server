# ADR-022: Dashboards as `.mdd` Files with Domain Blocks

**Date:** 2026-12-08
**Author:** CServinL
**Status:** Proposed

## Context

Prismarium needs a welcome page that shows what is new, and later pages a user can arrange and keep: dashboards. A
dashboard is mostly prose and headings with a few live parts, such as the most recently changed notes or the papers
a stream found this week. The page must open at once even when one live part is slow or fails, and it must stay out of
the knowledge graph and the search indexes, which would otherwise index the page definitions as if they were content.

## Decision

A dashboard is a **`.mdd` file**: Markdown, with **fenced blocks** whose info string names a block type and whose body
is a YAML mapping of arguments. The built-in welcome page is the root dashboard, shipped with the server and not
editable. Users add their own `.mdd` files anywhere in the vault.

````
```recent-items
kinds: [notes, sources]
limit: 5
```
````

- The server renders the Markdown as it renders a note, and replaces each known block with a placeholder. The client
  fills each placeholder by asking the server for that block's data, and shows progress while it waits and an error
  when it fails. One slow block never holds up the page.
- Block types are first-party and registered in the server. Third-party blocks (plugins) are not designed: they need a
  trust model first.
- Details are in the [Dashboards](../specs/dashboards.md) and [Welcome page](../specs/welcome-page.md) specs.

## Why a new extension

The indexers, the file listing and sync all select files by extension. Today they take `.md`, so a `.mdd` file is
left out of all of them without a rule to maintain, and "is this a dashboard" is answered by the file name.

## Alternatives considered

- **A `.md` file with a front-matter marker.** Every indexer and the listing would have to read each file's front
  matter and skip dashboards; one missed place indexes them.
- **A YAML node like a stream.** Dashboards are mostly prose, which is awkward in YAML, and a Markdown dashboard
  degrades to readable text in any viewer.
- **Server-rendered HTML only, no blocks loaded by the client.** One failing block, such as a Zotero call, would
  delay or break the whole page.

## Consequences

- The vault tree, the file open and save routes and the UI must learn the extension; today the tree lists only
  `.md`, `.html` and stream YAML.
- Editors do not know `.mdd`: no Markdown highlighting until associated with it.
- A dashboard is one form of a slug, beside the text form and the original: see [Names and forms](../ontology.md#names-and-forms).
  Rename, move and delete must therefore take it along, which the code does not yet do for any second file of a slug.
- Sync takes `.md` files and stream YAML only, so dashboards are not synced to the desktop copy unless sync is
  extended.
- A new persisted format falls under [ADR-019](ADR-019-persisted-format-governance-and-migrations.md).
