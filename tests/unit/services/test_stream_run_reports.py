"""What a stream run reports and keeps: for each paper it accepts a summary and why the paper matches the stream's
query, and a record of the whole run on disk.

The real AnalysisAgent, search result models, Zotero models and vault are used. Only what is outside the program is
replaced: the language model call (`ChatLLM.complete`), the search sources, the Zotero network client and the
configuration file.
"""
from unittest.mock import MagicMock, patch

import pytest

from prismarium.integrations.zotero import ZoteroClient
from prismarium.services.chat_llm import ChatLLM
from prismarium.services.stream_runner import run_stream
from prismarium.services.vault import VaultService
from prismarium.storage.models.agent_models import PaperMetadata, SearchResult
from prismarium.server.streams_routes import StreamScheduler
from prismarium.storage.models.vault_models import AcceptedPaper, RejectedPaper, StreamRunRecord
from prismarium.storage.models.zotero_models import ZoteroCollection, ZoteroCreator, ZoteroItem
from prismarium.utils.config import AnalysisConfig, LLMConfig, SearchConfig

QUERY = "graph neural networks for molecules"


class _Model:
    """The language model: answers each kind of question the stream run asks, and keeps what it was asked."""

    def __init__(self, gate="1", verdict="RELEVANT", reasoning="It studies the same topic.", summary="A summary."):
        self.gate, self.verdict, self.reasoning, self.summary = gate, verdict, reasoning, summary
        self.calls = []

    def complete(self, messages, **kwargs):
        prompt = messages[0]["content"]
        self.calls.append((prompt, kwargs))
        if "Which items are relevant" in prompt:
            return self.gate
        if "semantically relevant" in prompt:
            if self.verdict is None:
                return None
            return f"RELEVANCE: {self.verdict}\nCONFIDENCE: HIGH\nREASONING: {self.reasoning}"
        if "concise summary" in prompt:
            return self.summary
        raise AssertionError(f"unexpected prompt: {prompt[:80]}")

    def asked(self, fragment):
        return [(p, kw) for p, kw in self.calls if fragment in p]


def _internet_paper(title="Graph neural networks for molecules", abstract="We predict molecular properties."):
    return PaperMetadata(
        title=title, authors=["Ada Lovelace", "Alan Turing"], abstract=abstract, source="arxiv",
        url="https://arxiv.org/abs/1", doi="10.1/abc",
    )


def _library_item(key="LIB1", title="Neural graph networks for molecules", abstract="Graph convolutions for chemistry."):
    return ZoteroItem(
        key=key, item_type="journalArticle", title=title, abstract_note=abstract,
        creators=[ZoteroCreator(creator_type="author", first_name="Grace", last_name="Hopper")],
        url="https://example.org/fp",
    )


def _zotero(library_items=()):
    z = MagicMock(spec=ZoteroClient)
    z.is_available.return_value = True
    z.ensure_collection.return_value = ZoteroCollection(key="COLL", name="Stream")
    z.get_collection_items.return_value = []
    z.search_items.return_value = list(library_items)
    z.find_by_identifier.return_value = None
    z.add_paper.side_effect = lambda paper: _library_item(key="NEW1", title=paper.title, abstract=paper.abstract)
    return z


@pytest.fixture
def vault(tmp_path):
    v = VaultService(tmp_path)
    v.ensure_dirs()
    return v


def _stubs(model, internet_papers=(), summary_length="medium", preflight=("arxiv",)):
    search = MagicMock()
    search.preflight.return_value = list(preflight)
    search.search.return_value = SearchResult(
        papers=list(internet_papers), total_found=len(internet_papers), sources_searched=["arxiv"], query=QUERY,
    )
    loader = MagicMock()
    loader.return_value.get_search_config.return_value = SearchConfig(sources=["arxiv"], default_limit=10)
    loader.return_value.get_analysis_config.return_value = AnalysisConfig(summary_length=summary_length)
    llm = LLMConfig(provider="ollama", model="qwen2.5:7b-32k", host="localhost:11434")
    return (
        patch("prismarium.agents.search_agent.SearchAgent", return_value=search),
        patch("prismarium.utils.config.ConfigLoader", loader),
        patch("prismarium.agents.analysis_agent.config.get_llm_config", return_value=llm),
        patch.object(ChatLLM, "complete", new=lambda self, messages, **kw: model.complete(messages, **kw)),
    )


def _run(vault, zotero, model, internet_papers=(), summary_length="medium", force=True, preflight=("arxiv",),
         next_update=None):
    stream = vault.create_stream(title="Molecules", query=QUERY)
    if next_update:
        vault.save_stream(stream.slug, next_update=next_update)
    p1, p2, p3, p4 = _stubs(model, internet_papers, summary_length, preflight)
    with p1, p2, p3, p4:
        return run_stream(stream.slug, vault, zotero, force=force)


def _records(vault, slug="molecules"):
    folder = vault.root / ".vault-files" / "stream-runs" / slug
    return sorted(folder.glob("*.json")) if folder.exists() else []


def test_an_accepted_internet_paper_is_reported_with_a_summary_and_a_reason(vault):
    model = _Model(reasoning="It applies message passing to molecules.", summary="Predicts molecular properties.")
    result = _run(vault, _zotero(), model, [_internet_paper()])

    assert result.papers_saved == 1
    assert result.accepted == [AcceptedPaper(
        key="NEW1", title="Graph neural networks for molecules", authors=["Ada Lovelace", "Alan Turing"],
        url="https://arxiv.org/abs/1", summary="Predicts molecular properties.",
        reason="It applies message passing to molecules.",
    )]


def test_an_accepted_library_item_is_reported_the_same_way(vault):
    model = _Model(reasoning="Convolutions on molecular graphs.", summary="Graph convolutions for chemistry, briefly.")
    result = _run(vault, _zotero([_library_item()]), model)

    assert result.papers_saved == 1
    assert result.accepted == [AcceptedPaper(
        key="LIB1", title="Neural graph networks for molecules", authors=["Grace Hopper"], url="https://example.org/fp",
        summary="Graph convolutions for chemistry, briefly.", reason="Convolutions on molecular graphs.",
    )]


def test_the_model_is_asked_about_the_stream_query_and_the_papers_title_and_abstract(vault):
    model = _Model()
    _run(vault, _zotero(), model, [_internet_paper()])

    (reason_prompt, _), = model.asked("semantically relevant")
    (summary_prompt, _), = model.asked("concise summary")
    for prompt in (reason_prompt, summary_prompt):
        assert "Graph neural networks for molecules" in prompt and "We predict molecular properties." in prompt
    assert QUERY in reason_prompt


def test_a_paper_the_gate_rejects_is_not_reported_and_the_model_is_not_asked_about_it_again(vault):
    model = _Model(gate="none")
    result = _run(vault, _zotero(), model, [_internet_paper()])

    assert result.papers_saved == 0 and result.papers_skipped_llm == 1
    assert result.accepted == []
    assert model.asked("semantically relevant") == [] and model.asked("concise summary") == []


@pytest.mark.parametrize("length,asks_for,max_tokens", [
    ("short", "one sentence", 100),
    ("medium", "2-3 sentences", 200),
    ("long", "4-6 sentences", 350),
    ("detailed", "7-10 sentences", 600),
])
def test_the_summary_is_as_long_as_analysis_summary_length_asks(vault, length, asks_for, max_tokens):
    model = _Model()
    _run(vault, _zotero(), model, [_internet_paper()], summary_length=length)

    (prompt, kwargs), = model.asked("concise summary")
    assert asks_for in prompt and kwargs["max_tokens"] == max_tokens


def test_a_model_that_gives_no_summary_and_no_reason_still_gets_the_paper_reported_and_saved(vault):
    model = _Model(verdict=None, summary=None)
    result = _run(vault, _zotero(), model, [_internet_paper()])

    assert result.papers_saved == 1 and result.errors == []
    assert [(a.title, a.summary, a.reason) for a in result.accepted] == [("Graph neural networks for molecules", "", "")]


def test_a_second_opinion_that_the_paper_is_not_relevant_leaves_the_reason_empty_and_the_paper_accepted(vault):
    model = _Model(verdict="NOT_RELEVANT", reasoning="It is about something else.")
    result = _run(vault, _zotero(), model, [_internet_paper()])

    assert result.papers_saved == 1
    assert result.accepted[0].reason == "" and result.accepted[0].summary == "A summary."


def test_a_paper_without_an_abstract_is_reported_without_asking_for_a_summary(vault):
    model = _Model()
    result = _run(vault, _zotero(), model, [_internet_paper(abstract="")])

    assert result.accepted[0].summary == "" and result.accepted[0].reason == "It studies the same topic."
    assert model.asked("concise summary") == []


def test_a_paper_that_could_not_be_added_to_the_collection_is_not_reported(vault):
    model = _Model()
    zotero = _zotero()
    zotero.add_item_to_collection.side_effect = RuntimeError("zotero is down")
    result = _run(vault, zotero, model, [_internet_paper()])

    assert result.papers_saved == 0 and result.accepted == []
    assert any("zotero is down" in e for e in result.errors)
    assert model.asked("concise summary") == []


def test_a_run_writes_a_record_of_what_it_did_with_the_accepted_and_the_rejected_papers(vault):
    first = _internet_paper()
    second = _internet_paper(title="Graph neural networks for molecules in chemistry")
    result = _run(vault, _zotero(), _Model(gate="1"), [first, second])

    (path,) = _records(vault)
    record = StreamRunRecord.model_validate_json(path.read_text(encoding="utf-8"))
    assert (record.slug, record.query, record.forced, record.schema_version) == ("molecules", QUERY, True, 1)
    assert record.started_at <= record.finished_at
    assert record.result == result and [a.title for a in record.result.accepted] == [first.title]
    assert record.rejected == [RejectedPaper(title=second.title, url="https://arxiv.org/abs/1")]


def test_a_run_that_stops_because_no_source_answers_is_recorded_too(vault):
    result = _run(vault, _zotero(), _Model(), [_internet_paper()], preflight=())

    (path,) = _records(vault)
    record = StreamRunRecord.model_validate_json(path.read_text(encoding="utf-8"))
    assert record.result == result and "all sources failed preflight" in record.result.errors[0]


def test_a_run_that_is_not_due_writes_no_record(vault):
    from datetime import datetime, timedelta
    _run(vault, _zotero(), _Model(), [_internet_paper()], force=False, next_update=datetime.now() + timedelta(days=1))

    assert _records(vault) == []


def test_every_run_gets_its_own_file_and_the_earlier_ones_are_left_as_they_were(vault):
    zotero = _zotero()
    _run(vault, zotero, _Model(), [_internet_paper()])
    (first,) = _records(vault)
    before = first.read_text(encoding="utf-8")

    p1, p2, p3, p4 = _stubs(_Model(), [_internet_paper()])
    with p1, p2, p3, p4:
        run_stream("molecules", vault, zotero, force=True)

    assert len(_records(vault)) == 2 and first.read_text(encoding="utf-8") == before


def test_deleting_a_stream_keeps_its_records(vault):
    _run(vault, _zotero(), _Model(), [_internet_paper()])
    vault.delete_stream("molecules")

    assert len(_records(vault)) == 1


def test_a_record_that_cannot_be_written_is_an_error_in_the_result_and_does_not_fail_the_run(vault):
    blocker = vault.root / ".vault-files" / "stream-runs"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("a file where the folder should be")

    result = _run(vault, _zotero(), _Model(), [_internet_paper()])

    assert result.papers_saved == 1 and [a.key for a in result.accepted] == ["NEW1"]
    assert any(e.startswith("run record not saved") for e in result.errors)


def test_a_scheduled_run_keeps_its_accepted_papers_in_a_record(vault):
    vault.create_stream(title="Molecules", query=QUERY)
    p1, p2, p3, p4 = _stubs(_Model(summary="Scheduled summary."), [_internet_paper()])
    scheduler = StreamScheduler(lambda: vault, lambda: _zotero(), lambda *a, **kw: None)
    with p1, p2, p3, p4:
        scheduler._tick()

    (path,) = _records(vault)
    record = StreamRunRecord.model_validate_json(path.read_text(encoding="utf-8"))
    assert record.forced is False
    assert [(a.title, a.summary) for a in record.result.accepted] == [(_internet_paper().title, "Scheduled summary.")]
