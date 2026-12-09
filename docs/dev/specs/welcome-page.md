# Welcome page

- **Status:** draft. The page exists in a basic form; most of what is described under Direction is not built.
- **Verified against code:** `GET /home` read in `server/app.py` at `main` at `2b65d23`. Direction is design, not
  checked against code.

## Goal

When someone opens Prismarium, in a browser or in the desktop app, the first thing they see tells them what has
changed and what their streams found, without their asking. The server decides what the page contains; the client
only displays it. The desktop app has no page of its own: it loads the web UI.

## Today

`GET /home` returns the rendered page. What it shows, and the `notes/home.md` override, are requirement R8 of
[Status, logs and the home page](operations.md). It has no requirements of its own yet.

## Direction

This is design. None of it is built, and none of it has tests.

- **The page is managed by the server.** It is the default dashboard (see the [roadmap](../roadmap.md)). A note named
  `home` no longer replaces it.
- **Recent activity:** recently changed notes, sources and chats, newest first. The data is local, and the vault
  listing already sorts by modification time.
- **Recently added Zotero bookmarks,** newest first. This is a call to the Zotero API, so it can be slow or fail. It
  must never stop the page from loading: when Zotero is not configured, unreachable or offline, the section is left
  out or says so, and the rest of the page is rendered.
- **What streams found:** for each stream run since the visitor last looked, the papers it accepted, a short summary
  of each, and why it matches the stream's query. A run already produces this: its result lists each accepted paper
  with a summary and a reason ([Research streams](research-streams.md), R19 and R20). What is missing is a record that
  keeps it after the response, with the stream and the time of the run.
- **The page writes nothing to the vault** (ontology axiom 4). Stream results are read from the run record.

## Non-goals

Email or any other push delivery. A user-editable page and plugins: those belong to dashboards, which are on the
roadmap and not designed.

## Open questions

- What "since the visitor last looked" means, and where that is stored: per user, or per client.
- How many runs the record keeps, and in which format. A new persisted format is governed by
  [Persisted formats](persisted-formats.md).

## Interfaces

`GET /home` exists. Any new route for the sections above is not designed.

## Related

[Status, logs and the home page](operations.md), [Research streams](research-streams.md), [Roadmap](../roadmap.md).
