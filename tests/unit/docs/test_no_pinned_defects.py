"""A known defect is recorded in docs/dev/suspected-bugs.md and fixed; it is not pinned by a passing test whose name
says the broken behavior is current (see CONTRIBUTING.md, "Test through the real wiring")."""
from tests.unit.docs.helpers import REPO


def test_no_test_is_named_as_pinning_the_current_behavior_of_a_defect():
    offenders = []
    for path in (REPO / "tests").rglob("test_*.py"):
        if path == __file__:
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("def test_") and "_currently_" in line:
                offenders.append(f"{path.relative_to(REPO)}: {line.split('(')[0][4:]}")
    assert offenders == [], "pinned defects (fix them, or list them in suspected-bugs.md):\n" + "\n".join(offenders)
