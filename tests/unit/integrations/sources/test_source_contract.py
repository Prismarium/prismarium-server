"""What each discovery source sends and how it reads the reply: the parts of the contract in
docs/dev/specs/source-adapters.md that the per-source test files do not cover."""
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from prismarium.integrations.sources.arxiv import ArxivSource
from prismarium.integrations.sources.googlebooks import GoogleBooksSource
from prismarium.integrations.sources.ieee_xplore import IEEEXploreSource
from prismarium.integrations.sources.openlibrary import OpenLibrarySource
from prismarium.integrations.sources.pubmed import PubMedSource
from prismarium.integrations.sources.semantic_scholar import SemanticScholarSource

SINCE = datetime(2024, 3, 5, 6, 7, 8)


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    """The real limiter sleeps between calls; these tests are about what is sent, not about pacing."""
    monkeypatch.setattr("prismarium.services.rate_limiter.RateLimiter.acquire", lambda self, timeout=None: True)


def _json_response(payload, status=200):
    return MagicMock(status_code=status, json=lambda: payload, content=b"")


# ── probe: reachable below 500, unreachable otherwise ────────────────────────

_PROBED = [
    ("arxiv", ArxivSource, {}),
    ("semantic_scholar", SemanticScholarSource, {}),
    ("pubmed", PubMedSource, {}),
    ("ieee_xplore", IEEEXploreSource, {"api_key": "k"}),
    ("openlibrary", OpenLibrarySource, {}),
    ("googlebooks", GoogleBooksSource, {}),
]


@pytest.mark.parametrize("module,cls,kwargs", _PROBED)
def test_probe_is_true_below_500_and_false_at_500(module, cls, kwargs):
    with patch(f"prismarium.integrations.sources.{module}.requests.get") as get:
        source = cls(**kwargs)
        get.return_value = MagicMock(status_code=200)
        assert source.probe() is True
        get.return_value = MagicMock(status_code=404)
        assert source.probe() is True  # the service answered; only a server error counts as down
        get.return_value = MagicMock(status_code=503)
        assert source.probe() is False


@pytest.mark.parametrize("module,cls,kwargs", _PROBED)
def test_probe_is_false_when_the_request_raises(module, cls, kwargs):
    with patch(f"prismarium.integrations.sources.{module}.requests.get", side_effect=OSError("down")):
        assert cls(**kwargs).probe() is False


@pytest.mark.parametrize("module,cls,kwargs", _PROBED)
def test_probe_is_false_without_a_request_when_the_limiter_denies(module, cls, kwargs):
    with patch(f"prismarium.integrations.sources.{module}.requests.get") as get:
        source = cls(**kwargs)
        source._limiter.acquire = MagicMock(return_value=False)
        assert source.probe() is False
        get.assert_not_called()


# ── search: a rate-limit denial or a network failure returns nothing, never raises ──

@pytest.mark.parametrize("module,cls,kwargs", _PROBED)
def test_search_returns_nothing_when_the_limiter_denies(module, cls, kwargs):
    with patch(f"prismarium.integrations.sources.{module}.requests.get") as get:
        source = cls(**kwargs)
        source._limiter.acquire = MagicMock(return_value=False)
        result = source.search("q", limit=3)
        assert result.papers == [] and result.books == []
        get.assert_not_called()


@pytest.mark.parametrize("module,cls,kwargs", _PROBED)
def test_search_returns_nothing_when_the_request_raises(module, cls, kwargs):
    with patch(f"prismarium.integrations.sources.{module}.requests.get", side_effect=OSError("down")):
        result = cls(**kwargs).search("q", limit=3)
        assert result.papers == [] and result.books == []


# ── published_after ──────────────────────────────────────────────────────────

def test_arxiv_filters_by_submission_date_and_sorts_newest_first():
    with patch("prismarium.integrations.sources.arxiv.requests.get") as get:
        get.return_value = MagicMock(status_code=200, content=b"<feed xmlns='http://www.w3.org/2005/Atom'/>")
        ArxivSource().search("neural nets", limit=7, published_after=SINCE)
        url = get.call_args.args[0]
        assert "submittedDate:[20240305060708+TO+99991231235959]" in url
        assert "max_results=7" in url
        assert "sortBy=submittedDate&sortOrder=descending" in url


def test_arxiv_without_a_date_sends_no_date_filter():
    with patch("prismarium.integrations.sources.arxiv.requests.get") as get:
        get.return_value = MagicMock(status_code=200, content=b"<feed xmlns='http://www.w3.org/2005/Atom'/>")
        ArxivSource().search("neural nets", limit=7)
        assert "submittedDate:[" not in get.call_args.args[0]


def test_semantic_scholar_filters_by_year_only():
    with patch("prismarium.integrations.sources.semantic_scholar.requests.get") as get:
        get.return_value = _json_response({"data": []})
        SemanticScholarSource().search("q", limit=5, published_after=SINCE)
        assert get.call_args.kwargs["params"]["year"] == "2024-"


def test_semantic_scholar_without_a_date_sends_no_year():
    with patch("prismarium.integrations.sources.semantic_scholar.requests.get") as get:
        get.return_value = _json_response({"data": []})
        SemanticScholarSource().search("q", limit=5)
        assert "year" not in get.call_args.kwargs["params"]


def test_pubmed_filters_by_publication_date_and_sorts_by_date():
    with patch("prismarium.integrations.sources.pubmed.requests.get") as get:
        get.return_value = _json_response({"esearchresult": {"idlist": []}})
        PubMedSource().search("q", limit=4, published_after=SINCE)
        params = get.call_args.kwargs["params"]
        assert params["datetype"] == "pdat"
        assert params["mindate"] == "2024/03/05"
        assert params["maxdate"] == "3000/12/31"
        assert params["sort"] == "date"
        assert params["retmax"] == 4


def test_ieee_filters_by_start_year():
    with patch("prismarium.integrations.sources.ieee_xplore.requests.get") as get:
        get.return_value = _json_response({"articles": []})
        IEEEXploreSource(api_key="k").search("q", limit=5, published_after=SINCE)
        assert get.call_args.kwargs["params"]["start_year"] == 2024


@pytest.mark.parametrize("module,cls", [("openlibrary", OpenLibrarySource), ("googlebooks", GoogleBooksSource)])
def test_book_sources_ignore_published_after(module, cls):
    with patch(f"prismarium.integrations.sources.{module}.requests.get") as get:
        get.return_value = _json_response({"docs": [], "items": []})
        cls().search("q", limit=5, published_after=SINCE)
        sent = str(get.call_args)
        assert "2024" not in sent


# ── the largest number of records each service accepts per request ───────────

def test_semantic_scholar_asks_for_at_most_100():
    with patch("prismarium.integrations.sources.semantic_scholar.requests.get") as get:
        get.return_value = _json_response({"data": []})
        SemanticScholarSource().search("q", limit=500)
        assert get.call_args.kwargs["params"]["limit"] == 100


def test_ieee_asks_for_at_most_200():
    with patch("prismarium.integrations.sources.ieee_xplore.requests.get") as get:
        get.return_value = _json_response({"articles": []})
        IEEEXploreSource(api_key="k").search("q", limit=500)
        assert get.call_args.kwargs["params"]["max_records"] == 200


def test_google_books_asks_for_at_most_40():
    with patch("prismarium.integrations.sources.googlebooks.requests.get") as get:
        get.return_value = _json_response({"items": []})
        GoogleBooksSource().search("q", limit=500)
        assert get.call_args.kwargs["params"]["maxResults"] == 40


# ── reading a reply: one bad item is skipped, the rest are kept ──────────────

def test_semantic_scholar_skips_an_item_that_does_not_validate_and_keeps_the_rest():
    good = {"paperId": "p1", "title": "A Good Paper", "authors": [{"name": "A"}], "year": 2020}
    bad = {"title": "no paper id"}
    with patch("prismarium.integrations.sources.semantic_scholar.requests.get") as get:
        get.return_value = _json_response({"data": [bad, good]})
        papers = SemanticScholarSource().search("q", limit=5).papers
        assert [p.title for p in papers] == ["A Good Paper"]


def test_semantic_scholar_reads_year_url_and_has_no_pdf():
    item = {"paperId": "p9", "title": "  Spaced   Title ", "year": 2021, "authors": [{"name": ""}, {"name": "B"}]}
    with patch("prismarium.integrations.sources.semantic_scholar.requests.get") as get:
        get.return_value = _json_response({"data": [item]})
        paper = SemanticScholarSource().search("q", limit=1).papers[0]
        assert paper.published_date == "2021-01-01"
        assert paper.url == "https://www.semanticscholar.org/paper/p9"
        assert paper.pdf_url is None
        assert paper.authors == ["B"]


def test_semantic_scholar_drops_an_item_with_a_blank_title():
    with patch("prismarium.integrations.sources.semantic_scholar.requests.get") as get:
        get.return_value = _json_response({"data": [{"paperId": "p", "title": "   "}]})
        assert SemanticScholarSource().search("q", limit=1).papers == []


_ATOM_ENTRY = (
    "<entry><id>http://arxiv.org/abs/{id}</id><title>{title}</title><summary>S</summary>"
    "<published>2024-01-01T00:00:00Z</published><author><name>N</name></author></entry>"
)


def test_arxiv_keeps_good_entries_when_another_is_malformed():
    feed = (
        "<feed xmlns='http://www.w3.org/2005/Atom'>"
        + _ATOM_ENTRY.format(id="1111.1", title="First Title Here")
        + "<entry><title>no id at all</title></entry>"
        + _ATOM_ENTRY.format(id="2222.2", title="Second Title Here")
        + "</feed>"
    ).replace("<entry>", "<entry xmlns='http://www.w3.org/2005/Atom'>")
    with patch("prismarium.integrations.sources.arxiv.requests.get") as get:
        get.return_value = MagicMock(status_code=200, content=feed.encode())
        papers = ArxivSource().search("q", limit=5).papers
        assert [p.arxiv_id for p in papers] == ["1111.1", "2222.2"]
        assert papers[0].pdf_url == "https://arxiv.org/pdf/1111.1.pdf"
        assert papers[0].url == "https://arxiv.org/abs/1111.1"
        assert papers[0].published_date == "2024-01-01"


def test_pubmed_joins_abstract_parts_and_reads_doi_and_journal():
    summary = {
        "uids": ["11"],
        "11": {
            "uid": "11", "title": "T", "authors": [{"name": "Smith J"}], "source": "J Abbr",
            "fulljournalname": "Journal Of Things", "pubdate": "2026 Jul 5", "volume": "3", "issue": "2",
            "pages": "10-20", "articleids": [{"idtype": "pubmed", "value": "11"}, {"idtype": "doi", "value": "10.1/x"}],
        },
    }
    xml = (
        b"<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>11</PMID><Article><Abstract>"
        b"<AbstractText>Background text.</AbstractText><AbstractText>Result <b>text</b>.</AbstractText>"
        b"</Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
    )
    with patch("prismarium.integrations.sources.pubmed.requests.get") as get:
        get.side_effect = [
            _json_response({"esearchresult": {"idlist": ["11"]}}),
            _json_response({"result": summary}),
            MagicMock(status_code=200, content=xml),
        ]
        source = PubMedSource()
        paper = source.search("q", limit=1).papers[0]
        assert paper.abstract == "Background text. Result text."
        assert paper.doi == "10.1/x"
        assert paper.journal == "Journal Of Things"
        assert paper.published_date == "2026-07-05"
        assert paper.url == "https://pubmed.ncbi.nlm.nih.gov/11/"
        assert (paper.volume, paper.issue, paper.pages) == ("3", "2", "10-20")


def test_pubmed_takes_a_rate_limit_token_for_each_of_its_three_requests():
    with patch("prismarium.integrations.sources.pubmed.requests.get") as get:
        get.side_effect = [
            _json_response({"esearchresult": {"idlist": ["1"]}}),
            _json_response({"result": {"uids": []}}),
            MagicMock(status_code=200, content=b"<PubmedArticleSet/>"),
        ]
        source = PubMedSource()
        source._limiter.acquire = MagicMock(return_value=True)
        source.search("q", limit=1)
        assert source._limiter.acquire.call_count == 3


def test_pubmed_without_an_abstract_response_still_returns_the_paper():
    summary = {"uids": ["5"], "5": {"uid": "5", "title": "Only Title", "pubdate": "2020"}}
    with patch("prismarium.integrations.sources.pubmed.requests.get") as get:
        get.side_effect = [
            _json_response({"esearchresult": {"idlist": ["5"]}}),
            _json_response({"result": summary}),
            MagicMock(status_code=200, content=b"<<not xml"),
        ]
        paper = PubMedSource().search("q", limit=1).papers[0]
        assert paper.title == "Only Title" and paper.abstract == ""


def test_ieee_builds_pages_url_and_date_fallbacks():
    article = {
        "title": "IEEE Paper", "article_number": "999", "publication_year": 2019,
        "start_page": "5", "end_page": "9", "publication_title": "IEEE Trans",
        "authors": {"authors": [{"full_name": "Ann"}, {"name": "Bo"}]},
    }
    with patch("prismarium.integrations.sources.ieee_xplore.requests.get") as get:
        get.return_value = _json_response({"articles": [article]})
        paper = IEEEXploreSource(api_key="k").search("q", limit=1).papers[0]
        assert paper.url == "https://ieeexplore.ieee.org/document/999"
        assert paper.pages == "5-9"
        assert paper.published_date == "2019"
        assert paper.authors == ["Ann", "Bo"]
        assert paper.journal == "IEEE Trans"


def test_ieee_sends_the_key_as_a_parameter_named_apikey():
    with patch("prismarium.integrations.sources.ieee_xplore.requests.get") as get:
        get.return_value = _json_response({"articles": []})
        IEEEXploreSource(api_key="sekret").search("q", limit=1)
        assert get.call_args.kwargs["params"]["apikey"] == "sekret"


def test_open_library_classifies_isbns_caps_subjects_and_takes_the_first_publisher():
    doc = {
        "title": " A Book ", "key": "/works/OL1W", "isbn": ["0-306-40615-2", "978 0 306 40615 7", "123"],
        "publisher": ["First Press", "Second Press"], "language": ["eng", "fre"],
        "subject": [f"s{i}" for i in range(15)], "first_publish_year": 1999, "author_name": ["Ann", " "],
    }
    with patch("prismarium.integrations.sources.openlibrary.requests.get") as get:
        get.return_value = _json_response({"docs": [doc]})
        book = OpenLibrarySource().search("q", limit=1).books[0]
        assert book.title == "A Book"
        assert book.isbn_10 == "0306406152" and book.isbn_13 == "9780306406157"
        assert book.publisher == "First Press"
        assert book.language == "eng"
        assert len(book.subjects) == 10
        assert book.published_date == "1999"
        assert book.url == "https://openlibrary.org/works/OL1W"
        assert book.authors == ["Ann"]


def test_google_books_reads_isbns_cover_and_falls_back_to_a_search_url():
    item = {"id": "x", "volumeInfo": {
        "title": "G Book", "industryIdentifiers": [
            {"type": "ISBN_10", "identifier": "1111111111"}, {"type": "ISBN_13", "identifier": "2222222222222"}, {"type": "OTHER", "identifier": "z"},
        ],
        "imageLinks": {"smallThumbnail": "http://small"},
    }}
    with patch("prismarium.integrations.sources.googlebooks.requests.get") as get:
        get.return_value = _json_response({"items": [item]})
        book = GoogleBooksSource().search("q", limit=1).books[0]
        assert (book.isbn_10, book.isbn_13) == ("1111111111", "2222222222222")
        assert book.cover_url == "http://small"
        assert book.url == "https://books.google.com/books?q=G%20Book"


def test_google_books_skips_an_item_without_volume_info():
    with patch("prismarium.integrations.sources.googlebooks.requests.get") as get:
        get.return_value = _json_response({"items": [{"id": "x"}, {"id": "y", "volumeInfo": {"title": "Kept"}}]})
        books = GoogleBooksSource().search("q", limit=2).books
        assert [b.title for b in books] == ["Kept"]
