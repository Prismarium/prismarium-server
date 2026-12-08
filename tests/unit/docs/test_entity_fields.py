"""Drift test: the Fields table of each entity in docs/dev/data-models.md names exactly the
fields of the Pydantic model it describes. Fields shared by every vault node (VaultNodeBase)
are documented once, under "Common vault node fields", and may be left out of an entity's table."""
import re
from pathlib import Path

import pytest

from prismarium.storage.models import agent_models as A
from prismarium.storage.models import vault_models as V
from prismarium.storage.models import zotero_models as Z

DATA_MODELS = Path(__file__).resolve().parents[3] / "docs" / "dev" / "data-models.md"
COMMON = set(V.VaultNodeBase.model_fields)

# (entity, heading regex, model, may omit the common vault-node fields)
CASES = [
    ("Stream", r"^Fields$", V.Stream, True),
    ("Note", r"^Fields$", V.Note, True),
    ("Source", r"^Fields$", V.Source, True),
    ("Chat", r"^Fields$", V.Chat, True),
    ("Chat", r"^TurnNode fields$", V.TurnNode, False),
    ("Claim", r"^`CitedClaimNode`$", V.CitedClaimNode, False),
    ("Claim", r"^`InferenceNode`$", V.InferenceNode, False),
    ("ZoteroItem", r"^Fields$", Z.ZoteroItem, False),
    ("ZoteroCollection", r"^Fields$", Z.ZoteroCollection, False),
    ("PaperMetadata", r"^Fields$", A.PaperMetadata, False),
    ("PaperSummary", r"^Fields$", A.PaperSummary, False),
    ("LiteratureReviewReport", r"^Fields$", A.LiteratureReviewReport, False),
    ("LiteratureReviewReport", r"^ReportMetadata fields$", A.ReportMetadata, False),
    ("Citation", r"^Fields$", V.Citation, False),
    ("WikiLink", r"^Fields$", V.WikiLink, False),
    ("Transclusion", r"^Fields$", V.Transclusion, False),
]


def _documented_fields(entity: str, heading: str) -> set[str]:
    lines = DATA_MODELS.read_text(encoding="utf-8").splitlines()
    first = next((i for i, line in enumerate(lines) if line == f"### {entity}"), None)
    assert first is not None, f"data-models.md has no entity {entity!r}"
    end = next((i for i in range(first + 1, len(lines)) if lines[i].startswith("### ")), len(lines))
    section = lines[first + 1:end]
    start = next(
        (i for i, line in enumerate(section)
         if (m := re.match(r"^#{4,5} (.*)", line)) and re.search(heading, m.group(1))),
        None,
    )
    assert start is not None, f"{entity} in data-models.md has no heading matching {heading!r}"
    names: set[str] = set()
    in_table = False
    for line in section[start + 1:]:
        if line.startswith("|"):
            in_table = True
            first_cell = line.split("|")[1]
            names.update(re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", first_cell))
        elif in_table:
            break
    return names


@pytest.mark.parametrize("page,heading,model,omit_common", CASES, ids=lambda v: getattr(v, "__name__", str(v)))
def test_fields_table_matches_model(page, heading, model, omit_common):
    documented = _documented_fields(page, heading)
    actual = set(model.model_fields)
    aliases = {f.alias for f in model.model_fields.values() if f.alias}

    unknown = documented - actual - aliases
    assert not unknown, f"{page} in data-models.md documents fields {model.__name__} does not have: {sorted(unknown)}"

    required = actual - (COMMON if omit_common else set())
    missing = {n for n in required if n not in documented and model.model_fields[n].alias not in documented}
    assert not missing, f"{page} in data-models.md leaves out fields of {model.__name__}: {sorted(missing)}"
