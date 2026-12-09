# ADR-023: Slugs and Forms: One Primary Form, Renditions, Preserved Originals

**Date:** 2026-12-09
**Author:** CServinL
**Status:** Proposed

## Context

The vault began as `.md` files only. Working with documents and an AI at the same time showed that the same content
needs more than one format: the part that is edited (Markdown, the text of a diagram, LaTeX) and the part that is
delivered (an HTML view, an image, a PDF, an EPUB's reader view). New material also often arrives already rendered, as
a PDF, an image or an article's HTML.

The slug started as a name the HTTP routes use. The code and the documents grew a companion file to hold a second
format, one per node, picked from a fixed list of extensions. Nothing says which file is the content, and the
operations on a node (create, rename, move, delete) know about the `.md` and that one companion only. The audit in
[Suspected bugs](../suspected-bugs.md) found a new node adopting an unrelated file with its stem, and files left
behind by rename, move and delete.

## Decision

A slug names a node, and the node is a set of **forms**, one file or bundle per extension. Exactly one form is the
**primary form**: the one that is edited and authoritative. The others are **renditions** derived from it on demand, or
**preserved originals** kept as received. A form is a main file plus its assets and is handled as one. The indexers read
the text form, the `.md`, whichever role it has.

Conversions are explicit and on demand, from a registry of standardized converters. Most run on the server; for formats
a browser can draw, a client can run one in its webview and upload the result as a rendition. A client can also **view**
a form directly, with HTML tooling and without a new file. Nothing converts automatically at intake in this stage. The terms, rules and open questions are in the [Slugs and forms](../specs/slugs-and-forms.md)
spec.

These roles are separate from the node kinds Source (information from outside) and Note (self-authored material).

## Alternatives considered

- **Keep `.md` for everything.** A diagram, a PDF or a LaTeX document would have to be pasted into Markdown, losing
  what the format is for.
- **Several equal files with no roles, as now.** It is what produced the orphaned files and the adopted strays: with
  no primary, no operation knows what belongs together or what may be regenerated.
- **Extract rendered input automatically at intake.** A conversion cannot always be done, and it loses information
  (layout, figures), so doing it without being asked could replace the only good copy. It waits until the explicit
  conversions are trusted.
- **A separate namespace per format.** The same document would have a different name in each format, and links would
  need to say which.

## Consequences

- The vault spec's one-companion requirements (R9, R10, R12) are replaced when this is built; the companion becomes the
  set of forms and assets.
- Something has to record which form is the primary, and how a bundle's assets are known. Both are open questions.
- ADR-021's description of an `.html` file as a node with a companion `.md` no longer holds: both are forms of one slug.
- Dashboards ([ADR-022](ADR-022-dashboards-as-mdd-files.md)) must fit the one-primary rule, which is an open question.
- Converters depend on docu-craft for the formats it covers, and on a connected client for the ones that need a
  browser to draw.
- The route that sends an original sends it as it is from the app's own origin, which a viewer must not rely on; see
  [Known limitations](../known-limitations.md).
- The order of the work, and what comes before it (the upgrade tests on a real deployment), is in the [roadmap](../roadmap.md).
- Implementation is staged: reserve slugs and operate on whole nodes first, which fixes the known bugs; then record the
  primary and add the converter registry; then the explicit conversions in the UI.
