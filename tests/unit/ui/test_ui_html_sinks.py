"""The UI inserts text as HTML in exactly three places. Model-written chat text is not one of them (a chat message is
shown as escaped text with only its [^N] markers made clickable); an Excerpt summary, which is a note body, is.

This is a scan of the source, not a browser test: it fails when a new `{@html ...}` appears, so that someone checks
what it is given before it ships."""
import re

from tests.unit.docs.helpers import REPO

UI_SRC = REPO / "ui" / "src"

# Each is server-sanitized HTML or a fixed string. Chat message content must never be added to this list.
ALLOWED = {
    "webManifestLink",                          # the page's own <link rel="manifest">, built from constants
    "activeNode.html",                          # a note or source, rendered and sanitized by the server
    "activeChat.excerpt_summary_html",          # the Excerpt note's body, rendered and sanitized by the server
}


def _html_sinks():
    found = set()
    for path in UI_SRC.rglob("*.svelte"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith(("//", "/*", "*")):
                continue
            found.update(m.strip() for m in re.findall(r"\{@html\s+([^}]+)\}", line))
    return found


def test_the_ui_inserts_html_from_exactly_the_known_sources():
    assert _html_sinks() == ALLOWED


def test_a_chat_message_is_shown_through_the_segment_splitter_not_as_html():
    page = (UI_SRC / "routes" / "+page.svelte").read_text(encoding="utf-8")
    assert "renderContentSegments(" in page
    assert not re.search(r"\{@html[^}]*(content|message|msg)\b", page)


def test_the_segment_splitter_produces_only_text_and_marker_segments():
    page = (UI_SRC / "routes" / "+page.svelte").read_text(encoding="utf-8")
    body = page[page.index("function renderContentSegments"):]
    body = body[: body.index("\n  }\n") + 5]
    assert "FOOTNOTE_MARKER_RE" in body
    assert "segments.push({ text:" in body and "segments.push({ claimIndex:" in body
    assert "innerHTML" not in body and "@html" not in body
