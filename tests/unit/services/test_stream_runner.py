"""Unit tests for prismarium.services.stream_runner.run_stream -- the actual
stream-execution entrypoint (search -> dedup -> relevance -> save to
Zotero). Previously had zero direct tests despite being the function that
wires together everything else in this module.

Uses a real tmp_path-backed VaultService (same convention as
test_vault_streams.py -- no mocks for the vault itself), and mocks only the
external collaborators: SearchAgent, AnalysisAgent, ConfigLoader, and
ZoteroClient (a MagicMock, since the real one makes live Zotero API calls).
SearchAgent/AnalysisAgent are imported *inside* run_stream
(`from prismarium.agents.search_agent import SearchAgent`), so they must be
patched at their source module, not at prismarium.services.stream_runner.
"""
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from prismarium.services.stream_runner import run_stream
from prismarium.storage.models.api_response_models import LLMRelevanceResult
from prismarium.services.vault import VaultService


@pytest.fixture
def vault(tmp_path):
    v = VaultService(tmp_path)
    v.ensure_dirs()
    return v


def _paper(title, doi=None, abstract=""):
    p = MagicMock()
    p.title = title
    p.doi = doi
    p.abstract = abstract
    p.authors = ["A. Author"]
    p.url = "https://example.org/paper"
    return p


def _zotero_item(key, title, doi=None, version=1, collections=None):
    item = MagicMock()
    item.key = key
    item.title = title
    item.doi = doi
    item.version = version
    item.collections = collections or []
    item.abstract_note = "An abstract."
    item.authors = ["A. Author"]
    item.url = None
    return item


def _analysis_agent():
    agent = MagicMock()
    agent.assess_relevance.return_value = LLMRelevanceResult(
        is_relevant=True, relevance_level="RELEVANT", reasoning="It matches.", confidence=0.9, semantic_score=0.9,
    )
    agent.summarize.return_value = "A summary."
    return agent


def _search_config(sources=("arxiv",), default_limit=10):
    cfg = MagicMock()
    cfg.sources = list(sources)
    cfg.default_limit = default_limit
    return cfg


def test_not_due_skips_without_force(vault):
    stream = vault.create_stream(title="Test Stream", query="short query for prefilter bypass")
    future = datetime.now() + timedelta(days=1)
    vault.save_stream(stream.slug, next_update=future)

    zotero = MagicMock()
    with patch("prismarium.agents.search_agent.SearchAgent") as MockSearchAgent:
        result = run_stream(stream.slug, vault, zotero, force=False)

    assert result.papers_found == 0
    assert result.papers_saved == 0
    assert any("not due" in e for e in result.errors)
    MockSearchAgent.assert_not_called()


def test_all_sources_fail_preflight(vault):
    stream = vault.create_stream(title="Test Stream", query="deep learning")
    zotero = MagicMock()

    mock_search_agent = MagicMock()
    mock_search_agent.preflight.return_value = []

    with patch("prismarium.agents.search_agent.SearchAgent", return_value=mock_search_agent), \
         patch("prismarium.utils.config.ConfigLoader") as MockConfigLoader:
        MockConfigLoader.return_value.get_search_config.return_value = _search_config()
        result = run_stream(stream.slug, vault, zotero, force=True)

    assert result.papers_found == 0
    assert any("preflight" in e for e in result.errors)
    mock_search_agent.search.assert_not_called()


def test_zotero_offline_finds_but_does_not_save(vault):
    stream = vault.create_stream(title="Test Stream", query="short")
    zotero = MagicMock()
    zotero.is_available.return_value = False

    mock_search_agent = MagicMock()
    mock_search_agent.preflight.return_value = ["arxiv"]
    mock_search_agent.search.return_value = MagicMock(
        papers=[_paper("Paper One"), _paper("Paper Two")]
    )

    with patch("prismarium.agents.search_agent.SearchAgent", return_value=mock_search_agent), \
         patch("prismarium.utils.config.ConfigLoader") as MockConfigLoader, \
         patch("prismarium.agents.analysis_agent.AnalysisAgent") as MockAnalysisAgent:
        MockConfigLoader.return_value.get_search_config.return_value = _search_config()
        result = run_stream(stream.slug, vault, zotero, force=True)

    assert result.papers_found == 2
    assert result.papers_saved == 0
    assert any("offline" in e.lower() for e in result.errors)
    # Zotero offline -> the internet-paper loop breaks immediately, so
    # relevance checking (and any Zotero write) never happens.
    MockAnalysisAgent.return_value.batch_relevance_check.assert_not_called()
    zotero.add_paper.assert_not_called()


def test_saves_relevant_new_paper_via_zotero_online(vault):
    stream = vault.create_stream(title="Test Stream", query="short")
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.ensure_collection.return_value = MagicMock(key="COLLECTION1")
    zotero.get_collection_items.return_value = []  # empty existing collection
    zotero.find_by_identifier.return_value = None  # not already in library
    saved_item = _zotero_item("NEW1", "Paper One", version=1)
    zotero.add_paper.return_value = saved_item

    mock_search_agent = MagicMock()
    mock_search_agent.preflight.return_value = ["arxiv"]
    mock_search_agent.search.return_value = MagicMock(papers=[_paper("Paper One")])

    mock_analysis_agent = _analysis_agent()
    mock_analysis_agent.batch_relevance_check.return_value = [True]

    with patch("prismarium.agents.search_agent.SearchAgent", return_value=mock_search_agent), \
         patch("prismarium.utils.config.ConfigLoader") as MockConfigLoader, \
         patch("prismarium.agents.analysis_agent.AnalysisAgent", return_value=mock_analysis_agent):
        MockConfigLoader.return_value.get_search_config.return_value = _search_config()
        result = run_stream(stream.slug, vault, zotero, force=True)

    assert result.papers_saved == 1
    assert result.papers_skipped_llm == 0
    zotero.add_paper.assert_called_once()
    zotero.add_item_to_collection.assert_called_once_with("NEW1", "COLLECTION1")

    # collection_key was persisted onto the stream (ensure_collection's
    # result differs from the stream's prior None collection_key)
    updated = vault.get_stream(stream.slug)
    assert updated.collection_key == "COLLECTION1"


def test_dedup_skips_paper_already_in_collection(vault):
    stream = vault.create_stream(title="Test Stream", query="short")
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.ensure_collection.return_value = MagicMock(key="COLLECTION1")
    # Already-known item with the exact same title as the "new" paper found
    # below -- find_duplicate's level-2 exact-title match should catch this.
    zotero.get_collection_items.return_value = [_zotero_item("EXISTING1", "Duplicate Paper")]

    mock_search_agent = MagicMock()
    mock_search_agent.preflight.return_value = ["arxiv"]
    mock_search_agent.search.return_value = MagicMock(papers=[_paper("Duplicate Paper")])

    mock_analysis_agent = _analysis_agent()

    with patch("prismarium.agents.search_agent.SearchAgent", return_value=mock_search_agent), \
         patch("prismarium.utils.config.ConfigLoader") as MockConfigLoader, \
         patch("prismarium.agents.analysis_agent.AnalysisAgent", return_value=mock_analysis_agent):
        MockConfigLoader.return_value.get_search_config.return_value = _search_config()
        result = run_stream(stream.slug, vault, zotero, force=True)

    assert result.papers_saved == 0
    # never even reaches the bookmark/relevance-check stage for this paper
    zotero.add_paper.assert_not_called()
    mock_analysis_agent.batch_relevance_check.assert_not_called()


def test_llm_relevance_check_rejects_paper(vault):
    stream = vault.create_stream(title="Test Stream", query="short")
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.ensure_collection.return_value = MagicMock(key="COLLECTION1")
    zotero.get_collection_items.return_value = []
    zotero.find_by_identifier.return_value = None
    zotero.add_paper.return_value = _zotero_item("NEW1", "Irrelevant Paper")

    mock_search_agent = MagicMock()
    mock_search_agent.preflight.return_value = ["arxiv"]
    mock_search_agent.search.return_value = MagicMock(papers=[_paper("Irrelevant Paper")])

    mock_analysis_agent = _analysis_agent()
    mock_analysis_agent.batch_relevance_check.return_value = [False]

    with patch("prismarium.agents.search_agent.SearchAgent", return_value=mock_search_agent), \
         patch("prismarium.utils.config.ConfigLoader") as MockConfigLoader, \
         patch("prismarium.agents.analysis_agent.AnalysisAgent", return_value=mock_analysis_agent):
        MockConfigLoader.return_value.get_search_config.return_value = _search_config()
        result = run_stream(stream.slug, vault, zotero, force=True)

    assert result.papers_saved == 0
    assert result.papers_skipped_llm == 1
    zotero.add_item_to_collection.assert_not_called()


def test_library_search_source_saves_relevant_existing_item(vault):
    # Source 1 (Zotero library search) is a structurally separate code path
    # from Source 2 (internet search) -- exercised here on its own by
    # letting the internet search return no papers at all.
    stream = vault.create_stream(title="Test Stream", query="short")
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.ensure_collection.return_value = MagicMock(key="COLLECTION1")

    library_item = _zotero_item("LIB1", "Library Paper", version=2, collections=["OTHER"])

    zotero.get_collection_items.return_value = []  # collection currently empty
    zotero.search_items.return_value = [library_item]  # library-wide search result

    mock_search_agent = MagicMock()
    mock_search_agent.preflight.return_value = ["arxiv"]
    mock_search_agent.search.return_value = MagicMock(papers=[])  # no internet results

    mock_analysis_agent = _analysis_agent()
    mock_analysis_agent.batch_relevance_check.return_value = [True]

    with patch("prismarium.agents.search_agent.SearchAgent", return_value=mock_search_agent), \
         patch("prismarium.utils.config.ConfigLoader") as MockConfigLoader, \
         patch("prismarium.agents.analysis_agent.AnalysisAgent", return_value=mock_analysis_agent):
        MockConfigLoader.return_value.get_search_config.return_value = _search_config()
        result = run_stream(stream.slug, vault, zotero, force=True)

    assert result.papers_saved == 1
    zotero.add_item_to_collection.assert_called_once_with("LIB1", "COLLECTION1")


def _run_with(vault, stream, zotero, relevant=True):
    mock_search_agent = MagicMock()
    mock_search_agent.preflight.return_value = ["arxiv"]
    mock_search_agent.search.return_value = MagicMock(papers=[])
    mock_analysis_agent = _analysis_agent()
    mock_analysis_agent.batch_relevance_check.side_effect = lambda q, cands: [relevant] * len(cands)
    with patch("prismarium.agents.search_agent.SearchAgent", return_value=mock_search_agent), \
         patch("prismarium.utils.config.ConfigLoader") as MockConfigLoader, \
         patch("prismarium.agents.analysis_agent.AnalysisAgent", return_value=mock_analysis_agent):
        MockConfigLoader.return_value.get_search_config.return_value = _search_config()
        result = run_stream(stream.slug, vault, zotero, force=True)
    return result, mock_analysis_agent


def test_the_same_library_item_is_judged_for_each_stream_and_added_to_each_collection(vault):
    first = vault.create_stream(title="First Stream", query="alpha")
    second = vault.create_stream(title="Second Stream", query="beta")
    item = _zotero_item("LIB1", "Shared Paper", collections=["SOMEONE-ELSES"])
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.get_collection_items.return_value = []
    zotero.search_items.return_value = [item]
    zotero.ensure_collection.side_effect = [MagicMock(key="COL-FIRST"), MagicMock(key="COL-SECOND")]

    r1, judge1 = _run_with(vault, first, zotero)
    r2, judge2 = _run_with(vault, second, zotero)

    assert r1.papers_saved == 1 and r2.papers_saved == 1
    assert [c.args for c in zotero.add_item_to_collection.call_args_list] == [("LIB1", "COL-FIRST"), ("LIB1", "COL-SECOND")]
    assert judge1.batch_relevance_check.call_args.args[0] == "alpha"
    assert judge2.batch_relevance_check.call_args.args[0] == "beta"


def test_a_library_item_already_in_the_collection_is_neither_judged_nor_added_again(vault):
    stream = vault.create_stream(title="Dedup Lib", query="topic")
    present = _zotero_item("IN1", "Already There", collections=["COL"])
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.ensure_collection.return_value = MagicMock(key="COL")
    zotero.get_collection_items.return_value = [present]
    zotero.search_items.return_value = [present]
    result, judge = _run_with(vault, stream, zotero)
    judge.batch_relevance_check.assert_not_called()
    zotero.add_item_to_collection.assert_not_called()
    assert result.papers_saved == 0


def test_a_run_never_removes_an_item_from_a_collection(vault):
    stream = vault.create_stream(title="Keeper", query="topic")
    already = _zotero_item("OLD1", "Already Collected", collections=["COL"])
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.ensure_collection.return_value = MagicMock(key="COL")
    zotero.get_collection_items.return_value = [already]
    zotero.search_items.return_value = [_zotero_item("NEW1", "New And Relevant")]
    result, _ = _run_with(vault, stream, zotero, relevant=True)
    assert result.papers_saved == 1 and zotero.add_item_to_collection.called       # the run did add something
    removing = [c for c in zotero.method_calls if any(w in c[0] for w in ("delete", "remove", "trash"))]
    assert removing == []


# ── when nothing could be saved the stream is tried again soon, not after its whole period ──

def _run_stream_with(vault, stream, zotero, *, force=True):
    agent = MagicMock()
    agent.preflight.return_value = ["arxiv"]
    agent.search.return_value = MagicMock(papers=[_paper("Paper One"), _paper("Paper Two")])
    with patch("prismarium.agents.search_agent.SearchAgent", return_value=agent), \
         patch("prismarium.utils.config.ConfigLoader") as loader, \
         patch("prismarium.agents.analysis_agent.AnalysisAgent"):
        loader.return_value.get_search_config.return_value = _search_config()
        return run_stream(stream.slug, vault, zotero, force=force)


def test_a_run_with_zotero_unreachable_retries_in_an_hour_and_records_no_update(vault):
    from datetime import datetime, timedelta

    stream = vault.create_stream(title="Test Stream", query="short", refresh_frequency="weekly")
    zotero = MagicMock()
    zotero.is_available.return_value = False
    before = datetime.now()
    result = _run_stream_with(vault, stream, zotero)
    after = vault.get_stream(stream.slug)
    assert result.papers_saved == 0 and result.papers_found == 2
    assert before + timedelta(minutes=59) < after.next_update < datetime.now() + timedelta(minutes=61)
    assert after.last_updated is None and after.total_papers == 0


def test_a_run_whose_collection_could_not_be_made_retries_in_an_hour(vault):
    from datetime import datetime, timedelta

    stream = vault.create_stream(title="Test Stream", query="short", refresh_frequency="daily")
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.ensure_collection.side_effect = RuntimeError("403 forbidden")
    _run_stream_with(vault, stream, zotero)
    after = vault.get_stream(stream.slug)
    assert datetime.now() < after.next_update < datetime.now() + timedelta(minutes=61)
    assert after.last_updated is None


def test_a_manual_stream_stays_without_a_next_update_when_nothing_could_be_saved(vault):
    stream = vault.create_stream(title="Test Stream", query="short", refresh_frequency="manual")
    zotero = MagicMock()
    zotero.is_available.return_value = False
    _run_stream_with(vault, stream, zotero)
    assert vault.get_stream(stream.slug).next_update is None


def test_a_run_that_could_save_still_waits_the_whole_period(vault):
    from datetime import datetime, timedelta

    stream = vault.create_stream(title="Test Stream", query="short", refresh_frequency="weekly")
    zotero = MagicMock()
    zotero.is_available.return_value = True
    zotero.ensure_collection.return_value = MagicMock(key="C1")
    zotero.get_collection_items.return_value = []
    _run_stream_with(vault, stream, zotero)
    after = vault.get_stream(stream.slug)
    assert datetime.now() + timedelta(days=6, hours=23) < after.next_update < datetime.now() + timedelta(days=7, minutes=1)
    assert after.last_updated is not None


def test_a_forced_run_before_the_stream_is_due_does_not_bring_its_schedule_forward(vault):
    from datetime import datetime, timedelta

    stream = vault.create_stream(title="Test Stream", query="short", refresh_frequency="weekly")
    later = datetime.now() + timedelta(days=5)
    vault.save_stream(stream.slug, next_update=later)
    zotero = MagicMock()
    zotero.is_available.return_value = False
    _run_stream_with(vault, vault.get_stream(stream.slug), zotero, force=True)
    assert abs((vault.get_stream(stream.slug).next_update - later).total_seconds()) < 1


def test_a_stream_that_is_overdue_is_retried_in_an_hour_not_left_overdue(vault):
    from datetime import datetime, timedelta

    stream = vault.create_stream(title="Test Stream", query="short", refresh_frequency="weekly")
    vault.save_stream(stream.slug, next_update=datetime.now() - timedelta(days=2))
    zotero = MagicMock()
    zotero.is_available.return_value = False
    _run_stream_with(vault, vault.get_stream(stream.slug), zotero, force=False)
    after = vault.get_stream(stream.slug).next_update
    assert datetime.now() < after < datetime.now() + timedelta(minutes=61)
