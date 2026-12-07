"""Validation, scoring, ordering, de-duplication and limits in SearchAgent and source_quality, and how the sources
are built from configuration (docs/dev/specs/source-discovery.md)."""
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from prismarium.agents.search_agent import SearchAgent
from prismarium.integrations.sources import build_sources
from prismarium.integrations.sources.base import SourceSearchResult
from prismarium.storage.models.agent_models import BookMetadata, PaperMetadata
from prismarium.storage.models.source_quality import (
    AcademicValidationCriteria, SourceQuality, get_academic_confidence_score, get_source_quality,
    validate_academic_content,
)
from prismarium.utils.config import SearchConfig

GOOD_ABSTRACT = "x" * 60


def _paper(title="A Sufficiently Long Title", **kw):
    base = dict(title=title, authors=["A. Author"], abstract=GOOD_ABSTRACT, source="arxiv", url="https://e/" + title[:8],
                journal="Journal of Things")
    base.update(kw)
    return PaperMetadata(**base)


class _FakeSource:
    def __init__(self, name, papers=(), books=(), probe=True, probe_raises=False):
        self.name, self._papers, self._books = name, list(papers), list(books)
        self._probe, self._probe_raises = probe, probe_raises
        self.calls = []

    def search(self, query, limit, published_after=None):
        self.calls.append((query, limit, published_after))
        return SourceSearchResult(papers=self._papers, books=self._books)

    def probe(self, timeout=5.0):
        if self._probe_raises:
            raise RuntimeError("probe blew up")
        return self._probe


def _agent(sources, **settings):
    agent = SearchAgent()
    agent._sources = {s.name: s for s in sources}
    agent.default_sources = [s.name for s in sources]
    agent.prefer_high_quality = settings.get("prefer_high_quality", True)
    agent.require_academic_validation = settings.get("require_academic_validation", True)
    agent.min_confidence_score = settings.get("min_confidence_score", 0.5)
    return agent


# ── the validation rules ─────────────────────────────────────────────────────

def _ok(**kw):
    args = dict(title="A Sufficiently Long Title", authors=["A"], abstract=GOOD_ABSTRACT, venue="Journal of Things")
    args.update(kw)
    return validate_academic_content(**args)


def test_a_complete_paper_is_valid():
    assert _ok() == (True, [])


@pytest.mark.parametrize("change,fragment", [
    ({"title": "Too short"}, "Title too short"),
    ({"authors": []}, "Insufficient authors"),
    ({"venue": ""}, "Missing venue"),
    ({"abstract": "x" * 49}, "Abstract too short"),
])
def test_each_missing_part_gives_its_own_reason(change, fragment):
    valid, reasons = _ok(**change)
    assert valid is False and any(fragment in r for r in reasons)


def test_a_title_of_exactly_ten_characters_and_an_abstract_of_exactly_fifty_pass():
    assert _ok(title="x" * 10, abstract="x" * 50)[0] is True


_EXCLUDED = ["blog post", "social media", "news article", "advertisement", "spam", "duplicate", "test document", "placeholder"]


@pytest.mark.parametrize("word", _EXCLUDED)
def test_each_excluded_word_as_a_whole_word_in_the_venue_or_publisher_rejects_the_paper(word):
    for field in ("venue", "publisher"):
        kwargs = {"title": "A Sufficiently Long Title", "abstract": GOOD_ABSTRACT, "venue": "Journal of Things"}
        kwargs[field] = f"The {word.upper()} Gazette"
        valid, reasons = _ok(**kwargs)
        assert valid is False and any(word in r for r in reasons), (word, field)


@pytest.mark.parametrize("word", _EXCLUDED)
def test_a_title_that_is_only_an_excluded_phrase_rejects_the_paper(word):
    criteria = AcademicValidationCriteria(min_title_length=1)
    for title in (word, word.upper(), f"  {word.title()}! "):
        valid, reasons = validate_academic_content(title, ["A"], GOOD_ABSTRACT, "Journal of Things", criteria=criteria)
        assert valid is False and reasons == [f"Contains non-academic keyword: {word}"], (title, reasons)


@pytest.mark.parametrize("word", _EXCLUDED)
def test_an_excluded_word_in_a_title_or_abstract_does_not_reject_a_paper_about_it(word):
    valid, reasons = _ok(title=f"Detecting {word} with transformers", abstract=GOOD_ABSTRACT + f" We study {word} at scale.")
    assert valid is True and reasons == []


def test_papers_about_spam_and_duplicate_detection_are_accepted():
    for title in ("Transformer-based spam detection in email", "Near-duplicate detection for scientific papers"):
        assert _ok(title=title)[0] is True


def test_an_excluded_word_inside_a_longer_word_in_the_venue_is_not_a_match():
    assert _ok(venue="Journal of Duplicates and Spammers")[0] is True


def test_the_publication_year_limits_exist_but_only_apply_when_a_year_is_given():
    assert _ok()[0] is True
    assert validate_academic_content("A Sufficiently Long Title", ["A"], GOOD_ABSTRACT, "Journal", publication_year=1989)[0] is False
    assert validate_academic_content("A Sufficiently Long Title", ["A"], GOOD_ABSTRACT, "Journal", publication_year=2031)[0] is False
    assert validate_academic_content("A Sufficiently Long Title", ["A"], GOOD_ABSTRACT, "Journal", publication_year=2000)[0] is True


# ── the confidence score ─────────────────────────────────────────────────────

def _confidence(stars=SourceQuality.FIVE_STAR, **kw):
    args = dict(title="A Sufficiently Long Title", authors=["A"], abstract=GOOD_ABSTRACT, venue="Journal of Things",
                source_quality=stars)
    args.update(kw)
    return get_academic_confidence_score(**args)


def test_confidence_adds_stars_title_authors_venue_venue_words_and_abstract():
    # 5 stars 0.30 + title 0.15 + authors 0.15 + venue 0.10 + one venue word ("journal") 0.05 + abstract 0.10
    assert _confidence() == pytest.approx(0.85)


@pytest.mark.parametrize("stars,expected", [
    (SourceQuality.ONE_STAR, 0.61), (SourceQuality.THREE_STAR, 0.73), (SourceQuality.FIVE_STAR, 0.85),
])
def test_each_star_is_worth_six_hundredths(stars, expected):
    assert _confidence(stars) == pytest.approx(expected)


def test_venue_words_add_five_hundredths_each_up_to_twenty_hundredths():
    one = _confidence(venue="Journal")
    four = _confidence(venue="Journal conference symposium workshop")
    nine = _confidence(venue="journal conference symposium workshop proceedings review transaction letter communication")
    assert four - one == pytest.approx(0.15)
    assert nine == pytest.approx(four)          # capped at 0.20, which four words already reach


def test_a_paper_missing_its_parts_scores_lower_by_exactly_their_weights():
    assert _confidence() - _confidence(authors=[]) == pytest.approx(0.15)
    assert _confidence() - _confidence(abstract="") == pytest.approx(0.10)
    assert _confidence() - _confidence(title="Short") == pytest.approx(0.15)
    assert _confidence() - _confidence(venue="") == pytest.approx(0.15)       # 0.10 for a venue + 0.05 for the word


def test_an_unknown_source_counts_as_one_star():
    assert get_source_quality("no-such-source") is SourceQuality.ONE_STAR
    assert get_source_quality("ARXIV") is SourceQuality.FIVE_STAR


# ── the agent: ordering, skipping, validating, limits ────────────────────────

def test_sources_are_searched_best_rated_first_when_quality_is_preferred():
    order = []
    sources = [_FakeSource("openlibrary"), _FakeSource("arxiv"), _FakeSource("googlebooks")]
    for s in sources:
        s.search = (lambda q, l, published_after=None, n=s.name: order.append(n) or SourceSearchResult())
    _agent(sources).search("q", ["openlibrary", "arxiv", "googlebooks"], 5)
    assert order == ["arxiv", "openlibrary", "googlebooks"]            # five stars, then the two four-star ones in order


def test_the_given_order_is_kept_when_quality_is_not_preferred():
    order = []
    sources = [_FakeSource("openlibrary"), _FakeSource("arxiv")]
    for s in sources:
        s.search = (lambda q, l, published_after=None, n=s.name: order.append(n) or SourceSearchResult())
    _agent(sources, prefer_high_quality=False).search("q", ["openlibrary", "arxiv"], 5)
    assert order == ["openlibrary", "arxiv"]


def test_an_unbuilt_source_name_and_zotero_are_skipped_without_a_search_or_an_error():
    agent = _agent([_FakeSource("arxiv", papers=[_paper()])])
    result = agent.search("q", ["arxiv", "nosuchsource", "zotero"], 5)
    assert len(result.papers) == 1
    assert result.sources_searched == ["arxiv", "zotero", "nosuchsource"]      # as searched: best rated first


def test_the_search_uses_the_default_sources_when_none_are_named():
    s = _FakeSource("arxiv")
    _agent([s]).search("q", None, 3)
    assert s.calls == [("q", 3, None)]


def test_published_after_is_passed_to_every_source():
    a, b = _FakeSource("arxiv"), _FakeSource("pubmed")
    since = datetime(2024, 1, 2)
    _agent([a, b]).search("q", ["arxiv", "pubmed"], 3, published_after=since)
    assert a.calls[0][2] == since and b.calls[0][2] == since


def test_invalid_and_low_confidence_papers_are_dropped_and_books_are_never_validated():
    papers = [_paper("A Perfectly Good Paper"), _paper("Spam spam spam spam spam", journal="Spam Weekly"), _paper("A Paper Without Authors", authors=[])]
    book = BookMetadata(title="x", authors=[], description="", source="openlibrary", url="u")
    result = _agent([_FakeSource("arxiv", papers=papers, books=[book])]).search("q", ["arxiv"], 10)
    assert [p.title for p in result.papers] == ["A Perfectly Good Paper"]
    assert len(result.books) == 1


def test_a_paper_under_the_minimum_confidence_is_dropped():
    weak = _paper("A Weak But Valid Paper", journal="Newsletter")           # about 0.80: no venue word
    score = get_academic_confidence_score(weak.title, weak.authors, weak.abstract, weak.journal, source_quality=SourceQuality.FIVE_STAR)
    assert _agent([_FakeSource("arxiv", papers=[weak])], min_confidence_score=score + 0.01).search("q", ["arxiv"], 5).papers == []
    assert len(_agent([_FakeSource("arxiv", papers=[weak])], min_confidence_score=score).search("q", ["arxiv"], 5).papers) == 1


def test_validation_can_be_switched_off():
    junk = _paper("x", authors=[], abstract="")
    assert len(_agent([_FakeSource("arxiv", papers=[junk])], require_academic_validation=False).search("q", ["arxiv"], 5).papers) == 1


def test_the_limit_applies_to_the_whole_result_and_total_found_counts_before_the_cut():
    a = _FakeSource("arxiv", papers=[_paper(f"Alpha paper number {w} here") for w in ("one", "two", "three", "four")])
    b = _FakeSource("pubmed", papers=[_paper(f"Zebra unrelated topic {w} entry", url=f"https://e/{w}") for w in ("a", "b", "c")])
    result = _agent([a, b]).search("q", ["arxiv", "pubmed"], 5)
    assert len(result.papers) == 5 and result.total_found == 7
    assert a.calls[0][1] == 5 and b.calls[0][1] == 5                    # each source is asked for `limit`


# ── de-duplication ───────────────────────────────────────────────────────────

def _dedup(*papers):
    return SearchAgent()._deduplicate_papers(list(papers))


def test_the_same_arxiv_id_is_one_paper_and_the_first_is_kept():
    first = _paper("First Title Here Now", arxiv_id="2401.1")
    second = _paper("Completely Different Words", arxiv_id="2401.1", url="https://e/second")
    assert _dedup(first, second) == [first]


def test_the_same_doi_ignoring_case_and_spaces_is_one_paper():
    first = _paper("First Title Here Now", doi="10.1/ABC")
    second = _paper("Entirely Other Words Used", doi=" 10.1/abc ", url="https://e/second")
    assert _dedup(first, second) == [first]


def test_the_same_title_ignoring_case_is_one_paper():
    first = _paper("The Same Title Exactly")
    second = _paper("the same title exactly", url="https://e/second")
    assert _dedup(first, second) == [first]


def test_five_shared_word_stems_make_two_titles_one_paper_and_four_do_not():
    a = _paper("Neural network training optimization method evaluation")
    five = _paper("Evaluation of neural network training optimization techniques", url="https://e/5")
    four = _paper("Neural network training optimization with gardening", url="https://e/4")
    assert _dedup(a, five) == [a]
    assert _dedup(a, four) == [a, four]


def test_books_are_deduplicated_apart_from_papers():
    book = BookMetadata(title="Same", authors=[], description="", source="openlibrary", url="u1", isbn_13="9780306406157")
    twin = BookMetadata(title="Same", authors=[], description="", source="googlebooks", url="u2", isbn_13="9780306406157")
    agent = _agent([_FakeSource("openlibrary", books=[book]), _FakeSource("googlebooks", books=[twin])])
    assert len(agent.search("q", ["openlibrary", "googlebooks"], 5).books) == 1


# ── preflight ────────────────────────────────────────────────────────────────

def test_preflight_keeps_only_the_sources_that_answer():
    agent = _agent([_FakeSource("arxiv"), _FakeSource("pubmed", probe=False), _FakeSource("openlibrary", probe_raises=True)])
    assert agent.preflight(["arxiv", "pubmed", "openlibrary", "unknown", "zotero"]) == ["arxiv"]


def test_preflight_passes_its_timeout_to_each_probe():
    s = _FakeSource("arxiv")
    s.probe = MagicMock(return_value=True)
    _agent([s]).preflight(["arxiv"], timeout=2.5)
    s.probe.assert_called_once_with(timeout=2.5)


# ── building the sources from configuration ──────────────────────────────────

def _built(**overrides):
    return build_sources(SearchConfig(source_overrides=overrides))


def _rate(source):
    return 1.0 / source._limiter._interval


def test_defaults_without_overrides():
    s = _built()
    assert _rate(s["arxiv"]) == pytest.approx(1 / 3) and _rate(s["semanticscholar"]) == pytest.approx(1.0)
    assert _rate(s["openlibrary"]) == pytest.approx(3.0) and _rate(s["googlebooks"]) == pytest.approx(0.5)
    assert _rate(s["ieee_xplore"]) == pytest.approx(0.5) and _rate(s["pubmed"]) == pytest.approx(3.0)
    assert s["googlebooks"]._limiter._daily_cap is None


def test_pubmed_runs_ten_times_a_second_with_a_key_and_google_books_gets_its_daily_cap_with_a_key(monkeypatch):
    monkeypatch.setenv("PM_KEY", "pk"), monkeypatch.setenv("GB_KEY", "gk")
    s = _built(pubmed={"api_key_env": "PM_KEY"}, googlebooks={"api_key_env": "GB_KEY"})
    assert _rate(s["pubmed"]) == pytest.approx(10.0) and s["pubmed"]._api_key == "pk"
    assert s["googlebooks"]._limiter._daily_cap == 10_000 and s["googlebooks"]._api_key == "gk"


def test_an_override_sets_the_rate_and_the_daily_cap():
    s = _built(arxiv={"requests_per_second": 2.0}, googlebooks={"daily_cap": 50}, pubmed={"requests_per_second": 1.5})
    assert _rate(s["arxiv"]) == pytest.approx(2.0)
    assert s["googlebooks"]._limiter._daily_cap == 50
    assert _rate(s["pubmed"]) == pytest.approx(1.5)


def test_a_key_named_by_an_unset_variable_stops_the_build_with_a_message_naming_the_source(monkeypatch):
    monkeypatch.delenv("NOT_SET_XYZ", raising=False)
    with pytest.raises(RuntimeError, match=r"sources\.semanticscholar\.api_key_env='NOT_SET_XYZ'"):
        _built(semanticscholar={"api_key_env": "NOT_SET_XYZ"})


def test_a_literal_key_is_used_when_no_variable_is_named():
    s = _built(semanticscholar={"api_key": "literal"}, ieee_xplore={"api_key": "ieee-literal"})
    assert s["semanticscholar"]._headers == {"x-api-key": "literal"} and s["ieee_xplore"]._api_key == "ieee-literal"
