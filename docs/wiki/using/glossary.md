# Glossary

The words Prismarium uses, in plain language. For the precise, technical definitions, see the
[ontology](../../dev/ontology.md).

**Vault.** The folder on the server that holds your notes, imported sources, chats and streams. You can
reorganize it freely. See [Features](features.md).

**Source.** A paper, document or web page you chose to bring into the vault because you are working with it.
It is the work of others, so Prismarium does not rewrite it; you can correct its bibliographic details. A source
usually comes from a Zotero item and may sit next to the original PDF or page.

**Note.** Your own writing in the vault: ideas, summaries, connections. Notes are what you produce; sources are
what others produced.

**Chat.** A saved conversation with a language model, grounded in your vault. You choose the notes and sources it
starts from, and it can search the rest of the vault while it answers. If a Zotero library is connected, it can also
search that.

**Excerpt.** The note a chat keeps from the turns you pin. Pin or unpin a turn and the excerpt is rewritten.

**Claim marker.** The small numbered mark, like a footnote, after a statement in a chat answer. The list under the
answer says what backs each one: a document of yours (a quote, a paraphrase, an interpretation, or a link between
several documents) or the model's own reasoning, which has no document behind it. A mark on your documents can also
carry a check of whether the answer represents the document faithfully. That check is done by a model, so it can be
wrong.

**Link, embed and citation.** Three ways to connect notes. `[[name]]` links to another node. `![[name]]` shows
that node's content in place. `[[@citekey]]` cites a source by its short key, such as `vaswani2017`. A link or
citation that points at nothing is shown as a visible warning, never dropped quietly. Renaming a node updates the
links to it.

**Stream.** A saved search that re-runs on a schedule and keeps adding what it finds. A stream never removes what an
earlier run accepted. See [Research streams](streams.md).

**Zotero library and collection.** Your Zotero library holds every paper any stream has found, as bookmarks. Each
stream also has its own collection in Zotero, holding the papers that stream judged relevant to its query. The same
paper can be in several collections. A paper being in the library only means it was found.

**Import.** Turning a Zotero item into a source in your vault. It is always your decision: streams never add
sources to the vault on their own. See [Zotero](zotero.md).

**Knowledge graph.** A map of the things and relationships a language model finds in your notes and sources. Chat
uses it to answer questions that span documents, and it can help rank search results. It is rebuilt in the
background after you change the vault.

**Literature review (legacy).** A one-off report a language model writes about a topic from the abstracts of the
papers it finds. It is not an academic review. It runs as a job started through the API, since no screen starts it,
and the report is saved as a file; it is not added to your vault unless you copy it in. Streams are the supported
way to follow a topic.
