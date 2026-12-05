"""Pinning, deleting and regenerating turns, and what a chat turn does with its Excerpt, against a real vault in a
temporary directory and a stand-in chat agent."""
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from prismarium.schema_gov import RichContent
from prismarium.server import app as app_module
from prismarium.services.vault import VaultService
from prismarium.storage.models.vault_models import ChatRole, TurnNode

client = TestClient(app_module.app, client=("127.0.0.1", 12345))


def _turn(role, text, **kw):
    return TurnNode(role=role, content=RichContent(value=text), **kw)


@pytest.fixture
def vault(tmp_path, monkeypatch):
    v = VaultService(vault_root=tmp_path / "vault")
    v.ensure_dirs()
    monkeypatch.setattr(app_module, "_vault", v)
    return v


@pytest.fixture
def agent(monkeypatch):
    a = MagicMock()
    a.model = "chat-model"
    a.context_usage.return_value = (0, 1000)
    a.excerpt_mode.return_value = "compressed"
    a.complete_once.return_value = "a short summary"
    monkeypatch.setattr(app_module, "_chat_agent", a)
    # Excerpt rewriting runs on a background thread; run it inline so the result can be checked.
    monkeypatch.setattr(
        app_module, "_regenerate_excerpt_async",
        lambda slug, indices: (
            app_module._excerpt_generation.__setitem__(slug, app_module._excerpt_generation.get(slug, 0) + 1),
            app_module._regenerate_excerpt_now(slug, indices, app_module._excerpt_generation[slug]),
        ),
    )
    return a


@pytest.fixture
def chat(vault):
    c = vault.create_chat("Talk")
    vault.append_messages(c.slug, [
        _turn(ChatRole.user, "q1"), _turn(ChatRole.assistant, "a1"),
        _turn(ChatRole.user, "q2"), _turn(ChatRole.assistant, "a2"),
    ])
    return c.slug


# ── the turn route and the Excerpt ───────────────────────────────────────────

def test_the_chats_excerpt_note_is_given_to_the_agent(vault, agent, chat):
    vault.save_excerpt(chat, "the gist", [])
    agent.respond.return_value = _turn(ChatRole.assistant, "ok")
    client.post("/chat", json={"message": "hi", "chat_slug": chat})
    notes = agent.respond.call_args.kwargs["excerpt_notes"]
    assert len(notes) == 1 and "the gist" in notes[0].body


def test_a_missing_excerpt_note_is_skipped_and_the_turn_still_works(vault, agent, chat, caplog):
    vault.save_excerpt(chat, "the gist", [])
    vault.delete_node(vault.get_chat(chat).excerpt_slug)
    agent.respond.return_value = _turn(ChatRole.assistant, "ok")
    r = client.post("/chat", json={"message": "hi", "chat_slug": chat})
    assert r.status_code == 200
    assert agent.respond.call_args.kwargs["excerpt_notes"] == []
    assert "no longer exists" in caplog.text


def test_the_turn_is_saved_with_the_agents_current_model(vault, agent, chat):
    agent.respond.return_value = _turn(ChatRole.assistant, "ok")
    client.post("/chat", json={"message": "hi", "chat_slug": chat})
    saved = vault.get_chat(chat)
    assert saved.model == "chat-model"
    assert [m.content.value for m in saved.messages][-2:] == ["hi", "ok"]


# ── pinning ──────────────────────────────────────────────────────────────────

def test_pinning_a_turn_records_it_and_writes_a_summary_excerpt(vault, agent, chat):
    r = client.post(f"/chats/{chat}/turns/1/pin", json={"pinned": True})
    assert r.status_code == 200 and r.json()["pinned_turns"] == [1]
    excerpt = vault.get_note(vault.get_chat(chat).excerpt_slug)
    assert "a short summary" in excerpt.body
    assert "a1" in excerpt.body


def test_unpinning_the_last_turn_says_nothing_is_pinned(vault, agent, chat):
    client.post(f"/chats/{chat}/turns/1/pin", json={"pinned": True})
    r = client.post(f"/chats/{chat}/turns/1/pin", json={"pinned": False})
    assert r.json()["pinned_turns"] == []
    assert "nothing pinned yet" in vault.get_note(vault.get_chat(chat).excerpt_slug).body


def test_a_verbatim_excerpt_has_no_summary_and_calls_no_model(vault, agent, chat):
    agent.excerpt_mode.return_value = "verbatim"
    client.post(f"/chats/{chat}/turns/1/pin", json={"pinned": True})
    agent.complete_once.assert_not_called()
    assert "a short summary" not in vault.get_note(vault.get_chat(chat).excerpt_slug).body


def test_a_summary_the_model_could_not_write_is_replaced_by_a_notice(vault, agent, chat):
    agent.complete_once.return_value = None
    client.post(f"/chats/{chat}/turns/1/pin", json={"pinned": True})
    assert "summary unavailable" in vault.get_note(vault.get_chat(chat).excerpt_slug).body


def test_the_summary_prompt_comes_from_the_users_file_when_there_is_one(vault, agent, chat, tmp_path, monkeypatch):
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    prompt = tmp_path / ".config" / "prismarium" / "excerpt_summary_prompt.md"
    prompt.parent.mkdir(parents=True)
    prompt.write_text("  Summarize in haiku.  ")
    client.post(f"/chats/{chat}/turns/1/pin", json={"pinned": True})
    assert agent.complete_once.call_args.args[0] == "Summarize in haiku."


@pytest.mark.parametrize("index", [-1, 4, 99])
def test_pinning_a_turn_that_does_not_exist_is_400(vault, agent, chat, index):
    assert client.post(f"/chats/{chat}/turns/{index}/pin", json={"pinned": True}).status_code == 400


def test_pinning_in_an_unknown_chat_is_404(vault, agent):
    assert client.post("/chats/nope/turns/0/pin", json={"pinned": True}).status_code == 404


# ── deleting a turn ──────────────────────────────────────────────────────────

def test_deleting_a_turn_removes_only_that_turn(vault, agent, chat):
    r = client.delete(f"/chats/{chat}/messages/0")
    assert r.status_code == 200
    assert [m["content"]["value"] for m in r.json()["messages"]] == ["a1", "q2", "a2"]


def test_deleting_a_turn_moves_the_pins_after_it_and_drops_the_one_on_it(vault, agent, chat):
    for i in (1, 3):
        client.post(f"/chats/{chat}/turns/{i}/pin", json={"pinned": True})
    r = client.delete(f"/chats/{chat}/messages/1")
    assert r.json()["pinned_turns"] == [2]


@pytest.mark.parametrize("index", [-1, 4])
def test_deleting_a_turn_that_does_not_exist_is_400(vault, agent, chat, index):
    assert client.delete(f"/chats/{chat}/messages/{index}").status_code == 400


def test_deleting_from_an_unknown_chat_is_404(vault, agent):
    assert client.delete("/chats/nope/messages/0").status_code == 404


# ── regenerating a turn ──────────────────────────────────────────────────────

def test_regenerating_replaces_the_answer_and_keeps_the_old_one_as_an_alternate(vault, agent, chat):
    agent.respond.return_value = _turn(ChatRole.assistant, "a1 again", model="chat-model")
    r = client.post(f"/chats/{chat}/turns/1/regenerate", json={})
    assert r.status_code == 200
    turn = r.json()["messages"][1]
    assert turn["content"]["value"] == "a1 again"
    assert [a["content"]["value"] for a in turn["alternates"]] == ["a1"]
    history, text = agent.respond.call_args.args[:2]
    assert text == "q1" and history == []


def test_regenerating_with_another_model_does_not_change_the_chats_own_model(vault, agent, chat, monkeypatch):
    other = MagicMock(model="other-model")
    other.respond.return_value = _turn(ChatRole.assistant, "other answer", model="other-model")
    built = []
    monkeypatch.setattr(app_module, "_build_chat_agent_for_model", lambda m: built.append(m) or other)
    before = vault.get_chat(chat).model
    r = client.post(f"/chats/{chat}/turns/3/regenerate", json={"model": "other-model"})
    assert built == ["other-model"]
    assert r.json()["messages"][3]["content"]["value"] == "other answer"
    assert vault.get_chat(chat).model == before
    agent.respond.assert_not_called()


@pytest.mark.parametrize("index,why", [(0, "assistant"), (2, "assistant"), (9, "invalid"), (-1, "invalid")])
def test_only_an_assistant_turn_that_exists_can_be_regenerated(vault, agent, chat, index, why):
    r = client.post(f"/chats/{chat}/turns/{index}/regenerate", json={})
    assert r.status_code == 400 and why in r.json()["detail"]


def test_a_turn_with_no_user_turn_before_it_cannot_be_regenerated(vault, agent):
    c = vault.create_chat("Odd")
    vault.append_messages(c.slug, [_turn(ChatRole.assistant, "first word")])
    r = client.post(f"/chats/{c.slug}/turns/0/regenerate", json={})
    assert r.status_code == 400 and "no preceding user message" in r.json()["detail"]


def test_regenerating_in_an_unknown_chat_is_404(vault, agent):
    assert client.post("/chats/nope/turns/1/regenerate", json={}).status_code == 404


def test_a_turn_whose_previous_turn_is_not_the_users_cannot_be_regenerated(vault, agent):
    c = vault.create_chat("Two answers")
    vault.append_messages(c.slug, [_turn(ChatRole.assistant, "one"), _turn(ChatRole.assistant, "two")])
    r = client.post(f"/chats/{c.slug}/turns/1/regenerate", json={})
    assert r.status_code == 400 and "no preceding user message" in r.json()["detail"]
    agent.respond.assert_not_called()


# ── uploading a PDF to a chat ────────────────────────────────────────────────

def test_a_pdf_upload_is_stored_under_the_chats_attachments_folder_and_returned_as_an_asset(vault, agent, chat):
    r = client.post(f"/chats/{chat}/attachments/upload", files={"file": ("paper.bin", b"%PDF-1.4 content", "application/octet-stream")})
    assert r.status_code == 201
    attachment = r.json()["attachment"]
    assert attachment["kind"] == "pdf"
    stored = vault.root / attachment["asset_path"]
    assert stored.parent.name == f"{chat}-attachments" and stored.suffix == ".pdf"
    assert stored.read_bytes() == b"%PDF-1.4 content"
