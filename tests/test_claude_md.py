import re
from pathlib import Path

from fastapi.routing import APIRoute

from low_and_slow_be.cooks.router import cooks_router

CLAUDE_MD = Path(__file__).resolve().parents[1] / "CLAUDE.md"


def _layout_entry(package: str) -> str:
    """The Layout bullet that describes `src/low_and_slow_be/<package>/`."""
    marker = f"- `src/low_and_slow_be/{package}/`"
    return next(line for line in CLAUDE_MD.read_text().splitlines() if line.startswith(marker))


def test_layout_names_every_cooks_route():
    entry = _layout_entry("cooks")
    prefix = cooks_router.prefix
    missing = []
    for route in cooks_router.routes:
        assert isinstance(route, APIRoute)
        path = route.path.removeprefix(prefix) or '""'
        for method in route.methods:
            if f"{method} {path}" not in entry:
                missing.append(f"{method} {path}")
    assert sorted(missing) == []


def _section(title: str) -> str:
    """The text of the `## <title>` section of CLAUDE.md, up to the next `## `."""
    text = CLAUDE_MD.read_text()
    start = text.index(f"## {title}\n")
    end = text.find("\n## ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def test_ci_section_names_the_merge_gate():
    section = _section("CI")
    for needed in (
        "gh pr checks",
        "--watch",
        ".github/workflows/ci.yml",
        "merge the be pull request first",
        "gh run rerun",
    ):
        assert needed in section


def test_ci_section_describes_the_per_commit_concurrency_group():
    # ci.yml keys non-PR runs on github.sha: one group per commit, not one per run.
    section = _section("CI")
    assert "their own group" not in section
    assert "one group per commit" in section


def test_ci_section_runs_only_commands_that_commands_lists():
    # "the same commands as `## Commands`: `a`, `b`, ..." must be true of each one.
    listed = re.search(r"same commands as `## Commands`: (.*?)\.(?:\s|$)", _section("CI"))
    assert listed is not None
    quoted = re.findall(r"`([^`]+)`", listed.group(1))
    commands = [line.split("#")[0].strip() for line in _section("Commands").splitlines()]
    assert quoted
    assert [c for c in quoted if c not in commands] == []
