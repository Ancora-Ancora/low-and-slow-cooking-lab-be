import json
from pathlib import Path

from fastapi import FastAPI

from low_and_slow_be.main import create_app

SNAPSHOT_PATH = Path(__file__).resolve().parents[2] / "openapi.json"


def render(app: FastAPI) -> str:
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    SNAPSHOT_PATH.write_text(render(create_app()))


if __name__ == "__main__":
    main()
