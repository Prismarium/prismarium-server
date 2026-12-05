"""Unit tests for prismarium.server.search_routes — built in isolation (a bare
FastAPI app wrapping just build_search_router + a tmp_path VaultService),
not the full prismarium.server.app singleton, same approach as
test_sync_routes.py/test_notes_routes.py. Previously /search and
/search/deep had zero dedicated test coverage anywhere.
"""
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prismarium.server.search_routes import build_search_router
from prismarium.services.vault import VaultService


@pytest.fixture
def vault(tmp_path: Path) -> VaultService:
    v = VaultService(tmp_path)
    v.ensure_dirs()
    return v


@pytest.fixture
def indexer() -> MagicMock:
    return MagicMock()


@pytest.fixture
def chroma() -> MagicMock:
    return MagicMock()


@pytest.fixture
def client(vault, indexer, chroma) -> TestClient:
    app = FastAPI()
    app.include_router(build_search_router(
        get_vault=lambda: vault,
        get_indexer=lambda: indexer,
        get_chroma=lambda: chroma,
    ))
    return TestClient(app)


class TestTextSearch:
    def test_no_results_for_empty_vault(self, client):
        r = client.get("/search", params={"q": "deep learning"})
        assert r.status_code == 200
        assert r.json() == []

    def test_finds_note_by_body_content(self, client, vault):
        vault.create_note("My Note", "this note is about deep learning architectures")
        r = client.get("/search", params={"q": "deep learning"})
        assert r.status_code == 200
        slugs = [item["slug"] for item in r.json()]
        assert "my-note" in slugs

    def test_title_match_scores_higher_than_body_only_match(self, client, vault):
        vault.create_note("Deep Learning Basics", "an unrelated body")
        vault.create_note("Other Note", "mentions deep learning once in passing")
        r = client.get("/search", params={"q": "deep learning"})
        results = r.json()
        assert results[0]["slug"] == "deep-learning-basics"

    def test_requires_nonempty_q(self, client):
        r = client.get("/search", params={"q": ""})
        assert r.status_code == 422

    def test_no_results_when_no_terms_match(self, client, vault):
        vault.create_note("My Note", "some content")
        r = client.get("/search", params={"q": "xyzzy-nonexistent-term"})
        assert r.json() == []


class TestDeepSearch:
    def test_uses_ollama_results_when_available(self, client, vault, indexer, chroma):
        vault.create_note("AI Paper", "body about neural networks")
        from prismarium.storage.models.search_models import DeepSearchCandidate
        indexer.ollama_deep_search.return_value = [
            DeepSearchCandidate(source_file="ai-paper.md", score=0.9, reason="relevant")
        ]

        r = client.get("/search/deep", params={"q": "neural networks"})
        assert r.status_code == 200
        data = r.json()
        assert len(data) == 1
        assert data[0]["slug"] == "ai-paper"
        assert data[0]["reason"] == "relevant"
        indexer.ollama_deep_search.assert_called_once_with("neural networks", top_k=15, chroma=chroma)

    def test_falls_back_to_graph_ranked_nodes_when_ollama_empty(self, client, vault, indexer):
        vault.create_note("Graph Paper", "body content")
        indexer.ollama_deep_search.return_value = []
        node = MagicMock(source_file="graph-paper.md", score=0.5, label="graph match")
        indexer.ranked_nodes.return_value = [node]

        r = client.get("/search/deep", params={"q": "graph content"})
        assert r.status_code == 200
        slugs = [item["slug"] for item in r.json()]
        assert "graph-paper" in slugs

    def test_falls_back_to_text_search_when_graph_not_built(self, client, vault, indexer):
        vault.create_note("Text Only", "plain text search fallback content")
        indexer.ollama_deep_search.return_value = []
        indexer.ranked_nodes.return_value = []

        r = client.get("/search/deep", params={"q": "plain text fallback"})
        assert r.status_code == 200
        slugs = [item["slug"] for item in r.json()]
        assert "text-only" in slugs

    def test_requires_nonempty_q(self, client):
        r = client.get("/search/deep", params={"q": ""})
        assert r.status_code == 422


class TestKeywordSearchContract:
    def test_returns_at_most_30_results_best_first(self, client, vault):
        for i in range(40):
            vault.create_note(f"Note {i:02d}", "contains the needle word")
        results = client.get("/search", params={"q": "needle"}).json()
        assert len(results) == 30
        assert [r["score"] for r in results] == sorted((r["score"] for r in results), reverse=True)

    def test_only_markdown_files_are_searched(self, client, vault):
        vault.create_note("Real Note", "ordinary text")
        (vault.root / "notes" / "scratch.txt").write_text("secret needle in a text file")
        (vault.root / "notes" / "page.html").write_text("<p>needle in html</p>")
        assert client.get("/search", params={"q": "needle"}).json() == []

    def test_hidden_directories_are_skipped(self, client, vault):
        hidden = vault.root / ".vault-files"
        hidden.mkdir(exist_ok=True)
        (hidden / "index.md").write_text("needle in an index file")
        assert client.get("/search", params={"q": "needle"}).json() == []

    def test_the_excerpt_is_the_first_line_with_a_term_cut_to_200_characters(self, client, vault):
        vault.create_note("Long Line", "unrelated first line\n" + "needle " + "x" * 400 + "\nneedle again")
        result = client.get("/search", params={"q": "needle"}).json()[0]
        assert result["excerpt"].startswith("needle xxx") and len(result["excerpt"]) == 200

    def test_the_text_searched_includes_the_front_matter_so_a_title_line_can_be_the_excerpt(self, client, vault):
        vault.create_note("Needle Title", "nothing relevant in the body")
        assert client.get("/search", params={"q": "needle"}).json()[0]["excerpt"] == "title: Needle Title"

    def test_the_title_is_the_nodes_title_and_the_file_name_when_it_cannot_be_read(self, client, vault):
        vault.create_note("A Fine Title", "needle")
        (vault.root / "notes" / "broken.md").write_text("---\ntype: [unclosed\n---\nneedle")
        by_slug = {r["slug"]: r["title"] for r in client.get("/search", params={"q": "needle"}).json()}
        assert by_slug["a-fine-title"] == "A Fine Title" and by_slug["broken"] == "broken"

    def test_a_file_is_reread_only_when_it_changed_and_deleted_files_disappear(self, client, vault):
        note = vault.create_note("Mutable", "first version has needle")
        assert len(client.get("/search", params={"q": "needle"}).json()) == 1
        note.path.write_text("---\ntype: note\ntitle: Mutable\n---\nsecond version has nothing")
        import os
        os.utime(note.path, (note.path.stat().st_atime, note.path.stat().st_mtime + 5))
        assert client.get("/search", params={"q": "needle"}).json() == []
        note.path.unlink()
        assert client.get("/search", params={"q": "second"}).json() == []

    def test_scores_are_a_point_per_term_four_for_a_term_in_the_title_three_when_every_term_matches_and_half_a_point_per_shared_stem(self, client, vault):
        # "quuxterm" and "absentword" are their own stems, so the stem bonus is exactly 0.5 for each of them found.
        vault.create_note("Other", "quuxterm")                       # 1 term + 0 title + 0 (not all terms) + 0.5 stem
        vault.create_note("Quuxterm", "nothing")                     # 1 + 4 (term in the title) + 0 + 0.5
        vault.create_note("Both", "quuxterm absentword")             # 2 + 0 + 3 (all terms) + 1.0
        vault.create_note("Both Title Quuxterm Absentword", "x")     # 2 + 8 + 3 + 1.0
        scores = {r["slug"]: r["score"] for r in client.get("/search", params={"q": "quuxterm absentword"}).json()}
        assert scores == {
            "other": pytest.approx(1.5), "quuxterm": pytest.approx(5.5), "both": pytest.approx(6.0),
            "both-title-quuxterm-absentword": pytest.approx(14.0),
        }

    def test_an_unchanged_file_is_not_read_again_by_the_next_search(self, client, vault, monkeypatch):
        vault.create_note("Cached", "needle")
        client.get("/search", params={"q": "needle"})
        reads = []
        original = Path.read_text
        monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: reads.append(self.name) or original(self, *a, **k))
        client.get("/search", params={"q": "needle"})
        assert [n for n in reads if n == "cached.md"] == []

    def test_quotes_around_a_term_are_ignored(self, client, vault):
        vault.create_note("Quoted", "needle")
        assert [r["slug"] for r in client.get("/search", params={"q": '"needle"'}).json()] == ["quoted"]


class TestDeepSearchContract:
    def test_each_file_appears_once_with_the_better_of_its_scores_and_the_best_15_are_kept(self, client, vault, indexer, chroma):
        from prismarium.storage.models.search_models import DeepSearchCandidate
        for i in range(20):
            vault.create_note(f"Doc {i:02d}", "body")
        indexer.ollama_deep_search.return_value = [
            DeepSearchCandidate(source_file=f"notes/doc-{i:02d}.md", score=1 - i / 100, reason="") for i in range(15)
        ]
        results = client.get("/search/deep", params={"q": "body"}).json()
        assert len(results) == 15 and len({r["slug"] for r in results}) == 15

    def test_a_stem_shared_with_the_query_raises_the_score_by_five_hundredths_each(self, client, vault, indexer):
        from prismarium.storage.models.search_models import DeepSearchCandidate
        vault.create_note("Training Networks", "unrelated")
        vault.create_note("Gardening Tips", "unrelated")
        indexer.ollama_deep_search.return_value = [
            DeepSearchCandidate(source_file="notes/training-networks.md", score=0.5, reason=""),
            DeepSearchCandidate(source_file="notes/gardening-tips.md", score=0.5, reason=""),
        ]
        by_slug = {r["slug"]: r["score"] for r in client.get("/search/deep", params={"q": "neural networks training"}).json()}
        assert by_slug["gardening-tips"] == pytest.approx(0.5)
        assert by_slug["training-networks"] == pytest.approx(0.5 + 2 * 0.05)

    def test_two_candidates_for_the_same_file_give_one_result(self, client, vault, indexer):
        from prismarium.storage.models.search_models import DeepSearchCandidate
        vault.create_note("Once", "body")
        indexer.ollama_deep_search.return_value = [
            DeepSearchCandidate(source_file="notes/once.md", score=0.9, reason="a"),
            DeepSearchCandidate(source_file="elsewhere/once.md", score=0.8, reason="b"),
        ]
        assert [r["slug"] for r in client.get("/search/deep", params={"q": "q"}).json()] == ["once"]

    def test_the_title_falls_back_to_the_slug_and_the_excerpt_is_the_first_200_characters_of_the_body(self, client, vault, indexer):
        from prismarium.storage.models.search_models import DeepSearchCandidate
        vault.create_note("Has Body", "line one\nline two " + "y" * 300)
        indexer.ollama_deep_search.return_value = [
            DeepSearchCandidate(source_file="notes/has-body.md", score=0.9, reason=""),
            DeepSearchCandidate(source_file="notes/not-a-node.md", score=0.8, reason=""),
        ]
        by_slug = {r["slug"]: r for r in client.get("/search/deep", params={"q": "q"}).json()}
        assert by_slug["not-a-node"]["title"] == "not-a-node" and by_slug["not-a-node"]["excerpt"] == ""
        assert by_slug["has-body"]["excerpt"].startswith("line one line two yyy") and len(by_slug["has-body"]["excerpt"]) == 200

    def test_the_graph_fallback_adds_up_to_ten_keyword_results_at_30_percent(self, client, vault, indexer):
        for i in range(30):
            vault.create_note(f"Pad {i:02d}", "common marker text")
        vault.create_note("Graph Hit", "x")
        indexer.ollama_deep_search.return_value = []
        indexer.ranked_nodes.return_value = [MagicMock(source_file="notes/graph-hit.md", score=100.0, label="graph")]
        results = client.get("/search/deep", params={"q": "common marker"}).json()
        assert results[0]["slug"] == "graph-hit" and len(results) == 11      # the graph's one node and ten keyword results
        keyword = client.get("/search", params={"q": "common marker"}).json()[0]
        padded = next(r for r in results if r["slug"] == keyword["slug"])
        assert padded["score"] == pytest.approx(keyword["score"] * 0.3)

    def test_with_nothing_from_the_graph_the_answer_is_keyword_search_alone_cut_to_20(self, client, vault, indexer):
        for i in range(30):
            vault.create_note(f"Pad {i:02d}", "common marker text")
        indexer.ollama_deep_search.return_value = []
        indexer.ranked_nodes.return_value = []
        assert len(client.get("/search/deep", params={"q": "common marker"}).json()) == 20
