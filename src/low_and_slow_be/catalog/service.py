import uuid
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from low_and_slow_be.accounts.models import User
from low_and_slow_be.catalog import models as m
from low_and_slow_be.catalog import repository, schemas
from low_and_slow_be.catalog.keys import name_key, search_key
from low_and_slow_be.cooks import repository as cooks_repository
from low_and_slow_be.core.clock import utcnow
from low_and_slow_be.core.errors import Conflict, ExistingRef, Forbidden, NotFound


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


def cut_details(db: Session, user: User, cut_ids: list[str]) -> dict[str, schemas.CutDetail]:
    """The visible cuts among `cut_ids` with their chart, in one query per kind of data."""
    rows = list(repository.cuts_by_id(db, user.id, cut_ids).values())
    charts = repository.charts_by_id(db, user.id, [r.chart_id for r in rows])
    rows = [r for r in rows if r.chart_id in charts]
    chart_of = {r.id: r.chart_id for r in rows}
    details: dict[str, schemas.CutDetail] = {}
    for cut in _cuts(db, rows):
        chart, animal, style = charts[chart_of[cut.id]]
        details[cut.id] = schemas.CutDetail(
            **cut.model_dump(),
            chart=schemas.CutChart(id=chart.id, animal=_animal_ref(animal), style=_style(style)),
        )
    return details


def get_cut(db: Session, user: User, cut_id: str) -> schemas.CutDetail:
    detail = cut_details(db, user, [cut_id]).get(cut_id)
    if detail is None:
        raise NotFound("Cut not found")
    return detail


def search(db: Session, user: User, q: str) -> schemas.SearchResult:
    """Animals and cuts whose name or synonym contains `q` (trimmed, 1..60 characters)."""
    skey = search_key(q)
    if not skey:  # only combining marks: LIKE '%%' would match everything
        return schemas.SearchResult(exact=False, animals=[], cuts=[])
    animals = repository.search_animals(db, user.id, skey)
    cut_rows = repository.search_cuts(db, user.id, skey)
    cuts = {c.id: c for c in _cuts(db, cut_rows)}
    chart_ids = {r.chart_id for r in cut_rows}
    charts = {
        chart.id: schemas.CutChart(id=chart.id, animal=_animal_ref(animal), style=_style(style))
        for chart_id in chart_ids
        if (found := repository.chart_with_style(db, user.id, chart_id))
        for chart, animal, style in [found]
    }
    return schemas.SearchResult(
        exact=repository.has_exact_name(db, user.id, name_key(q)),
        animals=[_animal_ref(a) for a in animals],
        cuts=[
            schemas.CutDetail(**cuts[r.id].model_dump(), chart=charts[r.chart_id])
            for r in cut_rows
            if r.chart_id in charts
        ],
    )


def _name_key_row(name: str, user: User, **target: str) -> m.NameKey:
    return m.NameKey(
        **target, owner_id=user.id, name_key=name_key(name), search_key=search_key(name)
    )


def add_animal(db: Session, user: User, name: str, now: datetime | None = None) -> schemas.Animal:
    """Add a custom animal with its single chart (no style, no cuts). `name` is trimmed."""
    existing = repository.find_duplicate_animal(db, user.id, name_key(name))
    if existing is not None:
        raise Conflict(
            "An animal with this name already exists",
            existing=ExistingRef(kind="animal", id=existing),
        )
    animal = m.Animal(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        name_it=name,
        name_en=name,
        position=None,
        created_at=now or utcnow(),
    )
    db.add(animal)
    db.flush()
    chart = m.ButcherChart(
        id=str(uuid.uuid4()), animal_id=animal.id, style_id=None, owner_id=user.id
    )
    db.add(chart)
    db.add(_name_key_row(name, user, animal_id=animal.id))
    db.flush()
    return schemas.Animal(
        **_animal_ref(animal).model_dump(), charts=[schemas.ChartRef(id=chart.id, style=None)]
    )


def add_cut(
    db: Session, user: User, chart_id: str, name: str, now: datetime | None = None
) -> schemas.CutDetail:
    """Add a custom cut to a visible chart, numbered after the chart's highest number."""
    if repository.chart_with_style(db, user.id, chart_id) is None:
        raise NotFound("Chart not found")
    # Take the counter-row lock first: it serialises this user's adds to the chart, so a
    # double submit sees the first cut and gets a 409 (its counter increment rolls back).
    number = repository.next_cut_number(db, chart_id, user.id)
    existing = repository.find_duplicate_cut(db, user.id, chart_id, name_key(name))
    if existing is not None:
        raise Conflict(
            "A cut with this name already exists in this chart",
            existing=ExistingRef(kind="cut", id=existing),
        )
    cut = m.Cut(
        id=str(uuid.uuid4()),
        chart_id=chart_id,
        owner_id=user.id,
        number=number,
        name_it=name,
        name_en=name,
        has_area=False,
        created_at=now or utcnow(),
    )
    db.add(cut)
    db.flush()
    db.add(_name_key_row(name, user, cut_id=cut.id, chart_id=chart_id))
    db.flush()
    return get_cut(db, user, cut.id)


def _own_animal(db: Session, user: User, animal_id: str) -> m.Animal:
    row = repository.animal(db, user.id, animal_id)
    if row is None:
        raise NotFound("Animal not found")
    if row.owner_id is None:
        raise Forbidden("Catalog animals cannot be changed")
    return row


def _own_cut(db: Session, user: User, cut_id: str) -> m.Cut:
    row = repository.cut(db, user.id, cut_id)
    if row is None:
        raise NotFound("Cut not found")
    if row.owner_id is None:
        raise Forbidden("Catalog cuts cannot be changed")
    return row


def rename_animal(db: Session, user: User, animal_id: str, name: str) -> schemas.Animal:
    """Rename a custom animal; its own name never counts as a duplicate."""
    row = _own_animal(db, user, animal_id)
    existing = repository.find_duplicate_animal(db, user.id, name_key(name), exclude_id=row.id)
    if existing is not None:
        raise Conflict(
            "An animal with this name already exists",
            existing=ExistingRef(kind="animal", id=existing),
        )
    row.name_it = name
    row.name_en = name
    db.execute(delete(m.NameKey).where(m.NameKey.animal_id == row.id))
    db.add(_name_key_row(name, user, animal_id=row.id))
    db.flush()
    charts = [
        schemas.ChartRef(id=chart.id, style=_style(style))
        for chart, style in repository.charts_with_styles(db, user.id)
        if chart.animal_id == row.id
    ]
    return schemas.Animal(**_animal_ref(row).model_dump(), charts=charts)


def rename_cut(db: Session, user: User, cut_id: str, name: str) -> schemas.CutDetail:
    """Rename a custom cut (number unchanged); its own name never counts as a duplicate."""
    row = _own_cut(db, user, cut_id)
    existing = repository.find_duplicate_cut(
        db, user.id, row.chart_id, name_key(name), exclude_id=row.id
    )
    if existing is not None:
        raise Conflict(
            "A cut with this name already exists in this chart",
            existing=ExistingRef(kind="cut", id=existing),
        )
    row.name_it = name
    row.name_en = name
    db.execute(delete(m.NameKey).where(m.NameKey.cut_id == row.id))
    db.add(_name_key_row(name, user, cut_id=row.id, chart_id=row.chart_id))
    db.flush()
    return get_cut(db, user, row.id)


def _refuse_if_cooked(db: Session, user: User, cut_ids: list[str]) -> None:
    in_use = cooks_repository.count_for_cuts(db, user.id, cut_ids)
    if in_use:
        raise Conflict("Used by cooks", cooks_in_use=in_use)


def delete_animal(db: Session, user: User, animal_id: str) -> None:
    """Delete a custom animal; the database cascades its chart, cuts, name keys and counters."""
    row = _own_animal(db, user, animal_id)
    cut_ids = list(
        db.scalars(select(m.Cut.id).join(m.ButcherChart).where(m.ButcherChart.animal_id == row.id))
    )
    _refuse_if_cooked(db, user, cut_ids)
    db.execute(delete(m.Animal).where(m.Animal.id == row.id))
    db.expire_all()


def delete_cut(db: Session, user: User, cut_id: str) -> None:
    """Delete a custom cut. The chart's counter stays, so its number is never reused."""
    row = _own_cut(db, user, cut_id)
    _refuse_if_cooked(db, user, [row.id])
    db.execute(delete(m.Cut).where(m.Cut.id == row.id))
    db.expire_all()
