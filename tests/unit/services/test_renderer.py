"""Unit tests for services/renderer.py's markdown -> HTML pipeline --
wikilink/citation/transclusion resolution, and (2026-08-04) that its output
is routed through html_sanitize.sanitize_html before ever reaching a
caller's {@html}."""
import pytest

from prismarium.services.renderer import render
from prismarium.services.vault import VaultService


@pytest.fixture
def vault(tmp_path):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    return v


def test_render_basic_markdown_to_html(vault):
    html, broken_links, broken_citations = render("# Title\n\nSome **bold** text.", vault)
    assert "<h1" in html
    assert "<strong>bold</strong>" in html
    assert broken_links == []
    assert broken_citations == []


def test_render_tables_and_fenced_code(vault):
    html, _, _ = render("| a | b |\n|---|---|\n| 1 | 2 |\n\n```python\nx = 1\n```", vault)
    assert "<table>" in html
    assert "<code" in html


def test_render_resolves_existing_wikilink(vault):
    vault.create_note(title="Other Note", body="content")
    html, broken_links, _ = render("See [[other-note]] for details.", vault)
    assert 'class="wikilink"' in html
    assert 'href="#note:other-note"' in html
    assert broken_links == []


def test_render_reports_broken_wikilink(vault):
    html, broken_links, _ = render("See [[does-not-exist]] for details.", vault)
    assert broken_links == ["does-not-exist"]
    assert "broken-wikilink" in html


def test_render_resolves_a_vault_uri_wikilink(vault):
    # ADR-021's copy/paste interchange form -- what "Copy slug" now
    # produces -- must itself work as a pasted-back [[wiki-link]].
    sources_dir = vault.root / "sources"
    sources_dir.mkdir(parents=True, exist_ok=True)
    (sources_dir / "paper.md").write_text("---\ntype: source\n---\nBody.", encoding="utf-8")
    html, broken_links, _ = render("See [[vault:/sources/paper]] for details.", vault)
    assert broken_links == []
    assert 'href="#note:sources--paper"' in html
    # The visible label keeps the vault: form the author actually typed.
    assert ">vault:/sources/paper<" in html


def test_render_strips_a_script_tag_embedded_in_note_body(vault):
    # Python-Markdown passes raw inline HTML through untouched by design --
    # this is exactly what html_sanitize.sanitize_html exists to catch
    # before the result ever reaches {@html} in the UI.
    html, _, _ = render("Some text.\n\n<script>alert(1)</script>\n\nMore text.", vault)
    assert "<script" not in html
    assert "alert(1)" not in html


def test_render_strips_event_handler_attribute_embedded_in_note_body(vault):
    html, _, _ = render('<img src="x" onerror="alert(1)">', vault)
    assert "onerror" not in html


# ── wikilinks with a section ─────────────────────────────────────────────────

def test_a_wikilink_with_a_section_links_to_that_section(vault):
    vault.create_note(title="Target", body="## Part One\ntext")
    html, broken, _ = render("[[target#Part One]]", vault)
    assert 'href="#note:target#Part One"' in html and ">target</a>" in html
    assert broken == []


# ── transclusions ────────────────────────────────────────────────────────────

def test_a_transclusion_inlines_the_target_body_in_a_marked_div(vault):
    vault.create_note(title="Source Note", body="The transcluded sentence.")
    html, broken, _ = render("Before.\n\n![[source-note]]\n\nAfter.", vault)
    assert 'class="transclusion"' in html and 'data-slug="source-note"' in html
    assert "The transcluded sentence." in html and "Before." in html and "After." in html
    assert broken == []


def test_a_transclusion_with_a_section_inlines_only_that_section_up_to_the_next_heading_of_the_same_level(vault):
    vault.create_note(title="Doc", body="# Top\nintro\n## Alpha\nalpha body\n### Deeper\ndeeper body\n## Beta\nbeta body\n")
    html, _, _ = render("![[doc#alpha]]", vault)
    assert "alpha body" in html and "deeper body" in html     # a deeper heading stays inside the section
    assert "beta body" not in html and "intro" not in html


def test_a_transclusion_of_a_missing_section_falls_back_to_the_whole_note(vault):
    vault.create_note(title="Doc", body="## Alpha\nalpha body\n")
    html, _, _ = render("![[doc#nonexistent]]", vault)
    assert "alpha body" in html


def test_a_transclusion_of_a_missing_note_is_marked_and_reported(vault):
    html, broken, _ = render("![[ghost]]", vault)
    assert 'class="broken-transclusion"' in html and "ghost" in html
    assert broken == ["ghost"]


def test_transclusions_inside_transclusions_are_resolved(vault):
    vault.create_note(title="Inner", body="innermost text")
    vault.create_note(title="Outer", body="outer text ![[inner]]")
    html, _, _ = render("![[outer]]", vault)
    assert "outer text" in html and "innermost text" in html


def test_transclusion_stops_at_depth_five_so_a_loop_cannot_run_forever(vault):
    vault.create_note(title="Loop", body="again ![[loop]]")
    html, _, _ = render("![[loop]]", vault)
    assert html.count('class="transclusion"') == 5


# ── citations ────────────────────────────────────────────────────────────────

def test_the_citation_resolver_links_a_known_citekey_to_its_source():
    from prismarium.services.renderer import _resolve_citations

    body, broken = _resolve_citations("As shown [[@smith2024]].", {"smith2024": "smith-2024-paper"})
    assert 'class="citation"' in body and 'href="#source:smith-2024-paper"' in body and 'data-citekey="smith2024"' in body
    assert broken == []


def test_the_citation_resolver_marks_and_reports_an_unknown_citekey():
    from prismarium.services.renderer import _resolve_citations

    body, broken = _resolve_citations("See [[@nobody1999]].", {})
    assert 'class="broken-citation"' in body and broken == ["nobody1999"]


def test_the_citation_index_maps_each_front_matter_citekey_to_its_files_name(vault):
    from prismarium.services.renderer import _build_citekey_index

    vault.create_source_from_citekey("smith2024", "A Paper", "body", zotero_key="K", authors=["J Smith"], tags=[])
    vault.create_note(title="No key", body="x")
    assert _build_citekey_index(vault) == {"smith2024": "smith2024"}


def test_a_citation_in_a_note_is_rendered_as_a_citation_that_links_to_its_source(vault):
    vault.create_source_from_citekey("smith2024", "A Paper", "body", zotero_key="K", authors=["J Smith"], tags=[])
    html, broken_links, broken_citations = render("As shown [[@smith2024]].", vault)
    assert 'class="citation"' in html and 'href="#source:smith2024"' in html and 'data-citekey="smith2024"' in html
    assert "wikilink" not in html and broken_links == [] and broken_citations == []


def test_an_unknown_citation_is_reported_once_and_only_as_a_citation(vault):
    html, broken_links, broken_citations = render("See [[@nobody1999]].", vault)
    assert 'class="broken-citation"' in html and "broken-wikilink" not in html
    assert broken_links == [] and broken_citations == ["nobody1999"]


def test_citations_wikilinks_and_transclusions_in_one_note_each_get_their_own_treatment(vault):
    vault.create_source_from_citekey("smith2024", "A Paper", "body", zotero_key="K", authors=["J Smith"], tags=[])
    vault.create_note(title="Other", body="other body")
    html, broken_links, broken_citations = render("[[@smith2024]] [[other]] [[missing]]", vault)
    assert 'class="citation"' in html and 'class="wikilink"' in html and 'href="#note:other"' in html
    assert broken_links == ["missing"] and broken_citations == []


# ── links ────────────────────────────────────────────────────────────────────

def test_every_link_opens_without_giving_the_page_to_the_target(vault):
    html, _, _ = render("[out](https://example.org/page) and <a href='https://example.org/x'>raw</a>", vault)
    assert html.count('rel="noopener noreferrer"') == 2
