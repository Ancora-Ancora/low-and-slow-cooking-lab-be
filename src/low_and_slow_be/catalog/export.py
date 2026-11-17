import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from low_and_slow_be.catalog import repository
from low_and_slow_be.catalog.models import ButcherChart, Cut
from low_and_slow_be.core.db import get_engine

CATALOG_PATH = Path(__file__).resolve().parents[3] / "catalog.json"


def render(db: Session) -> str:
    """The catalog (rows without an owner) as JSON, for the fe to check its drawings."""
    charts = list(
        db.scalars(
            select(ButcherChart).where(ButcherChart.owner_id.is_(None)).order_by(ButcherChart.id)
        )
    )
    cuts = list(
        db.scalars(
            select(Cut).where(Cut.owner_id.is_(None)).order_by(Cut.chart_id, Cut.number, Cut.id)
        )
    )
    cut_ids = [c.id for c in cuts]
    synonyms = repository.synonyms(db, cut_ids)
    parts = repository.parts(db, cut_ids)
    empty = {"it": [], "en": []}
    cuts_by_chart: dict[str, list[dict]] = {}
    for c in cuts:
        cuts_by_chart.setdefault(c.chart_id, []).append(
            {
                "id": c.id,
                "number": c.number,
                "names": {"it": c.name_it, "en": c.name_en},
                "synonyms": synonyms.get(c.id, empty),
                "has_area": c.has_area,
                "parts": parts.get(c.id, []),
            }
        )
    data = {
        "charts": [
            {
                "id": ch.id,
                "animal": ch.animal_id,
                "style": ch.style_id,
                "cuts": cuts_by_chart.get(ch.id, []),
            }
            for ch in charts
        ]
    }
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def main() -> None:
    """Write catalog.json from the database named by DATABASE_URL (must be migrated to head)."""
    with sessionmaker(bind=get_engine())() as db:
        CATALOG_PATH.write_text(render(db))


if __name__ == "__main__":
    main()
