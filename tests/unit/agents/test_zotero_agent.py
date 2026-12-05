"""The parts of ZoteroAgent that do not need a Zotero client: its criteria, its filters, its name matching and its
export. The agent cannot run against a real client (docs/dev/suspected-bugs.md), so a stand-in is assigned to `client`."""
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from prismarium.agents.zotero_agent import ZoteroAgent, ZoteroSearchCriteria
from prismarium.storage.models import ZoteroCollection, ZoteroItem
from prismarium.utils.config import ZoteroConfig


def _item(key, year=None, item_type="journalArticle", tags=()):
    return ZoteroItem(
        key=key, title=f"Title {key}", item_type=item_type, creators=[],
        date=f"{year}-01-01" if year else None, tags=[{"tag": t} for t in tags],
    )


@pytest.fixture
def agent():
    return ZoteroAgent(ZoteroConfig(api_key="k", library_id="1"))


# ── construction ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("kwargs", [{"api_key": "k"}, {"library_id": "1"}, {}])
def test_an_agent_needs_both_an_api_key_and_a_library_id(kwargs):
    with pytest.raises(ValueError, match="api_key and library_id"):
        ZoteroAgent(ZoteroConfig(**kwargs))


# ── search criteria ──────────────────────────────────────────────────────────

def test_criteria_default_to_a_limit_of_100():
    assert ZoteroSearchCriteria().limit == 100


@pytest.mark.parametrize("limit", [0, 1001])
def test_criteria_limit_must_be_between_1_and_1000(limit):
    with pytest.raises(ValidationError):
        ZoteroSearchCriteria(limit=limit)


def test_criteria_reject_an_unknown_item_type():
    with pytest.raises(ValidationError, match="not in valid types"):
        ZoteroSearchCriteria(item_types=["spaceship"])


@pytest.mark.parametrize("span", [(2020, 2019), (999, 2000), (2000, 3001)])
def test_criteria_reject_a_bad_date_range(span):
    with pytest.raises(ValidationError):
        ZoteroSearchCriteria(date_range=span)


def test_criteria_accept_a_valid_date_range():
    assert ZoteroSearchCriteria(date_range=(2000, 2020)).date_range == (2000, 2020)


# ── filters ──────────────────────────────────────────────────────────────────

def test_filters_keep_only_the_requested_item_types(agent):
    papers = [_item("a"), _item("b", item_type="book")]
    kept = agent._apply_filters(papers, ZoteroSearchCriteria(item_types=["book"]))
    assert [p.key for p in kept] == ["b"]


def test_filters_match_tags_case_insensitively(agent):
    papers = [_item("a", tags=["Deep Learning"]), _item("b", tags=["biology"]), _item("c")]
    kept = agent._apply_filters(papers, ZoteroSearchCriteria(tags=["deep learning"]))
    assert [p.key for p in kept] == ["a"]


def test_filters_by_year_inclusive_and_drop_undated_items(agent):
    papers = [_item("old", 1999), _item("lo", 2000), _item("hi", 2010), _item("new", 2011), _item("none")]
    kept = agent._apply_filters(papers, ZoteroSearchCriteria(date_range=(2000, 2010)))
    assert [p.key for p in kept] == ["lo", "hi"]


def test_filters_leave_everything_when_no_criteria_are_set(agent):
    papers = [_item("a"), _item("b")]
    assert agent._apply_filters(papers, ZoteroSearchCriteria()) == papers


# ── collections ──────────────────────────────────────────────────────────────

def test_find_collections_matches_a_case_insensitive_substring(agent):
    agent._collections_cache = [
        ZoteroCollection(key="1", name="Machine Learning"), ZoteroCollection(key="2", name="Biology"),
        ZoteroCollection(key="3", name="applied MACHINE vision"),
    ]
    assert [c.key for c in agent.find_collections_by_name("machine")] == ["1", "3"]
    assert agent.find_collections_by_name("zzz") == []


# ── export ───────────────────────────────────────────────────────────────────

def test_export_returns_one_standard_record_per_paper(agent):
    out = agent.export_papers_metadata([_item("a", 2021), _item("b")])
    assert [(r.key, r.year) for r in out] == [("a", 2021), ("b", None)]
    assert out[0].citation_key


# ── the recent-papers window ─────────────────────────────────────────────────

def test_recent_papers_asks_for_the_last_n_years(agent):
    from datetime import datetime

    agent.search_papers = MagicMock(return_value=[])
    agent.get_recent_papers(years_back=3, limit=7)
    criteria = agent.search_papers.call_args.args[0]
    now = datetime.now().year
    assert criteria.date_range == (now - 3, now) and criteria.limit == 7


def test_academic_papers_ask_for_the_four_paper_types(agent):
    agent.search_papers = MagicMock(return_value=[])
    agent.get_academic_papers()
    assert set(agent.search_papers.call_args.args[0].item_types) == {
        "journalArticle", "conferencePaper", "preprint", "thesis",
    }


def test_topic_search_adds_up_to_three_matching_collections(agent):
    agent._collections_cache = [ZoteroCollection(key=str(i), name=f"ml {i}") for i in range(5)]
    agent.search_papers = MagicMock(return_value=[])
    agent.get_papers_by_topic("ml")
    assert agent.search_papers.call_args.args[0].collections == ["0", "1", "2"]


# ── reading through a client (a stand-in that returns raw Zotero records) ─────

def _raw(key, title="T", year=2020):
    return {"key": key, "version": 1, "data": {"key": key, "itemType": "journalArticle", "title": title, "date": str(year)}}


class _FakeClient:
    def __init__(self, **returns):
        self.returns, self.calls = returns, []

    def _answer(self, name, *a, **k):
        self.calls.append((name, a, k))
        result = self.returns[name]
        if isinstance(result, Exception):
            raise result
        return result

    def get_collection_items(self, *a, **k): return self._answer("get_collection_items", *a, **k)
    def search_items(self, *a, **k): return self._answer("search_items", *a, **k)
    def get_items(self, *a, **k): return self._answer("get_items", *a, **k)
    def get_collections(self, *a, **k): return self._answer("get_collections", *a, **k)


def test_named_collections_are_read_before_the_query_and_the_library(agent):
    agent.client = _FakeClient(get_collection_items=[_raw("A")], search_items=[_raw("Q")], get_items=[_raw("L")])
    papers = agent.search_papers(ZoteroSearchCriteria(collections=["C1", "C2"], query="x"))
    assert [c[0] for c in agent.client.calls] == ["get_collection_items", "get_collection_items"]
    assert [p.key for p in papers] == ["A", "A"]


def test_with_no_collections_the_query_is_searched_with_the_limit(agent):
    agent.client = _FakeClient(search_items=[_raw("Q")], get_items=[_raw("L")])
    papers = agent.search_papers(ZoteroSearchCriteria(query="graphs", limit=7))
    assert agent.client.calls == [("search_items", ("graphs",), {"limit": 7})]
    assert [p.key for p in papers] == ["Q"]


def test_with_neither_the_librarys_items_are_read_and_then_filtered(agent):
    agent.client = _FakeClient(get_items=[_raw("old", year=1990), _raw("new", year=2020)])
    papers = agent.search_papers(ZoteroSearchCriteria(date_range=(2000, 2025), limit=3))
    assert agent.client.calls == [("get_items", (), {"limit": 3})]
    assert [p.key for p in papers] == ["new"]


def test_a_zotero_error_while_searching_gives_no_papers(agent):
    from prismarium.integrations.zotero import ZoteroClientError

    agent.client = _FakeClient(search_items=ZoteroClientError("503"))
    assert agent.search_papers(ZoteroSearchCriteria(query="x")) == []


def test_a_zotero_error_while_listing_collections_gives_none(agent):
    from prismarium.integrations.zotero import ZoteroClientError

    agent.client = _FakeClient(get_collections=ZoteroClientError("503"))
    assert agent.get_collections() == []


def test_a_zotero_error_while_summarizing_gives_a_summary_that_carries_the_error(agent):
    from prismarium.integrations.zotero import ZoteroClientError

    agent.client = _FakeClient(get_collections=[], get_items=ZoteroClientError("library unreachable"))
    summary = agent.get_library_summary()
    assert summary.error == "library unreachable" and summary.library_id == "1"
    assert summary.collections_count is None


def test_a_library_summary_counts_collections_item_types_academic_papers_and_the_year_range(agent):
    agent.client = _FakeClient(
        get_collections=[{"key": "C1", "version": 1, "data": {"key": "C1", "name": "ML"}}],
        get_items=[_raw("a", year=2001), _raw("b", year=2019), {"key": "w", "version": 1, "data": {"key": "w", "itemType": "webpage", "title": "Web"}}],
    )
    summary = agent.get_library_summary()
    assert summary.collections_count == 1 and summary.sample_items_count == 3
    assert summary.item_types == {"journalArticle": 2, "webpage": 1}
    assert summary.academic_papers_in_sample == 2 and summary.year_range == (2001, 2019)
    assert [c.name for c in summary.collections] == ["ML"]


def test_a_library_summary_samples_the_first_50_items(agent):
    agent.client = _FakeClient(get_collections=[], get_items=[])
    agent.get_library_summary()
    assert ("get_items", (), {"limit": 50}) in agent.client.calls
