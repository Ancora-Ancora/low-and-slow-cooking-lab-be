"""catalog pork american chart

Revision ID: 5c6e15ba2bdd
Revises: 17720e7a269f
Create Date: 2026-11-18 09:00:00.000000

Data transcribed from docs/research/2026-11-17-meat-cuts-italian-american.md in the
orchestrator repo. Cut ids are `<chart>-<number>`; catalog rows have `owner_id` NULL.
"""

import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5c6e15ba2bdd"
down_revision: str | Sequence[str] | None = "17720e7a269f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHART_ID = "pork-american"
ANIMAL_ID = "pork"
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
    (1, "Guanciale", "Jowl", True, ["gola"], []),
    (
        2,
        "Coppa / capocollo",
        "Boston butt",
        True,
        ["coppa", "capocollo"],
        ["pork butt", "shoulder butt", "blade"],
    ),
    (3, "Spalla", "Picnic shoulder", True, [], ["picnic", "picnic ham"]),
    (4, "Stinco anteriore", "Front hock", True, ["stinco", "garretto"], ["shoulder hock"]),
    (5, "Zampetto anteriore", "Front foot", True, ["piedino", "zampino"], ["front trotter"]),
    (
        6,
        "Lombo",
        "Loin",
        True,
        ["lonza", "carré", "arista"],
        ["center-cut loin", "loin roast", "chops"],
    ),
    (
        7,
        "Costine di lombo",
        "Back ribs",
        True,
        ["costine", "puntine"],
        ["baby back ribs", "loin back ribs"],
    ),
    (8, "Filetto", "Tenderloin", True, [], []),
    (9, "Lombo posteriore", "Sirloin", True, [], ["sirloin end", "sirloin roast"]),
    (10, "Costine", "Spareribs", True, ["puntine"], ["spare ribs", "St. Louis style"]),
    (11, "Pancetta", "Belly", True, ["pancia"], ["pork belly", "side"]),
    (12, "Coscia", "Ham", True, ["prosciutto fresco", "cosciotto"], ["fresh ham", "leg"]),
    (13, "Stinco posteriore", "Hind hock", True, ["stinco"], ["ham hock", "leg hock"]),
    (14, "Zampetto posteriore", "Hind foot", True, ["piedino"], ["hind trotter"]),
    (15, "Guancia", "Cheek meat", False, ["guanciale"], ["pork cheeks"]),
    (16, "Musetto", "Snout", False, ["grugno"], []),
    (17, "Orecchio", "Ear", False, [], ["pig ear"]),
    (18, "Lingua", "Tongue", False, [], []),
    (19, "Cuore", "Heart", False, [], []),
    (20, "Fegato", "Liver", False, [], []),
    (21, "Rognone", "Kidney", False, [], []),
    (22, "Budella", "Chitterlings", False, [], ["chitlins"]),
    (23, "Stomaco", "Stomach", False, ["trippa di maiale"], ["maws"]),
    (24, "Coda", "Tail", False, [], ["pig tail"]),
    (25, "Cotenna", "Skin", False, ["cotica"], ["pork rind"]),
    (26, "Rete", "Caul fat", False, ["omento"], ["caul"]),
    (
        27,
        "Maialino intero",
        "Whole roasting pig",
        False,
        ["maialino da latte", "porchetta"],
        ["whole hog"],
    ),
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
