"""Unit tests for GET /maintenance/deduplicate/{job_id} -- particularly the
job-store type check, since _jobs is shared with /review (whose entries are
plain dicts, not DedupJobState). Passing a review job_id to this endpoint
must 404, not raise AttributeError from job.model_dump() on a dict.
"""
from unittest.mock import MagicMock

import pytest

from fastapi.testclient import TestClient

from prismarium.server.app import DedupJobState, _run_deduplicate, app
from prismarium.storage.models.zotero_models import ZoteroCreator, ZoteroItem

client = TestClient(app, client=("127.0.0.1", 12345))


def _item(key, doi):
    return ZoteroItem(
        key=key, item_type="journalArticle", title=f"Paper {key}",
        creators=[ZoteroCreator(creator_type="author", name="A")],
        doi=doi, tags=[], collections=[],
    )


def test_unknown_job_id_returns_404():
    resp = client.get("/maintenance/deduplicate/does-not-exist")
    assert resp.status_code == 404


def test_review_job_id_returns_404_not_500(monkeypatch):
    import prismarium.server.app as app_mod
    # A /review job stores a plain dict, not DedupJobState -- passing its
    # job_id to the dedup-specific status route must 404 cleanly.
    monkeypatch.setitem(app_mod._jobs, "review-job-1", {"status": "pending", "papers_analyzed": 0})
    resp = client.get("/maintenance/deduplicate/review-job-1")
    assert resp.status_code == 404


def test_real_dedup_job_returns_its_state(monkeypatch):
    import prismarium.server.app as app_mod
    job = DedupJobState(status="done", dry_run=True, max_level=3, sensitivity="medium",
                         duplicates_found=2, items_deleted=0)
    monkeypatch.setitem(app_mod._jobs, "dedup-job-1", job)
    resp = client.get("/maintenance/deduplicate/dedup-job-1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["job_id"] == "dedup-job-1"
    assert body["status"] == "done"
    assert body["sensitivity"] == "medium"
    assert body["duplicates_found"] == 2


def test_run_deduplicate_does_not_count_failed_deletes_as_successful(monkeypatch):
    # Regression: delete_item() catches its own exceptions and returns
    # bool -- it never raises. items_deleted used to be incremented
    # unconditionally right after the call, so a False return (a real
    # failure) was silently counted as a successful deletion.
    import prismarium.server.app as app_mod

    dup_a, dup_b = _item("A", "10.1/x"), _item("B", "10.1/x")
    mock_zotero = MagicMock()
    mock_zotero.get_all_items.return_value = [dup_a, dup_b]
    mock_zotero.delete_item.return_value = False  # simulated failure, no exception
    monkeypatch.setattr(app_mod, "_zotero", mock_zotero)

    _run_deduplicate("job-x", dry_run=False, max_level=1, sensitivity="medium")

    job = app_mod._jobs["job-x"]
    assert job.duplicates_found == 1
    assert job.items_deleted == 0
    assert job.errors and "delete_item returned False" in job.errors[0]


# ── POST /maintenance/deduplicate ────────────────────────────────────────────

def _rich(key, doi=None, abstract=None, authors=0, version=0):
    return ZoteroItem(
        key=key, item_type="journalArticle", title="Same Title", abstract_note=abstract,
        creators=[ZoteroCreator(creator_type="author", name=f"A{i}") for i in range(authors)],
        doi=doi, tags=[], collections=[], version=version,
    )


@pytest.fixture
def submitted(monkeypatch):
    """Zotero configured; the background job is recorded instead of run."""
    import prismarium.server.app as app_mod

    zotero = MagicMock()
    zotero.is_available.return_value = True
    monkeypatch.setattr(app_mod, "_zotero", zotero)
    calls = []
    monkeypatch.setattr(app_mod._executor, "submit", lambda fn, *args: calls.append(args))
    return calls


def test_deduplicate_is_503_when_zotero_is_not_configured(monkeypatch):
    import prismarium.server.app as app_mod

    zotero = MagicMock()
    zotero.is_available.return_value = False
    monkeypatch.setattr(app_mod, "_zotero", zotero)
    assert client.post("/maintenance/deduplicate", params={"sensitivity": "low"}).status_code == 503


def test_deduplicate_rejects_a_sensitivity_outside_the_three_names(submitted):
    r = client.post("/maintenance/deduplicate", params={"sensitivity": "extreme"})
    assert r.status_code == 422 and "low, medium, or high" in r.json()["detail"]
    assert submitted == []


@pytest.mark.parametrize("level", [0, 6])
def test_deduplicate_max_level_must_be_between_1_and_5(submitted, level):
    assert client.post("/maintenance/deduplicate", params={"max_level": level, "sensitivity": "low"}).status_code == 422


def test_deduplicate_starts_a_background_job_with_the_given_options(submitted):
    r = client.post("/maintenance/deduplicate", params={"dry_run": "true", "max_level": 4, "sensitivity": "high"})
    assert r.status_code == 202
    assert r.json()["status"] == "running" and r.json()["job_id"]
    assert submitted == [(r.json()["job_id"], True, 4, "high")]


def test_deduplicate_defaults_to_level_3_and_a_real_run(submitted):
    client.post("/maintenance/deduplicate", params={"sensitivity": "medium"})
    assert submitted[0][1:] == (False, 3, "medium")


def test_deduplicate_without_a_sensitivity_uses_the_configured_one(submitted, tmp_path, monkeypatch):
    config = tmp_path / "c.toml"
    config.write_text('[analysis]\nnltk_dedup_sensitivity = "high"\n')
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(config))
    r = client.post("/maintenance/deduplicate")
    assert r.status_code == 202
    assert submitted == [(r.json()["job_id"], False, 3, "high")]


def test_deduplicate_without_a_sensitivity_and_with_no_configuration_uses_medium(submitted, tmp_path, monkeypatch):
    monkeypatch.setenv("PRISMARIUM_CONFIG", str(tmp_path / "does-not-exist.toml"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    assert client.post("/maintenance/deduplicate").status_code == 202
    assert submitted[0][3] == "medium"


# ── which duplicate is kept ──────────────────────────────────────────────────

def _run(monkeypatch, items, *, dry_run):
    import prismarium.server.app as app_mod

    zotero = MagicMock()
    zotero.get_all_items.return_value = items
    zotero.delete_item.return_value = True
    monkeypatch.setattr(app_mod, "_zotero", zotero)
    _run_deduplicate("job-keep", dry_run=dry_run, max_level=2, sensitivity="medium")
    return zotero, app_mod._jobs["job-keep"]


@pytest.mark.parametrize("items,kept", [
    ([_rich("bare"), _rich("with-abstract", abstract="x")], "with-abstract"),
    ([_rich("no-doi", abstract="x"), _rich("has-doi", abstract="x", doi="10.1/a")], "has-doi"),
    ([_rich("one-author", abstract="x", authors=1), _rich("three-authors", abstract="x", authors=3)], "three-authors"),
    ([_rich("v1", abstract="x", authors=1, version=1), _rich("v9", abstract="x", authors=1, version=9)], "v9"),
    ([_rich("abstract-only", abstract="x"), _rich("doi-and-authors", doi="10.1/a", authors=5, version=9)], "abstract-only"),
    ([_rich("many-authors", abstract="x", authors=3, version=1), _rich("new-version", abstract="x", authors=1, version=9)], "many-authors"),
])
def test_the_kept_duplicate_has_an_abstract_then_a_doi_then_the_most_authors_then_the_highest_version(monkeypatch, items, kept):
    zotero, job = _run(monkeypatch, items, dry_run=False)
    deleted = {c.args[0] for c in zotero.delete_item.call_args_list}
    assert deleted == {i.key for i in items} - {kept}
    assert job.items_deleted == 1


def test_a_dry_run_deletes_nothing_and_lists_what_it_would_delete_and_keep(monkeypatch):
    zotero, job = _run(monkeypatch, [_rich("drop"), _rich("keep", abstract="x")], dry_run=True)
    zotero.delete_item.assert_not_called()
    assert job.status == "done" and job.items_deleted == 0 and job.duplicates_found == 1
    entry = job.would_delete[0]
    assert (entry.key, entry.keep_key) == ("drop", "keep")


def test_a_failure_fetching_the_library_ends_the_job_with_an_error(monkeypatch):
    import prismarium.server.app as app_mod

    zotero = MagicMock()
    zotero.get_all_items.side_effect = RuntimeError("zotero down")
    monkeypatch.setattr(app_mod, "_zotero", zotero)
    _run_deduplicate("job-err", dry_run=False, max_level=3, sensitivity="medium")
    assert app_mod._jobs["job-err"].status == "error" and "zotero down" in app_mod._jobs["job-err"].errors[0]
