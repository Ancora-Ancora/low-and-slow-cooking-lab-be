from sqlalchemy.orm import Session

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog import models as m
from low_and_slow_be.catalog import repository, schemas
from low_and_slow_be.core.errors import NotFound


def _style(row: m.ButcheryStyle | None) -> schemas.Style | None:
    if row is None:
        return None
    return schemas.Style(id=row.id, names=schemas.Names(it=row.name_it, en=row.name_en))


def _animal_ref(row: m.Animal) -> schemas.AnimalRef:
    return schemas.AnimalRef(
        id=row.id,
        names=schemas.Names(it=row.name_it, en=row.name_en),
        custom=row.owner_id is not None,
    )


def _cuts(db: Session, rows: list[m.Cut]) -> list[schemas.Cut]:
    ids = [r.id for r in rows]
    syns = repository.synonyms(db, ids)
    parts = repository.parts(db, ids)
    return [
        schemas.Cut(
            id=r.id,
            number=r.number,
            names=schemas.Names(it=r.name_it, en=r.name_en),
            synonyms=schemas.Synonyms(**syns.get(r.id, {"it": [], "en": []})),
            custom=r.owner_id is not None,
            has_area=r.has_area,
            parts=parts.get(r.id, []),
        )
        for r in rows
    ]


def list_animals(db: Session, user: User) -> list[schemas.Animal]:
    charts_by_animal: dict[str, list[schemas.ChartRef]] = {}
    for chart, style in repository.charts_with_styles(db, user.id):
        charts_by_animal.setdefault(chart.animal_id, []).append(
            schemas.ChartRef(id=chart.id, style=_style(style))
        )
    return [
        schemas.Animal(**_animal_ref(a).model_dump(), charts=charts_by_animal.get(a.id, []))
        for a in repository.animals(db, user.id)
    ]


def get_chart(db: Session, user: User, chart_id: str) -> schemas.Chart:
    found = repository.chart_with_style(db, user.id, chart_id)
    if found is None:
        raise NotFound("Chart not found")
    chart, animal, style = found
    return schemas.Chart(
        id=chart.id,
        animal=_animal_ref(animal),
        style=_style(style),
        cuts=_cuts(db, repository.chart_cuts(db, user.id, chart.id)),
    )


def get_cut(db: Session, user: User, cut_id: str) -> schemas.CutDetail:
    row = repository.cut(db, user.id, cut_id)
    found = repository.chart_with_style(db, user.id, row.chart_id) if row else None
    if row is None or found is None:
        raise NotFound("Cut not found")
    chart, animal, style = found
    (cut,) = _cuts(db, [row])
    return schemas.CutDetail(
        **cut.model_dump(),
        chart=schemas.CutChart(id=chart.id, animal=_animal_ref(animal), style=_style(style)),
    )
