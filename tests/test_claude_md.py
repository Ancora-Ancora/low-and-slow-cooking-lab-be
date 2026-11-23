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
