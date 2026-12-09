# Vision

What Prismarium is for, what it is not, and the principles every feature is held to. Specifications
say what a feature does; this page says why the product has it.

## Goals

1. **Find literature.** Discovery keeps working when you are not looking. Research streams run saved
   searches over several academic sources and keep the papers that fit, each with a summary and the
   reason it matches. The welcome page shows what is new.
2. **Organize literature.** One library, not several scattered ones. Zotero items, imported PDFs and
   web pages become sources with stable citation keys and names (slugs). Duplicates are caught, and
   the original file is always kept, in whatever format it arrived.
3. **Keep knowledge you can build on.** Notes, sources, claims, links and citations are tied
   together, so that what you know stays connected and traceable to where it came from.
4. **Consult and validate.** You ask the vault questions and check statements against it. Chat
   answers come from your own material and carry what backs each claim, so you can verify them. You
   can find out what you know about a topic, what supports it and what contradicts it.

## Direction

These are not goals yet. They wait until the four goals hold up.

- **Generation.** Drafting text from the vault. Traceability is what would make generated text
  checkable, so it comes after goals 3 and 4, not before.
- **Productivity.** Tools for producing work from what the vault holds. They depend on the delivery: a
  video script, a magazine article, a conference talk, a class and a tutorial each have their own pipeline and
  tools, so production is organized per delivery target and not as one generic export. What they share is the vault
  side: gathering and citing material and checking it against the sources.

## Not goals

- A writing tool, today. The chat is consultative, not generative.
- A general note-taking app. Notes exist to support sources and understanding.
- A replacement for Zotero. Prismarium adds to a Zotero library; Zotero stays the reference manager.

## Principles

- **Traceability.** Nothing Prismarium shows is unsupported: every summary, answer and claim points
  back to a source, or says that it is an inference.
- **Your data stays yours.** The vault is plain files in open formats, usable without Prismarium.
- **Nothing is lost.** Originals and run records are kept. Conversions are explicit, and never
  replace your primary file.
- **The AI proposes, you decide.** The model summarizes, ranks and answers. It does not silently
  change your notes or choose which form of a document is primary.
- **Runs on your own hardware.** Local models and self-managed services are first-class.

## Where each goal lives

| Goal | Main specifications | Roadmap |
|---|---|---|
| Find | [Research streams](specs/research-streams.md), [Source discovery](specs/source-discovery.md), [Welcome page](specs/welcome-page.md) | Welcome page, dashboards |
| Organize | [Zotero import](specs/zotero-import.md), [Slugs and forms](specs/slugs-and-forms.md), [Vault and nodes](specs/vault-and-nodes.md) | Slugs and forms |
| Keep | [Vault and nodes](specs/vault-and-nodes.md), [Ontology](ontology.md) | Slugs and forms |
| Consult and validate | [Chat](specs/chat.md), [Chat session graph](specs/chat-session-graph.md) | Knowledge graphs from chat context |
