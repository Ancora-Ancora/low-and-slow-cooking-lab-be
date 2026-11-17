import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from low_and_slow_be.catalog.keys import name_key
from low_and_slow_be.catalog.models import Animal, ButcheryStyle, Cut, CutSynonym

CHART_COUNTS = {
    "beef-american": 31,
    "beef-italian": 29,
    "pork-american": 27,
    "pork-italian": 24,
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
