"""The folder, tree, asset and node routes, and the rules the vault applies to files, against a real vault in a
temporary directory (docs/dev/specs/vault-and-nodes.md)."""
import pytest
from fastapi.testclient import TestClient

from prismarium.server import app as app_module
from prismarium.services.vault import VaultService
from prismarium.storage.models.vault_models import NodeType

client = TestClient(app_module.app, client=("127.0.0.1", 12345))


@pytest.fixture
def vault(tmp_path, monkeypatch):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    monkeypatch.setattr(app_module, "_vault", v)
    monkeypatch.setattr(app_module, "_indexer", __import__("unittest.mock").mock.MagicMock())
    return v


# ── layout and identity ──────────────────────────────────────────────────────

def test_a_markdown_file_typed_chat_or_stream_is_not_listed_as_a_note(vault):
    (vault.root / "notes" / "fake-chat.md").write_text("---\ntype: chat\ntitle: Fake\n---\nbody")
    (vault.root / "notes" / "fake-stream.md").write_text("---\ntype: stream\ntitle: Fake\n---\nbody")
    vault.create_note("Real")
    listing = vault.list_nodes()
    assert [n.slug for n in listing.notes] == ["real"] and listing.chats == [] and listing.streams == []


def test_a_missing_or_unknown_type_is_a_note(vault):
    (vault.root / "notes" / "untyped.md").write_text("no front matter at all")
    (vault.root / "notes" / "odd.md").write_text("---\ntype: spaceship\n---\nbody")
    assert sorted(n.slug for n in vault.list_nodes().notes) == ["odd", "untyped"]


def test_new_nodes_are_created_in_the_default_folders(vault):
    note = vault.create_note("A note")
    source = vault.create_source_from_citekey("k2024", "S", "b", zotero_key="K", authors=[], tags=[])
    chat = vault.create_chat("A chat")
    stream = vault.create_stream("A stream", "query")
    root = vault.root
    assert note.path.parent == root / "notes" and source.path.parent == root / "Zotero Imported"
    assert chat.path.parent == root / "chats" and stream.path.parent == root / "streams"


def test_a_bare_slug_finds_the_first_of_two_files_with_the_same_name_and_the_compound_slug_finds_either(vault):
    for folder in ("alpha", "beta"):
        (vault.root / folder).mkdir()
        (vault.root / folder / "twin.md").write_text(f"---\ntype: note\ntitle: Twin in {folder}\n---\nbody {folder}")
    bare = vault.get_note("twin")
    assert bare.path.parent.name in ("alpha", "beta")
    assert vault.get_note("alpha--twin").title == "Twin in alpha"
    assert vault.get_note("beta--twin").title == "Twin in beta"


@pytest.mark.parametrize("folder", [".git", ".svn", "__pycache__", "node_modules", ".venv", "venv", "dist", "build", ".hidden"])
def test_files_in_version_control_build_and_hidden_folders_are_never_found(vault, folder):
    (vault.root / folder).mkdir()
    (vault.root / folder / "buried.md").write_text("---\ntype: note\n---\nbody")
    assert [p.name for p in vault.iter_files()] == []
    with pytest.raises(FileNotFoundError):
        vault.get_note("buried")


@pytest.mark.parametrize("path", [".git/x.md", ".hidden/x.md", "node_modules/pkg/x.md"])
def test_nothing_can_be_written_into_a_reserved_or_hidden_folder(vault, path):
    with pytest.raises(ValueError):
        vault.write_by_path(path, "x")


# ── saving ───────────────────────────────────────────────────────────────────

def test_saving_a_note_keeps_the_old_text_when_the_write_fails(vault, monkeypatch):
    from pathlib import Path

    note = vault.create_note("Safe", "original body")
    real_write = Path.write_text

    def failing(self, data, *a, **k):
        if self.name.endswith(".save.tmp"):
            real_write(self, data[:5], *a, **k)        # a partial write, as a full disk would leave
            raise OSError("disk full")
        return real_write(self, data, *a, **k)

    monkeypatch.setattr(Path, "write_text", failing)
    with pytest.raises(OSError):
        vault.save_note("safe", "new body")
    monkeypatch.undo()
    assert "original body" in note.path.read_text()
    assert [p.name for p in note.path.parent.iterdir()] == ["safe.md"]          # no temporary file left behind


# ── renaming and deleting ────────────────────────────────────────────────────

def test_renaming_a_note_points_links_to_it_at_the_new_name(vault):
    vault.create_note("Old Name", "target")
    linker = vault.create_note("Linker", "see [[old-name]]")
    client.post("/nodes/old-name/rename", json={"title": "New Name"})
    assert "[[new-name]]" in linker.path.read_text() and "old-name" not in linker.path.read_text()
    from prismarium.services.renderer import render
    _, broken, _ = render(vault.get_note("linker").body, vault)
    assert broken == []


def test_deleting_a_node_that_does_not_exist_is_404(vault):
    assert client.delete("/nodes/ghost").status_code == 404


def test_renaming_or_moving_a_node_that_does_not_exist_is_404(vault):
    assert client.post("/nodes/ghost/rename", json={"title": "x"}).status_code == 404
    assert client.post("/nodes/ghost/move", json={"dest_dir": "notes"}).status_code == 404


def test_renaming_onto_an_existing_name_is_409(vault):
    vault.create_note("One")
    vault.create_note("Two")
    assert client.post("/nodes/one/rename", json={"title": "Two"}).status_code == 409


# ── folders, the tree and assets ─────────────────────────────────────────────

def test_creating_a_folder_makes_it_inside_the_vault(vault):
    assert client.post("/dirs", json={"path": "projects/ideas"}).json() == {"ok": True}
    assert (vault.root / "projects" / "ideas").is_dir()


@pytest.mark.parametrize("path", ["../outside", "/etc/x", ".git/sub", ".hidden/sub"])
def test_creating_a_folder_outside_the_vault_or_in_a_reserved_place_is_400(vault, path):
    assert client.post("/dirs", json={"path": path}).status_code == 400


def test_the_tree_lists_folders_and_files_and_leaves_out_chats_streams_and_hidden_folders(vault):
    vault.create_note("A note")
    (vault.root / "projects").mkdir()
    (vault.root / "projects" / "deep.md").write_text("---\ntype: note\ntitle: Deep\n---\nb")
    (vault.root / ".hidden").mkdir()
    (vault.root / ".hidden" / "h.md").write_text("h")
    vault.create_chat("A chat")
    vault.create_stream("A stream", "q")
    tree = client.get("/tree").json()
    names = {n["name"] for n in tree}
    assert {"notes", "projects"} <= names
    assert not names & {".hidden", "chats", "streams"}
    projects = next(n for n in tree if n["name"] == "projects")
    assert projects["kind"] == "dir" and projects["children"][0]["slug"] == "deep"


def test_a_folder_just_created_appears_in_the_tree_before_it_holds_anything(vault):
    client.post("/dirs", json={"path": "brand-new"})
    node = next(n for n in client.get("/tree").json() if n["name"] == "brand-new")
    assert node["kind"] == "dir" and node["children"] == []


def test_a_nested_empty_folder_appears_under_its_parent(vault):
    client.post("/dirs", json={"path": "outer/inner"})
    outer = next(n for n in client.get("/tree").json() if n["name"] == "outer")
    assert [c["name"] for c in outer["children"]] == ["inner"]


def test_a_folder_holding_only_files_the_tree_does_not_list_still_appears(vault):
    (vault.root / "attachments").mkdir()
    (vault.root / "attachments" / "scan.pdf").write_bytes(b"%PDF")
    assert "attachments" in {n["name"] for n in client.get("/tree").json()}


def test_assets_of_an_allowed_type_are_served(vault):
    (vault.root / "images").mkdir()
    (vault.root / "images" / "pic.png").write_bytes(b"\x89PNG data")
    r = client.get("/vault/assets/images/pic.png")
    assert r.status_code == 200 and r.content == b"\x89PNG data"


def test_an_asset_of_another_type_is_403_and_a_missing_one_is_404(vault):
    (vault.root / "notes" / "secret.md").write_text("private")
    assert client.get("/vault/assets/notes/secret.md").status_code == 403
    assert client.get("/vault/assets/images/none.png").status_code == 404


@pytest.mark.parametrize("path", ["%2e%2e/escape.png", "images/%2e%2e/%2e%2e/escape.png", ".git/x.png", ".vault-files/x.png"])
def test_an_asset_path_that_leaves_the_vault_or_enters_a_reserved_folder_is_403(vault, path):
    assert client.get(f"/vault/assets/{path}").status_code == 403


def test_moving_a_node_onto_an_existing_file_is_409_and_nothing_moves(vault):
    vault.create_note("Mover")
    (vault.root / "dest").mkdir()
    (vault.root / "dest" / "mover.md").write_text("---\ntype: note\n---\nalready here")
    assert client.post("/nodes/notes--mover/move", json={"dest_dir": "dest"}).status_code == 409
    assert (vault.root / "notes" / "mover.md").exists()
