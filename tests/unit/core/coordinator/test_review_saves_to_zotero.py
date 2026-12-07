"""A review with auto-save switched on, run against a real ZoteroAgent and ZoteroClient with only pyzotero replaced
by an in-memory library."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from prismarium.coordinator import PrismariumCoordinator
from prismarium.utils.config import ConfigLoader
from tests.unit.core.coordinator.conftest import CoordinatorTestBase


class _Library:
    """What pyzotero's Zotero object does, in memory."""

    def __init__(self, items=()):
        self._items = {i["key"]: i for i in items}
        self._collections = {}
        self._n = 0

    def _key(self, prefix):
        self._n += 1
        return f"{prefix}{self._n}"

    def everything(self, result): return result
    def collections(self, **k): return list(self._collections.values())
    def items(self, **k): return list(self._items.values())

    def create_collections(self, templates):
        out = {}
        for i, t in enumerate(templates):
            key = self._key("C")
            self._collections[key] = {"key": key, "version": 1, "data": {"key": key, "name": t["name"]}}
            out[str(i)] = self._collections[key]
        return {"successful": out}

    def create_items(self, items):
        key = self._key("I")
        self._items[key] = {"key": key, "version": 1, "data": {**items[0], "key": key, "collections": []}}
        return {"successful": {"0": {"key": key}}}

    def item(self, key): return self._items[key]

    def addto_collection(self, collection_key, item):
        self._items[item["key"]]["data"]["collections"].append(collection_key)


def _config(directory, **zotero):
    path = Path(directory) / "c.toml"
    lines = ["[sources.zotero]", "enabled = true", 'api_key = "k"', 'library_id = "1"', "auto_save_papers = true"]
    lines += [f"{k} = {v!r}".replace("'", '"') if isinstance(v, str) else f"{k} = {v}" for k, v in zotero.items()]
    path.write_text("\n".join(lines) + "\n")
    return ConfigLoader(path)


class TestReviewAutoSave(CoordinatorTestBase):
    def _coordinator(self, directory, library, **zotero):
        cfg = _config(directory, **zotero)
        with patch("prismarium.coordinator.config", cfg):
            coordinator = PrismariumCoordinator(debug=False)
            coordinator.zotero_agent.client._client = library
        coordinator.analysis_agent.assess_relevance = self.coordinator.analysis_agent.assess_relevance
        self.cfg = cfg
        return coordinator

    def _run(self, coordinator, topic="neural networks"):
        report = Mock(content="# Report")
        with patch("prismarium.coordinator.config", self.cfg), \
             patch.object(coordinator.search_agent, "search", return_value=self.sample_search_result), \
             patch.object(coordinator.analysis_agent, "analyze", return_value=self.sample_analysis_result), \
             patch.object(coordinator.report_agent, "generate", return_value=report):
            with tempfile.TemporaryDirectory() as out:
                return coordinator.run_review(
                    {"topic": topic, "sources": ["arxiv"], "limit": 10, "output_file": str(Path(out) / "r.md")})

    def test_the_switch_in_the_configuration_builds_the_agent(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNotNone(self._coordinator(d, _Library()).zotero_agent)

    def test_with_the_switch_off_there_is_no_agent_and_nothing_is_saved(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.toml"
            path.write_text('[sources.zotero]\nenabled = true\napi_key = "k"\nlibrary_id = "1"\n')
            with patch("prismarium.coordinator.config", ConfigLoader(path)):
                self.assertIsNone(PrismariumCoordinator(debug=False).zotero_agent)

    def test_a_review_saves_its_kept_papers_into_a_collection_named_for_the_topic(self):
        for p in self.sample_papers:
            p.confidence_score = 0.9
        library = _Library()
        with tempfile.TemporaryDirectory() as d:
            result = self._run(self._coordinator(d, library))
        self.assertTrue(result.success, result.errors)
        self.assertEqual(result.pipeline_metadata.saved_to_zotero, len(library._items))
        self.assertGreater(len(library._items), 0)
        names = {c["data"]["name"] for c in library._collections.values()}
        self.assertEqual(names, {"neural networks"})
        (collection_key,) = library._collections
        for item in library._items.values():
            self.assertEqual(item["data"]["collections"], [collection_key])
            self.assertIn({"tag": "Prismarium-Discovery"}, item["data"]["tags"])

    def test_papers_below_the_configured_confidence_are_not_saved(self):
        for p in self.sample_papers:
            p.confidence_score = 0.4
        library = _Library()
        with tempfile.TemporaryDirectory() as d:
            result = self._run(self._coordinator(d, library, min_confidence_for_save=0.5))
        self.assertTrue(result.success, result.errors)
        self.assertEqual(len(library._items), 0)
        self.assertEqual(result.pipeline_metadata.saved_to_zotero, 0)

    def test_a_lower_configured_confidence_lets_the_same_papers_through(self):
        for p in self.sample_papers:
            p.confidence_score = 0.4
        library = _Library()
        with tempfile.TemporaryDirectory() as d:
            self._run(self._coordinator(d, library, min_confidence_for_save=0.3))
        self.assertGreater(len(library._items), 0)

    def test_an_empty_topic_saves_into_the_configured_collection(self):
        for p in self.sample_papers:
            p.confidence_score = 0.9
        library = _Library()
        with tempfile.TemporaryDirectory() as d:
            self._run(self._coordinator(d, library, auto_save_collection="My Finds"), topic="")
        self.assertEqual({c["data"]["name"] for c in library._collections.values()}, {"My Finds"})


class TestSearchSetsTheConfidenceTheSaveReads(unittest.TestCase):
    def test_a_paper_that_passes_the_search_carries_its_confidence_score(self):
        from tests.unit.agents.test_search_agent_contract import _FakeSource, _agent, _paper

        result = _agent([_FakeSource("arxiv", papers=[_paper("A Perfectly Good Paper")])]).search("q", ["arxiv"], 5)
        self.assertEqual(len(result.papers), 1)
        self.assertIsNotNone(result.papers[0].confidence_score)
        self.assertGreaterEqual(result.papers[0].confidence_score, 0.5)
