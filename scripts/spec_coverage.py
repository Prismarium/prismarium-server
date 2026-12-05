"""Measure how much of the code the specifications cover, and how much of each specification is tested.

Writes docs/dev/spec-coverage.md. Run `python scripts/spec_coverage.py` to regenerate it, or with
`--check` to fail when the committed report is out of date.

Surface coverage (what the specs mention):
  routes      a route's path appears in a code span of some spec
  config keys a configuration field's dotted name appears in a code span of some spec, or its field name
              appears in a spec that also names its section
  modules     a spec lists the module on its `Modules:` line (a spec says which files it describes; a
              module no spec claims is uncovered, and a claimed module that does not exist is an error)

Requirement coverage (what the specs' own Acceptance tables say):
  tested      the row names a test and does not say "untested"
  partial     the row names a test and also says part of it is untested
  untested    the row says "untested" (or "none found") and names no test

A name appearing in a spec shows the spec talks about it, not that the spec describes it well.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.unit.docs.helpers import normalize_path, real_routes  # noqa: E402

SPECS_DIR = REPO / "docs" / "dev" / "specs"
REPORT = REPO / "docs" / "dev" / "spec-coverage.md"
CODE_SPAN = re.compile(r"`([^`\n]+)`")


def spec_files() -> list[Path]:
    return sorted(p for p in SPECS_DIR.glob("*.md") if p.name != "README.md")


def code_spans(path: Path) -> list[str]:
    return CODE_SPAN.findall(path.read_text(encoding="utf-8"))


def route_paths(spans: list[str]) -> set[str]:
    found = set()
    for span in spans:
        for m in re.finditer(r"(/[A-Za-z0-9_{}<>\-./]*)", span):
            raw = m.group(1).rstrip("/.")
            if len(raw) > 1:
                found.add(normalize_path(raw))
    return found


def config_fields() -> list[tuple[str, str]]:
    """(dotted key, section) for every leaf field of the configuration model."""
    from pydantic import BaseModel
    from prismarium.utils.config import PrismariumConfig

    leaves: list[tuple[str, str]] = []

    def walk(model: type[BaseModel], prefix: str) -> None:
        for name, field in model.model_fields.items():
            dotted = f"{prefix}{name}"
            annotation = field.annotation
            nested = annotation if isinstance(annotation, type) and issubclass(annotation, BaseModel) else None
            if nested is not None:
                walk(nested, f"{dotted}.")
            else:
                leaves.append((dotted, prefix.rstrip(".")))

    walk(PrismariumConfig, "")
    return leaves


def modules() -> list[str]:
    root = REPO / "prismarium"
    return sorted(
        str(p.relative_to(root))
        for p in root.rglob("*.py")
        if "schemas" not in p.parts and (p.name != "__init__.py" or p.stat().st_size > 0)
    )


def claimed_modules(spec_text: str) -> list[str]:
    """The modules named on a spec's `- **Modules:**` line (which may continue on indented lines)."""
    m = re.search(r"^- \*\*Modules:\*\*(.*?)(?=^- \*\*|^## |\Z)", spec_text, re.S | re.M)
    return CODE_SPAN.findall(m.group(1)) if m else []


def acceptance_rows(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^## Acceptance\s*$(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not m:
        return []
    rows = []
    for line in m.group(1).splitlines():
        if line.startswith("|") and not re.match(r"^\|\s*-", line) and not re.match(r"^\|\s*(Requirement|Item)", line):
            rows.append(line)
    return rows


def classify(row: str) -> str:
    cells = [c.strip() for c in row.strip().strip("|").split("|", 1)]
    result = cells[1] if len(cells) > 1 else ""
    has_test = "`" in re.sub(r"\*\*untested\*\*", "", result)
    says_untested = "untested" in result.lower() or "none found" in result.lower()
    if says_untested and has_test:
        return "partial"
    if says_untested:
        return "untested"
    return "tested"


def build() -> str:
    specs = spec_files()
    spans = {p: code_spans(p) for p in specs}
    all_spans = [s for v in spans.values() for s in v]
    text = {p: p.read_text(encoding="utf-8") for p in specs}

    # routes
    mentioned = route_paths(all_spans)
    routes = sorted(real_routes(), key=lambda t: (t[1], t[0]))
    by_path: dict[str, list[str]] = {}
    for method, path in routes:
        by_path.setdefault(path, []).append(method)
    covered_paths = [p for p in by_path if p in mentioned]
    missing_paths = [p for p in by_path if p not in mentioned]

    # config keys
    fields = config_fields()
    covered_keys, missing_keys = [], []
    for dotted, section in fields:
        name = dotted.split(".")[-1]
        hit = any(dotted in s for s in all_spans)
        if not hit and section:
            hit = any(
                (f"[{section}]" in text[p] or f"`{section}`" in text[p] or f"{section}." in text[p])
                and f"`{name}`" in text[p]
                for p in specs
            )
        (covered_keys if hit else missing_keys).append(dotted)

    # modules
    mods = modules()
    claimed: dict[str, list[str]] = {}
    unknown: list[tuple[str, str]] = []
    for p in specs:
        for rel in claimed_modules(text[p]):
            claimed.setdefault(rel, []).append(p.stem)
            if rel not in mods:
                unknown.append((p.stem, rel))
    covered_mods = [m for m in mods if m in claimed]
    missing_mods = [m for m in mods if m not in claimed]
    if unknown:
        raise SystemExit("specs claim modules that do not exist: " + ", ".join(f"{a}: {b}" for a, b in unknown))

    # requirements
    per_spec = []
    totals = {"tested": 0, "partial": 0, "untested": 0}
    for p in specs:
        counts = {"tested": 0, "partial": 0, "untested": 0}
        for row in acceptance_rows(p):
            counts[classify(row)] += 1
        n = sum(counts.values())
        if n:
            per_spec.append((p.stem, n, counts))
            for k in totals:
                totals[k] += counts[k]

    # requirements: every numbered requirement must appear in an Acceptance row
    no_row: list[str] = []
    n_requirements = 0
    for p in specs:
        defined = re.findall(r"^- \*\*(R\d+)\.\*\*", text[p], re.M)
        if not defined:
            continue
        in_rows = set()
        for row in acceptance_rows(p):
            first = row.strip().strip("|").split("|", 1)[0]
            in_rows.update(re.findall(r"R\d+", first))
        n_requirements += len(defined)
        no_row += [f"{p.stem} {r}" for r in defined if r not in in_rows]

    def pct(a: int, b: int) -> str:
        return f"{a}/{b} ({100 * a // b if b else 0}%)"

    out = []
    out.append("# Specification coverage\n")
    out.append(
        "How much of the code the [specifications](specs/README.md) cover, measured the way test coverage is: a count of "
        "what exists against what the specs account for. Generated by `scripts/spec_coverage.py`; a test fails when this "
        "page is out of date.\n"
    )
    out.append(
        "A name appearing in a spec shows that the spec talks about it, not that it describes it well. "
        "These numbers say where to look next, not that the covered part is finished.\n"
    )
    out.append("## Summary\n")
    out.append("| Measure | Covered |")
    out.append("|---|---|")
    out.append(f"| Routes (by path) | {pct(len(covered_paths), len(by_path))} |")
    out.append(f"| Configuration keys | {pct(len(covered_keys), len(fields))} |")
    out.append(f"| Modules | {pct(len(covered_mods), len(mods))} |")
    n_req = sum(totals.values())
    out.append(f"| Acceptance rows with a test (fully) | {pct(totals['tested'], n_req)} |")
    out.append(f"| Acceptance rows with a test (partly) | {pct(totals['partial'], n_req)} |")
    out.append(f"| Acceptance rows with no test | {pct(totals['untested'], n_req)} |")
    out.append(f"| Requirements with an Acceptance row | {pct(n_requirements - len(no_row), n_requirements)} |")
    out.append("")
    out.append("## Requirements and their tests, by specification\n")
    out.append("| Spec | Rows | Tested | Partly | Untested |")
    out.append("|---|---|---|---|---|")
    for stem, n, c in per_spec:
        out.append(f"| [{stem}](specs/{stem}.md) | {n} | {c['tested']} | {c['partial']} | {c['untested']} |")
    out.append("")
    out.append(
        "A row groups related requirements, so these are rows of the Acceptance tables, not individual requirements. "
        "Specs written before the Acceptance format (chat, chat session graph) are not included.\n"
    )

    def section(title: str, items: list[str], note: str = "") -> None:
        out.append(f"## {title}\n")
        if note:
            out.append(note + "\n")
        if items:
            for it in items:
                out.append(f"- `{it}`")
        else:
            out.append("None.")
        out.append("")

    route_lines = [f"{'/'.join(by_path[p])} {p}" for p in missing_paths]
    section("Requirements with no Acceptance row", no_row, "Each numbered requirement needs a row that names its test or says it has none.")
    section("Routes no spec mentions", route_lines, "Method-agnostic: a route counts as covered when its path appears in a spec.")
    section("Configuration keys no spec mentions", missing_keys, "The [configuration reference](../wiki/reference/configuration.md) documents every key for users; this lists keys no behavior spec relies on.")
    section("Modules no spec mentions", missing_mods)
    return "\n".join(out).rstrip() + "\n"


def main() -> int:
    report = build()
    if "--check" in sys.argv:
        current = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
        if current != report:
            print("docs/dev/spec-coverage.md is out of date: run python scripts/spec_coverage.py")
            return 1
        return 0
    REPORT.write_text(report, encoding="utf-8")
    print(f"wrote {REPORT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
