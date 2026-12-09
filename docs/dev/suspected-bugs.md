# Suspected bugs

Places where the code and the documentation disagree and the code is the likely culprit, found
while fact-checking the docs. The docs describe the intended behavior; each entry here is a
candidate fix on the code side. Verification states which checks were done: **read** means
the code was read, **run** means the behavior was reproduced.

## Creating a node adopts an unrelated file with the same stem

- **Where:** `prismarium/services/vault.py` — `unique_slug` and `_companion_ext`.
- **Behavior:** a free slug is one with no `.md` and no `.sess` of that name. A stray `notes/resume.pdf` does not
  count, so `create_note("Resume")` gets the slug `resume`, and the node reports `original_ext = .pdf`: the unrelated
  file has become its companion, and is moved and deleted with it.
- **Expected:** a new node reserves the stem against every file with it, whatever the extension
  ([Slugs and forms](specs/slugs-and-forms.md), identity).
- **Verification:** run.

## Rename, move and delete take only one of a slug's other files

- **Where:** `prismarium/services/vault.py` — `_companion_ext`, `rename_node`, `move_node`, `delete_node`.
- **Behavior:** with `resume.md`, `resume.pdf`, `resume.png` and `resume.mdd`, only the `.md` and the first extension
  found in `COMPANION_EXTS` (`.pdf`) go with the node. Deleting it leaves the other files in place; renaming it to `cv`
  gives `cv.md` and `cv.pdf` and leaves `resume.png` and `resume.mdd` under the old name; moving it to another folder
  leaves them behind. `.png` is not in `COMPANION_EXTS` at all.
- **Expected:** every form of a slug moves, renames and is deleted together, and the list of forms is not a fixed list
  of extensions ([Slugs and forms](specs/slugs-and-forms.md), operations on the whole node).
- **Verification:** run (delete, rename and move).

## A move does not rewrite links that carry the folder

- **Where:** `prismarium/server/app.py` — the move route, which unlike the rename route does not call
  `rewrite_links_to`.
- **Behavior:** after a node is moved to another folder, `[[dir--name]]` and `[[vault:/dir/name]]` links to it point at
  the old folder and render as broken. Bare `[[name]]` links keep working.
- **Expected:** [Axiom 9](ontology.md#axioms): links stay valid when a node's address changes.
- **Verification:** read.

## A stream run needs NLTK data that the image does not contain

- **Where:** `Dockerfile`; `prismarium/utils/text.py` — `significant_words`.
- **Behavior:** the image has the NLTK library but not its `punkt_tab` and `stopwords` data. The first stream run on a
  new volume downloads them while the request is open. When that download fails (a name-resolution error, no outbound
  access), the run ends with HTTP 500 and `LookupError: Resource punkt_tab not found`, and a retry downloads again.
  Observed on a real deployment: `stopwords` downloaded, `punkt_tab` failed with `Network is unreachable`, and the same
  call succeeded a minute later.
- **Expected:** a container that starts has what its features need, or a missing download is reported as such, not as a
  server error. The data is small, so building it into the image is the simpler of the two.
- **Verification:** run.

## `prismarium status` reports Zotero as unreachable on any failure of a 2-second probe

- **Where:** `prismarium/integrations/zotero/client.py` — `check_web_api_reachable`; `prismarium/cli/prismarium_cli.py`.
- **Behavior:** the probe has a 2-second timeout and returns false for every exception, and the CLI then prints
  "Unreachable — check credentials and internet connectivity". A slow or failed name lookup gives the same message as a
  wrong key, and makes `prismarium status` exit with an error. Seen once on a real deployment a few seconds after the
  container started: `prismarium status` reported Zotero unreachable while `GET /zotero/status` and the next two
  `prismarium status` runs reported it reachable.
- **Expected:** the message names the cause (rejected credentials, no route, timeout), and a transient failure does not
  read as a configuration error.
- **Verification:** read; the transient failure was observed, not reproduced on demand.
