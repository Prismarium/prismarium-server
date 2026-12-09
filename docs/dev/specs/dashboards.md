# Dashboards

- **Status:** draft. Nothing here is built. Implementation follows the Forge upgrade tests of the whole app.
- **Verified against code:** not verified; the facts about today's code are in [ADR-022](../adr/ADR-022-dashboards-as-mdd-files.md)
  and the [welcome page](welcome-page.md) spec.

## Goal

Let a person arrange a page of live parts of their vault, the way they arrange a note. The page that opens when
Prismarium starts is the default dashboard; the user can add others. The reasons for the file format are in
[ADR-022](../adr/ADR-022-dashboards-as-mdd-files.md).

## Design

This is design. None of it is built, and none of it has tests.

**The file**

- A dashboard is a `.mdd` file: Markdown with fenced blocks. Any `.mdd` file in the vault is a dashboard, and it is
  the dashboard form of its slug ([Names and forms](../ontology.md#names-and-forms)).
- The indexers, search and sync take `.md` files, so a `.mdd` file is not indexed, searched or synced unless one of
  them is changed to take it.
- A dashboard writes nothing: its blocks only read ([Axiom 4](../ontology.md) is unaffected).

**Blocks**

- A block is a fenced code block whose info string is a block type and whose body is a YAML mapping of that type's
  arguments. An empty body means the defaults.
- A block type is registered in the server with its name, its arguments and defaults, and the function that returns
  its data. Adding one is like adding a search source: [Adding a source](../adding-a-source.md).
- An unknown block type is shown as a visible warning and never dropped quietly, as a broken link is. Arguments that
  do not validate show an error in place of that block only.
- The first-party block types are:

| Block | Arguments (defaults) | Shows |
|---|---|---|
| `vault-stats` | none | The number of sources, notes, chats and streams |
| `recent-items` | `kinds` (notes, sources, chats), `limit` (5 per kind) | The most recently changed items of each kind, newest first, with title and time |
| `stream-findings` | `days` (7), `streams` (all), `limit` | For each stream run that finished in the last `days` days: the stream, the time, and the papers it accepted with title, authors, link, summary and reason, from the run records ([Research streams](research-streams.md), R19 to R21) |

- Blocks for Zotero, such as recently added bookmarks, are not first-party: they belong to a Zotero plugin.

**Rendering**

- The server renders the Markdown to sanitized HTML as it does for a note ([Rendering](rendering-and-safety.md)) and
  replaces each known block with a placeholder that carries its type and arguments.
- The client fills each placeholder by asking the server for that block's data, independently of the others. While a
  request is in flight the placeholder shows progress; when it fails it shows an error icon and the reason. The page
  never waits for a block.
- Block data is sent as data, and the client renders it with a component for that block type. Block output is
  treated as untrusted content in the same way as other rendered content.
- The routes carry the same authentication as the rest of the API.

**The built-in dashboard**

The root dashboard is the [welcome page](welcome-page.md). It is shipped with the server, shown when the app opens,
and cannot be edited or replaced from the vault.

## Non-goals

Plugins and third-party block types, which wait for a trust model (see [Known limitations](../known-limitations.md)).
Dashboards per user, sharing and permissions. Email or other delivery. A dashboard editor beyond editing the file as
text.

## Open questions

- **A slug with only a dashboard.** A dashboard is the dashboard form of a slug, in the same namespace as the other
  forms ([Names and forms](../ontology.md#names-and-forms)), so resume.md and resume.mdd are one slug. What `[[name]]`
  resolves to when the slug has no text form, only a dashboard, is not decided.
- **Front matter.** May a `.mdd` file carry front matter (a title)? If it does, it is a persisted format and needs a
  `schema_version` ([Persisted formats](persisted-formats.md)).
- **Where it is listed.** How the vault tree and the open and save routes list and handle the extension, and whether a
  new node type is added.
- **Sync.** Whether dashboards are synced to the desktop copy of the vault, which today takes `.md` files and stream
  YAML only ([Vault sync](sync.md)). The desktop shows the server's UI, so it does not need them to display one.
- **Live updates.** Whether blocks refetch on a `vault_change` message or only when the page is opened.
- **Folders.** Whether a folder can name one of its dashboards as its landing page.
- **Runs of deleted streams.** Whether `stream-findings` shows the records of a stream that no longer exists. They
  are kept on disk.

## Related

[ADR-022](../adr/ADR-022-dashboards-as-mdd-files.md), [Welcome page](welcome-page.md),
[Research streams](research-streams.md), [Rendering and safety](rendering-and-safety.md), [Roadmap](../roadmap.md).
