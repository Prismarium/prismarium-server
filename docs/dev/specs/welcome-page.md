# Welcome page

- **Status:** draft. The page exists in a basic form; the rest is design.
- **Verified against code:** `GET /home` read in `server/app.py`. The design is not checked against code.

## Goal

When someone opens Prismarium, in a browser or in the desktop app, the first thing they see tells them what has
changed and what their streams found, without their asking. The server decides what the page contains; the client
only displays it. The desktop app has no page of its own: it loads the web UI.

## Today

`GET /home` returns the rendered page. What it shows, and the `notes/home.md` override, are requirement R8 of
[Status, logs and the home page](operations.md). It has no requirements of its own yet.

## Design

This is design. None of it is built, and none of it has tests.

- **The welcome page is the built-in root [dashboard](dashboards.md).** Its source is a `.mdd` file shipped with the
  server. It is not read from the vault, and a note named `home` no longer replaces it. A user's own pages are
  dashboards in the vault.
- **Its content** is a heading, a `vault-stats` block, a `stream-findings` block for the last 7 days and a
  `recent-items` block. Each block loads on its own.
- **"What's new" is a time window.** `stream-findings` shows the runs that finished in the last `days` days (7 by
  default, set in the block). The server keeps no record of who has looked, so the page is the same on every device
  and reloading it never hides a result.
- **Stream results come from the run records.** Every run keeps one ([Research streams](research-streams.md), R19 to
  R21), so the page only reads them.
- **Zotero is not part of it.** Recently added Zotero bookmarks are a block of a Zotero plugin, with its own progress
  and error display, and are added to a dashboard like any other block.
- **The page writes nothing to the vault** (ontology axiom 4).

## Non-goals

Email or any other push delivery. A user-editable welcome page: editing is for the user's own dashboards. Plugins.

## Open questions

- Whether a page needs a route that lists the run records, or the block reads them directly.
- The questions about the file format and routes in [Dashboards](dashboards.md).

## Interfaces

`GET /home` exists. The routes for the rendered shell and for block data are not designed.

## Related

[Dashboards](dashboards.md), [ADR-022](../adr/ADR-022-dashboards-as-mdd-files.md),
[Status, logs and the home page](operations.md), [Research streams](research-streams.md), [Roadmap](../roadmap.md).
