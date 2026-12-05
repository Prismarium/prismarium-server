"""Parts of the review pipeline's contract (docs/dev/specs/literature-review.md) that the coordinator tests, which
replace the agents, do not reach: how a relevance answer is read, how a paper is summarized, and what the report
contains."""
from unittest.mock import patch

import pytest

from prismarium.agents.analysis_agent import AnalysisAgent
from prismarium.agents.report_agent import ReportAgent
from prismarium.storage.models.agent_models import AnalysisResult, PaperMetadata, PaperSummary


@pytest.fixture
def agent():
    return AnalysisAgent()


def _answer(level="RELEVANT", confidence="HIGH"):
    return f"RELEVANCE: {level}\nCONFIDENCE: {confidence}\nREASONING: because"


# ── reading a relevance answer ───────────────────────────────────────────────

@pytest.mark.parametrize("level,kept", [
    ("HIGHLY_RELEVANT", True), ("RELEVANT", True), ("SOMEWHAT_RELEVANT", True), ("NOT_RELEVANT", False),
])
def test_the_first_three_levels_keep_a_paper_and_the_fourth_discards_it(agent, level, kept):
    with patch.object(agent, "_call_llm", return_value=_answer(level)):
        result = agent.assess_relevance("A title", "An abstract", "topic")
    assert result.is_relevant is kept and result.relevance_level == level


def test_a_model_that_gives_no_answer_discards_the_paper_as_unknown(agent):
    with patch.object(agent, "_call_llm", return_value=None):
        result = agent.assess_relevance("A title", "An abstract", "topic")
    assert result.is_relevant is False and result.relevance_level == "UNKNOWN"


def test_a_call_that_raises_discards_the_paper_instead_of_raising(agent):
    with patch.object(agent, "_call_llm", side_effect=RuntimeError("backend exploded")):
        result = agent.assess_relevance("A title", "An abstract", "topic")
    assert result.is_relevant is False and "backend exploded" in result.reasoning


def test_an_answer_with_no_recognizable_level_counts_as_not_relevant(agent):
    with patch.object(agent, "_call_llm", return_value="I think it is interesting."):
        result = agent.assess_relevance("A title", "An abstract", "topic")
    assert result.is_relevant is False and result.relevance_level == "NOT_RELEVANT"


def test_the_prompt_names_the_topic_the_title_and_the_abstract(agent):
    with patch.object(agent, "_call_llm", return_value=_answer()) as call:
        agent.assess_relevance("Graph Nets", "We study graphs.", "network science")
    prompt = call.call_args.args[0]
    assert "network science" in prompt and "Graph Nets" in prompt and "We study graphs." in prompt


# ── summarizing a paper ──────────────────────────────────────────────────────

def _paper(abstract):
    return PaperMetadata(title="T", authors=["A"], abstract=abstract, source="arxiv", url="https://x/1")


def test_the_models_summary_is_used_when_it_gives_one(agent):
    with patch.object(agent, "_get_ollama_summary", return_value="A model-written summary."):
        summary = agent._summarize_paper(_paper("The abstract."))
    assert summary.summary == "A model-written summary." and summary.analysis_confidence == 0.8


def test_without_a_model_summary_the_abstract_is_used(agent):
    with patch.object(agent, "_get_ollama_summary", return_value=""):
        summary = agent._summarize_paper(_paper("Short abstract."))
    assert summary.summary == "Short abstract." and summary.analysis_confidence == 0.5


def test_a_long_abstract_is_cut_to_500_characters_with_an_ellipsis(agent):
    with patch.object(agent, "_get_ollama_summary", return_value=""):
        summary = agent._summarize_paper(_paper("x" * 800))
    assert summary.summary == "x" * 500 + "..."


def test_analysis_counts_papers_and_distinct_authors(agent):
    papers = [
        PaperMetadata(title="One", authors=["A", "B"], abstract="a", source="s", url="u1"),
        PaperMetadata(title="Two", authors=["B", "C"], abstract="a", source="s", url="u2"),
    ]
    with patch.object(agent, "_get_ollama_summary", return_value=""):
        result = agent.analyze(papers)
    assert (result.total_papers, result.author_count, len(result.summaries)) == (2, 3, 2)


# ── the report ───────────────────────────────────────────────────────────────

def _analysis(n_authors=7):
    summaries = [
        PaperSummary(
            title="First Paper", authors=["Ann", "Bo"], abstract="abs", summary="It does a thing.",
            key_findings=["finding one", "finding two"], methodology="A method.", url="https://e/1",
            analysis_confidence=0.8,
        ),
        PaperSummary(title="Second Paper", authors=[], abstract="abs", summary="Other.", url="https://e/2", analysis_confidence=0.5),
    ]
    return AnalysisResult(
        summaries=summaries, author_count=n_authors, total_papers=2, avg_processing_time=1.5,
        top_authors=[f"Author {i}" for i in range(n_authors)],
    )


def test_the_report_has_the_sections_a_reader_expects():
    report = ReportAgent().generate(_analysis(), {"topic": "graph theory", "sources": ["arxiv", "pubmed"]})
    text = report.content
    assert text.startswith("# Literature Review: graph theory")
    for heading in ("## Executive Summary", "## Methodology", "## Papers Analyzed",
                    "## Top Contributing Authors", "## Analysis Summary"):
        assert heading in text
    assert "**Search Query**: graph theory" in text and "arxiv, pubmed" in text
    assert "### 1. First Paper" in text and "### 2. Second Paper" in text
    assert "**Authors:** Ann, Bo" in text and "**Authors:** Unknown Authors" in text
    assert "- finding one" in text and "**Methodology:** A method." in text
    assert "connectedpapers.com/search?q=First%20Paper" in text or "connectedpapers.com/search?q=First" in text
    assert "**Analysis Confidence:** 80.0%" in text


def test_the_report_lists_only_the_top_five_authors():
    text = ReportAgent().generate(_analysis(), {"topic": "t"}).content
    listed = text.split("## Top Contributing Authors")[1].split("##")[0]
    assert listed.count("- Author") == 5 and "Author 5" not in listed


def test_the_report_carries_a_bibliography_with_at_most_three_authors_then_et_al():
    summaries = [PaperSummary(title="Big Team", authors=["A", "B", "C", "D"], abstract="a", summary="s", url="https://e/x", analysis_confidence=0.5)]
    report = ReportAgent().generate(AnalysisResult(summaries=summaries, author_count=4, total_papers=1, avg_processing_time=1.0), {"topic": "t"})
    assert report.bibliography == ["A, B, C et al.. Big Team. https://e/x"]


def test_a_research_directory_is_appended_only_when_asked_for():
    agent = ReportAgent()
    assert "## Research Directory" not in agent.generate(_analysis(), {"topic": "t"}).content
    assert "## Research Directory" in agent.generate(_analysis(), {"topic": "t", "include_authors": True}).content
