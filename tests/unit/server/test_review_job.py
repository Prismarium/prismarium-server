"""A literature review as a background job: its status, where its report goes, and what the job reports back."""
import time
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from prismarium.server import app as app_module
from prismarium.services.vault import VaultService
from prismarium.storage.models.agent_models import CoordinatorResult, PipelineMetadata

client = TestClient(app_module.app, client=("127.0.0.1", 12345))


def _result(success=True, output_file="out.md", errors=None, analyzed=3, authors=7):
    return CoordinatorResult(
        success=success, papers_analyzed=analyzed, authors_found=authors, output_file=output_file,
        total_duration=0.1, pipeline_metadata=PipelineMetadata(), errors=errors or [],
    )


@pytest.fixture
def ran(monkeypatch, tmp_path):
    """Run a review synchronously against a stand-in coordinator; returns (job, review_config)."""
    vault = VaultService(vault_root=tmp_path / "vault")
    vault.ensure_dirs()
    monkeypatch.setattr(app_module, "_vault", vault)
    monkeypatch.setattr(app_module, "_jobs", {})

    def go(request, result):
        coordinator = MagicMock()
        coordinator.run_review.return_value = result
        monkeypatch.setattr(app_module, "PrismariumCoordinator", lambda: coordinator)
        app_module._jobs["j"] = {"status": "pending", "papers_analyzed": 0, "authors_found": 0,
                                 "output_file": "", "content_html": "", "errors": []}
        app_module._run_review("j", app_module.ReviewRequest(**request))
        config = coordinator.run_review.call_args.args[0] if coordinator.run_review.called else None
        return app_module._jobs["j"], config

    return go


# ── starting and polling ─────────────────────────────────────────────────────

def test_starting_a_review_answers_202_with_a_pending_job_that_can_be_polled(monkeypatch):
    submitted = []
    monkeypatch.setattr(app_module, "_jobs", {})
    monkeypatch.setattr(app_module._executor, "submit", lambda fn, *a: submitted.append(a))
    r = client.post("/review", json={"topic": "graphs"})
    assert r.status_code == 202 and r.json()["status"] == "pending"
    job_id = r.json()["job_id"]
    assert submitted[0][0] == job_id
    polled = client.get(f"/review/{job_id}").json()
    assert polled["status"] == "pending" and polled["job_id"] == job_id and polled["errors"] == []


def test_polling_an_unknown_job_is_404():
    assert client.get("/review/no-such-job").status_code == 404


# ── the configuration a job is given ─────────────────────────────────────────

def test_sources_and_limit_default_to_the_search_configuration(ran, monkeypatch):
    from prismarium.utils.config import PrismariumConfig

    cfg = PrismariumConfig(search={"sources": ["arxiv", "pubmed"], "default_limit": 7})
    monkeypatch.setattr("prismarium.utils.config.ConfigLoader._load_config", lambda self: cfg)
    _, config = ran({"topic": "t"}, _result())
    assert config["sources"] == ["arxiv", "pubmed"] and config["limit"] == 7


def test_a_request_can_name_its_own_sources_and_limit(ran):
    _, config = ran({"topic": "t", "sources": ["openlibrary"], "limit": 2}, _result())
    assert config["sources"] == ["openlibrary"] and config["limit"] == 2


def test_the_report_file_is_named_from_the_topic_inside_the_output_directory(ran, monkeypatch):
    from prismarium.utils.config import PrismariumConfig

    cfg = PrismariumConfig(output={"directory": "/srv/reviews"})
    monkeypatch.setattr("prismarium.utils.config.ConfigLoader._load_config", lambda self: cfg)
    _, config = ran({"topic": "deep learning / vision"}, _result())
    assert config["output_file"] == "/srv/reviews/literature_review_deep_learning___vision.md"


# ── what the job reports ─────────────────────────────────────────────────────

def test_a_successful_review_is_done_with_its_counts_and_the_report_as_html(ran, tmp_path):
    report = tmp_path / "report.md"
    report.write_text("# Findings\n\nThe result.")
    job, _ = ran({"topic": "t"}, _result(output_file=str(report)))
    assert job["status"] == "done" and (job["papers_analyzed"], job["authors_found"]) == (3, 7)
    assert job["output_file"] == str(report) and "Findings" in job["content_html"]


def test_a_report_that_cannot_be_rendered_leaves_the_html_empty_and_the_job_done(ran, tmp_path):
    job, _ = ran({"topic": "t"}, _result(output_file=str(tmp_path / "never-written.md")))
    assert job["status"] == "done" and job["content_html"] == ""


def test_a_failed_review_is_an_error_with_the_coordinators_messages(ran):
    job, _ = ran({"topic": "t"}, _result(success=False, errors=["No papers found for the given query"]))
    assert job["status"] == "error" and job["errors"] == ["No papers found for the given query"]


def test_an_exception_anywhere_in_the_job_becomes_an_error(ran, monkeypatch):
    app_module._jobs["j"] = {"status": "pending", "errors": []}
    monkeypatch.setattr(app_module, "PrismariumCoordinator", MagicMock(side_effect=RuntimeError("could not start")))
    app_module._run_review("j", app_module.ReviewRequest(topic="t"))
    assert app_module._jobs["j"]["status"] == "error" and "could not start" in app_module._jobs["j"]["errors"][0]


def test_a_review_request_ignores_the_removed_zotero_only_key(monkeypatch):
    submitted = []
    monkeypatch.setattr(app_module, "_jobs", {})
    monkeypatch.setattr(app_module._executor, "submit", lambda fn, *a: submitted.append(a))
    r = client.post("/review", json={"topic": "graphs", "zotero_only": True})
    assert r.status_code == 202 and submitted[0][1].topic == "graphs"
    assert "zotero_only" not in app_module.ReviewRequest.model_fields
    assert "zotero_only" not in client.get("/openapi.json").text
