import pytest
from alembic import command
from conftest import alembic_config
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from low_and_slow_be.catalog.keys import name_key, search_key
from low_and_slow_be.catalog.models import (
    Animal,
    ButcherChart,
    ButcheryStyle,
    Cut,
    CutPart,
    CutSynonym,
    NameKey,
)

CHART_COUNTS = {
    "beef-american": 31,
    "beef-italian": 29,
    "pork-american": 27,
    "pork-italian": 24,
    "lamb-american": 17,
    "lamb-italian": 14,
    "chicken-american": 14,
    "chicken-italian": 13,
}


def chart_cuts(db: Session, chart_id: str) -> list[Cut]:
    return list(db.scalars(select(Cut).where(Cut.chart_id == chart_id).order_by(Cut.number)))


@pytest.mark.parametrize("chart_id", list(CHART_COUNTS))
def test_numbers_have_no_gaps_and_areas_come_first(db_session, chart_id):
    cuts = chart_cuts(db_session, chart_id)
    assert [c.number for c in cuts] == list(range(1, len(cuts) + 1))
    flags = [c.has_area for c in cuts]
    assert flags == sorted(flags, reverse=True)


def test_every_name_in_both_languages(db_session):
    rows = [
        *db_session.scalars(select(Animal)),
        *db_session.scalars(select(ButcheryStyle)),
        *db_session.scalars(select(Cut)),
    ]
    assert rows
    for row in rows:
        assert row.name_it.strip(), row.id
        assert row.name_en.strip(), row.id


def test_punta_di_petto_has_brisket_as_english_synonym(db_session):
    cut = db_session.get(Cut, "beef-italian-7")
    assert cut is not None and cut.name_it == "Punta di petto"
    synonyms = db_session.scalars(
        select(CutSynonym.synonym).where(CutSynonym.cut_id == cut.id, CutSynonym.language == "en")
    ).all()
    assert "brisket" in synonyms


@pytest.mark.parametrize(("chart_id", "count"), list(CHART_COUNTS.items()))
def test_counts(db_session, chart_id, count):
    assert len(chart_cuts(db_session, chart_id)) == count


@pytest.mark.parametrize("chart_id", list(CHART_COUNTS))
def test_cut_names_are_unique_within_a_chart(db_session, chart_id):
    seen: dict[str, int] = {}
    for cut in chart_cuts(db_session, chart_id):
        for name in (cut.name_it, cut.name_en):
            key = name_key(name)
            assert seen.setdefault(key, cut.number) == cut.number, (name, cut.number)


@pytest.mark.parametrize("chart_id", list(CHART_COUNTS))
def test_synonyms_are_single_names(db_session, chart_id):
    synonyms = db_session.scalars(
        select(CutSynonym.synonym)
        .join(Cut, Cut.id == CutSynonym.cut_id)
        .where(Cut.chart_id == chart_id)
    ).all()
    assert not [s for s in synonyms if ";" in s or "," in s or " or " in s]


@pytest.mark.parametrize("chart_id", ["chicken-italian", "chicken-american"])
def test_order_areas_composites_offal_whole(db_session, chart_id):
    cuts = chart_cuts(db_session, chart_id)
    parts_of = {
        part.cut_id
        for part in db_session.scalars(select(CutPart))
        if part.cut_id.startswith(chart_id)
    }
    composites = [c for c in cuts if c.id in parts_of]
    assert composites
    areas = [c for c in cuts if c.has_area]
    others = [c for c in cuts if not c.has_area and c.id not in parts_of]
    assert [c.number for c in cuts] == [c.number for c in [*areas, *composites, *others]]
    assert cuts[-1].name_en == "Whole chicken"
    assert all(not c.has_area for c in composites)


def test_composites_have_area_parts_in_their_chart(db_session):
    parts = list(db_session.scalars(select(CutPart)))
    by_composite: dict[str, list[str]] = {}
    for part in parts:
        by_composite.setdefault(part.cut_id, []).append(part.part_id)
    assert by_composite
    for composite_id, part_ids in by_composite.items():
        composite = db_session.get(Cut, composite_id)
        assert composite is not None and not composite.has_area
        assert len(part_ids) >= 2, composite_id
        for part_id in part_ids:
            part = db_session.get(Cut, part_id)
            assert part is not None
            assert part.chart_id == composite.chart_id, part_id
            assert part.has_area, part_id


def test_chicken_composite_parts(db_session):
    def parts(chart: str, number: int) -> set[int]:
        ids = db_session.scalars(
            select(CutPart.part_id).where(CutPart.cut_id == f"{chart}-{number}")
        )
        return {int(i.rsplit("-", 1)[1]) for i in ids}

    assert parts("chicken-italian", 7) == {5, 6}
    assert parts("chicken-italian", 8) == {1, 2, 3, 4, 5, 6}
    assert parts("chicken-american", 8) == {6, 7}
    assert parts("chicken-american", 9) == {3, 4}
    assert parts("chicken-american", 10) == {1, 2, 3, 4, 5, 6, 7}


def test_name_keys_match_keys_module(db_session):
    rows = list(db_session.scalars(select(NameKey).where(NameKey.owner_id.is_(None))))
    assert rows
    for row in rows:
        assert row.name_key and row.search_key
    texts: dict[tuple[str, str | None], set[str]] = {}
    for animal in db_session.scalars(select(Animal).where(Animal.owner_id.is_(None))):
        texts[(animal.id, None)] = {animal.name_it, animal.name_en}
    for cut in db_session.scalars(select(Cut).where(Cut.owner_id.is_(None))):
        names = {cut.name_it, cut.name_en}
        names |= set(
            db_session.scalars(select(CutSynonym.synonym).where(CutSynonym.cut_id == cut.id))
        )
        texts[(cut.id, cut.chart_id)] = names
    for row in rows:
        owner = row.animal_id if row.cut_id is None else row.cut_id
        names = next(v for (key, _), v in texts.items() if key == owner)
        assert any(name_key(n) == row.name_key and search_key(n) == row.search_key for n in names)
    for (owner, _), names in texts.items():
        stored = {r.name_key for r in rows if owner in (r.animal_id, r.cut_id)}
        assert stored == {name_key(n) for n in names}, owner


def test_catalog_after_migrating_empty_database(db_engine: Engine):
    with db_engine.begin() as conn:
        config = alembic_config(conn)
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        with Session(bind=conn) as session:
            charts = set(session.scalars(select(ButcherChart.id)))
    assert charts == set(CHART_COUNTS)


@pytest.mark.parametrize("chart_id", ["chicken-italian", "chicken-american"])
def test_whole_chicken_has_pollo_synonym(db_session, chart_id):
    last = chart_cuts(db_session, chart_id)[-1]
    synonyms = db_session.scalars(
        select(CutSynonym.synonym).where(CutSynonym.cut_id == last.id, CutSynonym.language == "it")
    ).all()
    assert "pollo" in synonyms
