"""catalog beef american chart

Revision ID: d95bf2a4d27b
Revises: dcf4f4bea973
Create Date: 2026-11-18 09:00:00.000000

Data transcribed from docs/research/2026-11-17-meat-cuts-italian-american.md in the
orchestrator repo. Cut ids are `<chart>-<number>`; catalog rows have `owner_id` NULL.
"""

import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d95bf2a4d27b"
down_revision: str | Sequence[str] | None = "dcf4f4bea973"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHART_ID = "beef-american"
ANIMAL_ID = "beef"
STYLE_ID = "american"

ANIMALS = {
    "beef": ("Manzo", "Beef", 1),
    "pork": ("Maiale", "Pork", 2),
    "lamb": ("Agnello", "Lamb", 3),
    "chicken": ("Pollo", "Chicken", 4),
}
STYLES = {
    "italian": ("Italiano", "Italian", 1),
    "american": ("Americano", "American", 2),
}

# (number, name_it, name_en, has_area, synonyms_it, synonyms_en)
CUTS: list[tuple[int, str, str, bool, list[str], list[str]]] = [
    (1, "Collo", "Chuck neck", True, [], ["neck roast"]),
    (2, "Chuck roll", "Chuck roll", True, [], ["chuck eye roll", "Denver cut"]),
    (
        3,
        "Copertina di spalla",
        "Top blade",
        True,
        ["copertina", "cappello del prete"],
        ["flat iron steak", "top blade steak"],
    ),
    (4, "Fesone di spalla", "Shoulder clod", True, [], ["clod", "arm roast"]),
    (5, "Costine di chuck", "Chuck short ribs", True, ["costine", "costolette"], ["chuck flanken"]),
    (6, "Brisket", "Brisket", True, ["punta di petto"], ["packer brisket", "flat", "point"]),
    (7, "Geretto anteriore", "Foreshank", True, ["stinco", "ossobuco"], ["shank cross-cut"]),
    (8, "Costata / reale", "Rib", True, ["costata"], ["prime rib", "ribeye roll", "rib roast"]),
    (9, "Costine", "Plate short ribs", True, ["costolette"], ["short ribs", "dino ribs"]),
    (
        10,
        "Pancia",
        "Short plate, skirt steak",
        True,
        ["lombetti"],
        ["outside skirt", "inside skirt"],
    ),
    (
        11,
        "Controfiletto",
        "Strip loin",
        True,
        ["roast-beef"],
        ["New York strip", "Kansas City strip"],
    ),
    (12, "Filetto", "Tenderloin", True, [], ["filet mignon", "fillet"]),
    (13, "Scamone", "Top sirloin butt", True, [], ["top sirloin"]),
    (14, "Codone di scamone", "Top sirloin cap", True, [], ["picanha", "coulotte", "rump cap"]),
    (15, "Tri-tip", "Tri-tip", True, [], ["triangle", "bottom sirloin tri-tip"]),
    (16, "Bavetta / pancia", "Flank steak", True, ["bavetta", "bavetta di pancia"], ["flank"]),
    (17, "Onglet", "Hanging tender", True, ["lombatello"], ["hanger steak", "onglet", "pillar"]),
    (18, "Fesa interna", "Top round", True, ["fesa", "rosa", "scannello"], ["inside round"]),
    (19, "Noce", "Knuckle", True, [], ["sirloin tip"]),
    (
        20,
        "Fesa esterna",
        "Bottom round, outside flat",
        True,
        ["sottofesa"],
        ["outside round", "gooseneck"],
    ),
    (21, "Girello di coscia", "Eye of round", True, ["girello", "magatello"], ["eye round"]),
    (22, "Geretto posteriore", "Hindshank", True, ["stinco", "ossobuco"], ["shank cross-cut"]),
    (23, "Lingua", "Tongue", False, [], ["beef tongue"]),
    (24, "Guancia", "Cheek meat", False, ["guanciale di manzo"], ["beef cheeks"]),
    (25, "Coda", "Oxtail", False, [], []),
    (26, "Trippa", "Honeycomb tripe", False, ["cuffia", "busecca"], ["tripe"]),
    (27, "Fegato", "Liver", False, [], ["beef liver"]),
    (28, "Cuore", "Heart", False, [], ["beef heart"]),
    (29, "Rognone", "Kidney", False, ["rene"], ["beef kidney"]),
    (30, "Animelle", "Sweetbreads", False, [], []),
    (31, "Carcassa intera", "Whole carcass", False, ["mezzena"], ["side"]),
]


# Private copies of low_and_slow_be.catalog.keys: a migration must not import application code.


def _name_key(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in folded if not ch.isspace())


def _search_key(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", _name_key(text))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _keys(text: str) -> dict[str, str]:
    return {"name_key": _name_key(text), "search_key": _search_key(text)}


def upgrade() -> None:
    bind = op.get_bind()
    animal_it, animal_en, animal_position = ANIMALS[ANIMAL_ID]
    style_it, style_en, style_position = STYLES[STYLE_ID]

    bind.execute(
        sa.text(
            "INSERT INTO butchery_styles (id, name_it, name_en, position) "
            "VALUES (:id, :name_it, :name_en, :position) ON CONFLICT DO NOTHING"
        ),
        {"id": STYLE_ID, "name_it": style_it, "name_en": style_en, "position": style_position},
    )
    bind.execute(
        sa.text(
            "INSERT INTO animals (id, owner_id, name_it, name_en, position, created_at) "
            "VALUES (:id, NULL, :name_it, :name_en, :position, now()) ON CONFLICT DO NOTHING"
        ),
        {"id": ANIMAL_ID, "name_it": animal_it, "name_en": animal_en, "position": animal_position},
    )
    has_keys = bind.execute(
        sa.text("SELECT 1 FROM name_keys WHERE animal_id = :id"), {"id": ANIMAL_ID}
    ).first()
    if has_keys is None:
        bind.execute(
            sa.text(
                "INSERT INTO name_keys (animal_id, name_key, search_key) "
                "VALUES (:animal_id, :name_key, :search_key)"
            ),
            [
                {"animal_id": ANIMAL_ID, **_keys(name)}
                for name in dict.fromkeys([animal_it, animal_en])
            ],
        )

    bind.execute(
        sa.text(
            "INSERT INTO butcher_charts (id, animal_id, style_id, owner_id) "
            "VALUES (:id, :animal_id, :style_id, NULL)"
        ),
        {"id": CHART_ID, "animal_id": ANIMAL_ID, "style_id": STYLE_ID},
    )

    cut_rows, synonym_rows, key_rows = [], [], []
    for number, name_it, name_en, has_area, synonyms_it, synonyms_en in CUTS:
        cut_id = f"{CHART_ID}-{number}"
        cut_rows.append(
            {
                "id": cut_id,
                "chart_id": CHART_ID,
                "number": number,
                "name_it": name_it,
                "name_en": name_en,
                "has_area": has_area,
            }
        )
        synonym_rows += [{"cut_id": cut_id, "language": "it", "synonym": s} for s in synonyms_it]
        synonym_rows += [{"cut_id": cut_id, "language": "en", "synonym": s} for s in synonyms_en]
        names = [name_it, name_en, *synonyms_it, *synonyms_en]
        seen: set[str] = set()
        for name in names:
            keys = _keys(name)
            if keys["name_key"] in seen:
                continue
            seen.add(keys["name_key"])
            key_rows.append({"cut_id": cut_id, "chart_id": CHART_ID, **keys})

    bind.execute(
        sa.text(
            "INSERT INTO cuts (id, chart_id, owner_id, number, name_it, name_en, has_area, "
            "created_at) VALUES (:id, :chart_id, NULL, :number, :name_it, :name_en, :has_area, "
            "now())"
        ),
        cut_rows,
    )
    bind.execute(
        sa.text(
            "INSERT INTO cut_synonyms (cut_id, language, synonym) "
            "VALUES (:cut_id, :language, :synonym)"
        ),
        synonym_rows,
    )
    bind.execute(
        sa.text(
            "INSERT INTO name_keys (cut_id, chart_id, name_key, search_key) "
            "VALUES (:cut_id, :chart_id, :name_key, :search_key)"
        ),
        key_rows,
    )


def downgrade() -> None:
    bind = op.get_bind()
    # Cuts, synonyms, parts and the cuts' name_keys go with the chart (ON DELETE CASCADE).
    bind.execute(sa.text("DELETE FROM butcher_charts WHERE id = :id"), {"id": CHART_ID})
    bind.execute(
        sa.text(
            "DELETE FROM animals WHERE id = :id "
            "AND NOT EXISTS (SELECT 1 FROM butcher_charts WHERE animal_id = :id)"
        ),
        {"id": ANIMAL_ID},
    )
    bind.execute(
        sa.text(
            "DELETE FROM butchery_styles WHERE id = :id "
            "AND NOT EXISTS (SELECT 1 FROM butcher_charts WHERE style_id = :id)"
        ),
        {"id": STYLE_ID},
    )
