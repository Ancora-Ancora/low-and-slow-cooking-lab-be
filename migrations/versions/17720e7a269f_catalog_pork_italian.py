"""catalog pork italian chart

Revision ID: 17720e7a269f
Revises: d95bf2a4d27b
Create Date: 2026-11-18 09:00:00.000000

Data transcribed from docs/research/2026-11-17-meat-cuts-italian-american.md in the
orchestrator repo. Cut ids are `<chart>-<number>`; catalog rows have `owner_id` NULL.
"""

import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "17720e7a269f"
down_revision: str | Sequence[str] | None = "d95bf2a4d27b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHART_ID = "pork-italian"
ANIMAL_ID = "pork"
STYLE_ID = "italian"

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
    (1, "Guanciale", "Jowl", True, ["gola", "barbozza"], ["pork cheek"]),
    (2, "Coppa", "Neck", True, ["capocollo", "collo", "scamerita", "locena", "lonza"], ["coppa"]),
    (3, "Spalla", "Shoulder", True, ["spalla disossata"], []),
    (4, "Stinco anteriore", "Front shank", True, ["stinco", "garretto"], ["front hock"]),
    (
        5,
        "Zampetto anteriore",
        "Front foot",
        True,
        ["piedino", "piedi anteriori"],
        ["front trotter"],
    ),
    (6, "Lardo", "Back fat", True, ["lardo dorsale"], ["fatback"]),
    (
        7,
        "Carré",
        "Rack",
        True,
        ["arista", "lonza", "costolette", "braciole"],
        ["rib chops", "bone-in loin"],
    ),
    (
        8,
        "Lombo",
        "Loin",
        True,
        ["lonza", "lombata", "lombo taglio Padova", "lombo taglio Bologna"],
        [],
    ),
    (9, "Filetto", "Tenderloin", True, ["filetto di maiale"], []),
    (10, "Costine", "Spare ribs", True, ["puntine", "spuntature"], ["spareribs"]),
    (11, "Pancetta", "Belly", True, ["pancia", "pancettone"], []),
    (12, "Coscia", "Leg", True, ["prosciutto", "cosciotto", "coscia fresca"], ["fresh ham"]),
    (13, "Stinco posteriore", "Hind shank", True, ["stinco"], ["ham hock"]),
    (14, "Zampetto posteriore", "Hind foot", True, ["zampa", "piedino"], ["hind trotter"]),
    (15, "Musetto", "Snout", False, ["muso", "grugno"], []),
    (16, "Orecchio", "Ear", False, ["orecchie"], []),
    (17, "Lingua", "Tongue", False, [], []),
    (18, "Cuore", "Heart", False, [], []),
    (19, "Fegato", "Liver", False, ["fegatelli"], []),
    (20, "Rognone", "Kidney", False, ["rognoncino"], []),
    (21, "Coda", "Tail", False, [], []),
    (22, "Cotenna", "Skin", False, ["cotica"], ["rind"]),
    (23, "Rete", "Caul fat", False, ["omento"], ["caul"]),
    (
        24,
        "Maialino intero",
        "Whole piglet",
        False,
        ["porchetta", "maialino da latte"],
        ["whole pig", "suckling pig"],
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
