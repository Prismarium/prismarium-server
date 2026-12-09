# Slugs and forms

- **Status:** draft. The code knows part of this; the rest is design. Implementation is staged, and follows the upgrade
  tests of the whole app on a real deployment.
- **Verified against code:** `services/vault.py` (`unique_slug`, `_companion_ext`, `rename_node`, `move_node`,
  `delete_node`, `find_file`, `ensure_md_format`) was read and the behaviors under "Today" were run in a temporary
  vault. The design is not checked against code.

## Goal

Working with documents and with an AI at the same time means the same content exists as a part you edit and a part
you deliver: Markdown and its HTML view, a diagram's text and its image, LaTeX and its PDF, an EPUB and its reader
view. And new material often arrives already rendered: a PDF, an image, an article's HTML. The vault has to hold all
of these under one name, know which one is the editable one, and move, rename and delete them as one thing.

This spec says what a slug is, what a form is, and how forms relate. It is the one home for that; the decision and its
alternatives are in [ADR-023](../adr/ADR-023-slugs-and-forms.md).

## Terms

- **Slug.** The name of a node, as a path a person can walk: the file name without the extension, with the folders in
  front of it written with `--` (`papers--smith2020`). It names a place, not a file.
- **Form.** One representation of the node's content in one format, told apart by its extension. A form is a main file
  plus its **assets**: an HTML page and its images are one form, though two or more files, and every operation treats
  them as one.
- **Primary form.** The one form that is edited and is authoritative. Each slug has exactly one. For a hand-written
  note it is the `.md`; for a diagram it is the diagram's own text or file; for new material it is either the file as
  it arrived or the form the user converted it to.
- **Rendition.** A form derived from the primary by a converter: the HTML view of a `.md`, the image of a diagram, the
  PDF built from LaTeX, an EPUB's reader view, and, for a PDF kept as the primary, the `.md` extracted from it for
  indexing. A rendition is made on demand, is never edited, and can be remade.
- **Preserved original.** A file kept exactly as it arrived when the user converted it into another primary form. It
  is not derived from the primary, so it cannot be remade: it is never overwritten by a conversion and not deleted when
  a rendition is.
- **View.** Showing a form in a client with HTML tooling, without making a new file: an image, an SVG, a PDF in the
  browser's viewport, a draw.io diagram in its viewer, Mermaid or formulas through a client library, HTML in a
  sandboxed frame. A view is not a rendition.
- **Text form.** The `.md` of a slug, when it has one, whether primary or a rendition. The indexers, search and chat
  read this and nothing else.

These roles are about the files of one slug. They are not the node kinds Source (information that came from outside)
and Note (self-authored material), which are a separate axis: a Source and a Note both have a primary form and
renditions.

## Design

This is design. None of it is built beyond what "Today" says, and none of it has tests.

**Identity**

- A slug names a node with one primary form, any number of renditions and any number of preserved originals.
- At most one form per extension. Assets do not count as forms.
- `[[slug]]`, `![[slug]]`, `[[@citekey]]` and the routes that take a slug resolve to the node. What is read as its
  content is the text form.
- Creating a node reserves its slug against every file that already has that stem, whatever the extension, so a new
  node never adopts an unrelated file.
- A slug with no text form is not indexed, whatever its other forms hold.

**Operations act on the whole node**

- Rename, move and delete take every form and every asset with them, and none is left behind under the old name or
  place. A failure part-way puts back what moved, as the move of a companion does today.
- Deleting a rendition never deletes the primary form or a preserved original. Deleting the node deletes everything.
- Links that name the node are rewritten on rename, and on a move when they carry the folder.

**Viewing**

- The server sends a form as it is, and the client picks a viewer by extension. Only the forms that no client viewer
  can show need a rendition to be seen.
- The clients are the web UI and the desktop app, which loads the same UI, so a viewer is written once.
- A view never runs a form's own scripts with the privileges of the app: an image or an SVG is shown as an image, HTML
  and a diagram viewer in a sandboxed frame without access to the app's origin, and a PDF in the browser's own viewer.

**Conversions are explicit**

- Nothing converts automatically at intake in this stage. Intake stores what the user gives it, and the user says which
  form is the primary: sometimes the file as it arrived, sometimes the form they converted it to, by hand or with one
  of the standardized conversions.
- A conversion is requested for one slug and runs from a registry of converters, the ones Prismarium and docu-craft
  provide: for example Markdown to HTML, PDF to Markdown, HTML to Markdown, an EPUB to its reader view, diagram source
  to an image. A conversion that cannot be done says why and changes nothing.
- A converter runs where it can. Most run on the server (docu-craft, Python). For formats a browser can draw, a client
  can run it in its webview: it views an SVG or a draw.io diagram, saves the picture as a PNG and uploads it as a
  rendition of that slug. The server runs no browser, so these conversions need a client connected, and a rendition
  made this way says which client made it and from which version of the primary.
- A conversion to a rendition replaces an older rendition of the same extension. A conversion that makes a new primary
  form from a received file creates a new file, keeps the received one as a preserved original, and changes nothing
  else.
- A rendition older than its primary is reported as stale. Renditions are made on demand.
- Automation of conversions at intake is not designed, and waits.

## Today

- A node is a `.md` file, and a Source or Note has at most one companion file, which is the first of `.pdf`, `.html`,
  `.htm`, `.svg`, `.epub`, `.docx`, `.tex`, `.drawio`, `.jpg` and `.jpeg` found with the same stem
  ([Vault and nodes](vault-and-nodes.md), R9). Other extensions, `.png` among them, are not recognized.
- Nothing records which file is the primary. The `.md` is always treated as the node.
- Rename, move and delete take the `.md` and that one companion and leave any other file with the stem behind.
- A free slug is one with no `.md` and no `.sess`, so a stray file with the same stem becomes the companion of a new
  node.
- The `.md` is rendered to HTML on each request and never stored. `POST /notes/{slug}/md` makes the `.md` body from a
  PDF or HTML companion when asked. Zotero import and the promotion of a chat attachment convert a PDF to Markdown
  without being asked ([Zotero access, import and promotion](zotero-import.md), R10 and R13).
- There is no registry of converters. A `.drawio`, `.tex` or `.svg` companion is shown as a code block.
- The UI has a viewer for an `.html` original only: a frame with `sandbox="allow-scripts"` and no same-origin access.
  The route that sends an original, `GET /notes/{slug}/original`, sends the file as it is with its own content type
  (`text/html`, `image/svg+xml`) and no `Content-Security-Policy`, `X-Content-Type-Options` or `Content-Disposition`,
  so opening it directly runs its scripts in the app's origin (run, with an HTML and an SVG upload). That is in
  [Known limitations](../known-limitations.md).

The first three are in [Suspected bugs](../suspected-bugs.md).

## What this settles

- Stray files adopted by a new node, and files left behind by rename, move and delete: one rule each (reservation, and
  operations on the whole node).
- Links that carry the folder after a move, and links in chats after a rename: both are the same fact, that an address
  changed and every place that names it must follow.
- The conflict between ADR-021, which treats an `.html` file as a node with a companion `.md`, and the spec and
  ontology, which do the reverse: both files are forms of one slug, and which is primary is recorded and not guessed.
- Where a dashboard sits ([Dashboards](dashboards.md)), once the question below is answered.

## Non-goals

Automatic conversion at intake. Converting a received file without the user asking. Editing renditions. Choosing
converters for formats no standardized conversion covers; the user converts those by hand. A browser on the server
for rendering without a client.

## Open questions

- **How the primary form is recorded.** The `.md` has front matter, but a slug whose primary is a PDF or an image has
  none. The options are front matter on the `.md` that lists the other forms, a convention by extension (for
  example `.md` before everything else), or a small manifest file per slug. Whether every slug must have a text form,
  even if it is only a short description, belongs to this.
- **Dashboards.** A dashboard has content of its own, which is not a rendition of a note, so a slug with both a `.md`
  and a `.mdd` has two authored forms and breaks "exactly one primary". Either a dashboard is a node of its own, with
  its own slug and links to the note, or a slug may have a dashboard form beside its text form.
- **The word companion.** The code and the specs say companion for the sibling original file, and a form's own assets
  are a different thing. The proposal is to say assets for the second and to retire companion.
- **Bundles.** How the vault knows which files are the assets of a form, for example the images of an HTML page:
  by a naming convention for a folder beside the file, or by the form declaring them.
- **Client-made renditions.** How a client uploads a rendition and how the server records it: a new route, or the
  existing upload of a file. Whether a rendition is trusted any less than one the server made. Which formats the
  clients view, and with which libraries.
- **Stored renditions.** Whether a rendition made on demand is kept on disk, and where (next to the primary, or in
  `.vault-files/`), or made again each time. How staleness is told: modification times or a hash.
- **Conversions that run without being asked today.** Zotero import and attachment promotion convert a PDF to
  Markdown automatically. Whether they stay as they are or become explicit.
- **Ambiguous bare slugs.** Two files with the same stem in different folders are reached by the bare slug as
  whichever the directory walk meets first ([Vault and nodes](vault-and-nodes.md), R4). Whether such a link should be
  refused, listing the candidates, and chat claims store the compound slug.
- **Chats and streams.** Whether a chat (`.sess`) and a stream (`.yaml`) are forms of a slug in the same namespace as
  notes, or stay in their own.

## Related

[ADR-023](../adr/ADR-023-slugs-and-forms.md), [ADR-021](../adr/ADR-021-vault-node-identifiers.md),
[Vault and nodes](vault-and-nodes.md), [Dashboards](dashboards.md), [Ontology](../ontology.md#names-and-forms),
[Suspected bugs](../suspected-bugs.md).
