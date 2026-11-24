import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "low_and_slow_be"
PACKAGE = "low_and_slow_be"


def _feature_files() -> list[tuple[str, Path]]:
    return [
        (feature.name, path)
        for feature in sorted(SRC.iterdir())
        if feature.is_dir() and feature.name not in {"core", "__pycache__"}
        for path in sorted(feature.glob("*.py"))
    ]


def test_no_feature_imports_another_features_router():
    offenders = []
    for feature, path in _feature_files():
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.ImportFrom) or node.module is None:
                continue
            parts = node.module.split(".")
            if len(parts) == 3 and parts[0] == PACKAGE and parts[2] == "router":
                if parts[1] != feature:
                    offenders.append(f"{path.relative_to(SRC)} imports {node.module}")
            if node.module.startswith(f"{PACKAGE}.core"):
                for alias in node.names:
                    if alias.name.startswith("_"):
                        offenders.append(f"{path.relative_to(SRC)} imports private {alias.name}")
    assert offenders == []
