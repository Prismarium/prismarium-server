"""Renaming a node keeps the links that point at it working."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prismarium.server import app as app_module
from prismarium.services.renderer import render
from prismarium.services.vault import VaultService
from prismarium.storage.models.vault_models import VaultRef


@pytest.fixture
def vault(tmp_path):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    return v


def _note(vault, title, body):
    return vault.create_note(title=title, body=body)


def _body(vault, slug):
    return vault.get_note(slug).body


def test_a_link_to_the_renamed_note_is_pointed_at_the_new_name(vault):
    target = _note(vault, "Old Name", "text")
    linker = _note(vault, "Linker", "See [[old-name]] now.")
    new_slug, *_ = vault.rename_node(target.slug, "New Name")
    changed = vault.rewrite_links_to(target.slug, new_slug)
    assert changed == [str(linker.path.relative_to(vault.root))]
    assert f"[[{new_slug}]]" in _body(vault, linker.slug) and "old-name" not in _body(vault, linker.slug)


def test_a_rendered_link_resolves_after_the_rename(vault):
    target = _note(vault, "Old Name", "text")
    linker = _note(vault, "Linker", "See [[old-name]].")
    new_slug, *_ = vault.rename_node(target.slug, "New Name")
    vault.rewrite_links_to(target.slug, new_slug)
    html, broken, _ = render(_body(vault, linker.slug), vault)
    assert broken == [] and f'href="#note:{new_slug}"' in html


def test_without_the_rewrite_the_link_would_be_broken(vault):
    target = _note(vault, "Old Name", "text")
    linker = _note(vault, "Linker", "See [[old-name]].")
    vault.rename_node(target.slug, "New Name")
    _, broken, _ = render(_body(vault, linker.slug), vault)
    assert broken == ["old-name"]


@pytest.mark.parametrize("written, expected", [
    ("[[old-name#Intro]]", "[[{new}#Intro]]"),
    ("![[old-name]]", "![[{new}]]"),
    ("![[old-name#Intro]]", "![[{new}#Intro]]"),
    ("[[ old-name ]]", "[[{new}]]"),
])
def test_sections_transclusions_and_padding_are_handled(vault, written, expected):
    target = _note(vault, "Old Name", "# Intro\ntext")
    linker = _note(vault, "Linker", f"x {written} y")
    new_slug, *_ = vault.rename_node(target.slug, "New Name")
    vault.rewrite_links_to(target.slug, new_slug)
    assert _body(vault, linker.slug) == "x " + expected.format(new=new_slug) + " y"


def test_links_to_other_notes_and_citations_are_left_alone(vault):
    target = _note(vault, "Old Name", "text")
    other = _note(vault, "Other", "o")
    linker = _note(vault, "Linker", "[[other]] [[@smith2024]] [[old-name]] [[old-name-extended]] [not a link](old-name)")
    new_slug, *_ = vault.rename_node(target.slug, "New Name")
    vault.rewrite_links_to(target.slug, new_slug)
    body = _body(vault, linker.slug)
    assert "[[other]] [[@smith2024]]" in body and "[[old-name-extended]]" in body and "(old-name)" in body
    assert f"[[{new_slug}]]" in body


def test_every_file_with_a_link_is_rewritten_and_the_others_are_not_touched(vault):
    target = _note(vault, "Old Name", "text")
    a = _note(vault, "A", "[[old-name]]")
    b = _note(vault, "B", "![[old-name]]")
    c = _note(vault, "C", "no links")
    before = c.path.stat().st_mtime_ns
    new_slug, *_ = vault.rename_node(target.slug, "New Name")
    changed = vault.rewrite_links_to(target.slug, new_slug)
    assert sorted(changed) == sorted(str(p.path.relative_to(vault.root)) for p in (a, b))
    assert c.path.stat().st_mtime_ns == before


def test_a_note_in_a_folder_keeps_its_folder_in_each_form_of_link(vault):
    vault.create_dir("deep/er")
    target = _note(vault, "Old Name", "text")
    moved_slug, *_ = vault.move_node(target.slug, "deep/er")
    compound = "deep--er--old-name"
    assert VaultRef.parse(compound).uri == "vault:/deep/er/old-name"
    linker = _note(vault, "Linker", f"[[{compound}]] [[vault:/deep/er/old-name]]")
    new_slug, *_ = vault.rename_node(compound, "New Name")
    vault.rewrite_links_to(compound, new_slug)
    body = _body(vault, linker.slug)
    assert f"[[deep--er--{new_slug}]]" in body and f"[[vault:/deep/er/{new_slug}]]" in body


def test_a_source_is_found_by_its_links_in_a_chat_less_vault_too(vault):
    source = vault.create_source_from_citekey("smith2024", "A Paper", "b", zotero_key="K", authors=["J Smith"], tags=[])
    linker = _note(vault, "Linker", f"[[{source.slug}]]")
    new_slug, *_ = vault.rename_node(source.slug, "Renamed Paper")
    vault.rewrite_links_to(source.slug, new_slug)
    assert f"[[{new_slug}]]" in _body(vault, linker.slug)


def test_the_rename_route_rewrites_links_and_tells_connected_clients_about_each_file(vault, monkeypatch):
    monkeypatch.setattr(app_module, "_vault", vault)
    monkeypatch.setattr(app_module, "_indexer", type("I", (), {"mark_stale": lambda self: None})())
    sent = []
    monkeypatch.setattr(app_module, "broadcast", lambda event, *a, **k: sent.append(event))
    target = _note(vault, "Old Name", "text")
    linker = _note(vault, "Linker", "See [[old-name]].")
    client = TestClient(app_module.app, client=("127.0.0.1", 1))
    r = client.post(f"/nodes/{target.slug}/rename", json={"title": "New Name"})
    assert r.status_code == 200
    new_slug = r.json()["slug"]
    assert f"[[{new_slug}]]" in _body(vault, linker.slug)
    rel = str(linker.path.relative_to(vault.root))
    assert {"type": "vault_change", "action": "save", "path": rel} in sent
    html = client.post("/render", json={"markdown": _body(vault, linker.slug)}).json()["html"]
    assert "broken-wikilink" not in html


def test_renaming_a_chat_rewrites_nothing(vault, monkeypatch):
    monkeypatch.setattr(app_module, "_vault", vault)
    monkeypatch.setattr(app_module, "_indexer", type("I", (), {"mark_stale": lambda self: None})())
    chat = vault.create_chat("A chat")
    linker = _note(vault, "Linker", "text only")
    before = linker.path.read_text()
    client = TestClient(app_module.app, client=("127.0.0.1", 1))
    assert client.post(f"/nodes/{chat.slug}/rename", json={"title": "Renamed"}).status_code == 200
    assert linker.path.read_text() == before
