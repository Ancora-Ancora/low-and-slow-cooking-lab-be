"""catalog beef italian chart

Revision ID: dcf4f4bea973
Revises: f420061feaac
Create Date: 2026-11-18 09:00:00.000000

Data transcribed from docs/research/2026-11-17-meat-cuts-italian-american.md in the
orchestrator repo. Cut ids are `<chart>-<number>`; catalog rows have `owner_id` NULL.
"""

import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "dcf4f4bea973"
down_revision: str | Sequence[str] | None = "f420061feaac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHART_ID = "beef-italian"
ANIMAL_ID = "beef"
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
    (
        1,
        "Collo",
        "Neck",
        True,
        ["giogo", "guido", "locena", "rosciale", "modegal", "spinello", "coddu", "sapura"],
        [],
    ),
    (
        2,
        "Braciole",
        "Fore-rib steaks",
        True,
        ["costata", "costate", "braciola di costa", "costole", "costa", "bistecche di costa"],
        ["fore rib", "chuck-eye rib"],
    ),
    (
        3,
        "Copertina",
        "Top blade",
        True,
        [
            "cappello del prete",
            "sorra",
            "polpa di spalla",
            "paletta",
            "zogia",
            "spalla",
            "muscolo di spalla",
            "copertina di sotto",
        ],
        ["flat iron"],
    ),
    (
        4,
        "Girello di spalla",
        "Chuck tender",
        True,
        [
            "fusello",
            "sbordone",
            "soppelo",
            "rollino",
            "lacertiello",
            "lacertino di spalla",
            "rotondino di spalla",
            "ovu di spadda",
        ],
        ["mock tender"],
    ),
    (
        5,
        "Sottospalla",
        "Chuck, under-blade",
        True,
        [
            "reale",
            "costa della croce",
            "fracosta",
            "polso",
            "giogo",
            "locena",
            "sopracosta",
            "fondo di schiena",
            "matamà",
            "spinello",
        ],
        ["chuck"],
    ),
    (
        6,
        "Fesone di spalla",
        "Shoulder clod",
        True,
        [
            "polpa di spalla",
            "spalla",
            "scapìn",
            "ciangolino",
            "cotenotto",
            "punta di spalla",
            "spadda",
        ],
        [],
    ),
    (7, "Punta di petto", "Point-end brisket", True, ["petto", "petto grosso"], ["brisket"]),
    (8, "Fiocco", "Thin brisket / navel end", True, ["petto", "zoia"], ["brisket"]),
    (
        9,
        "Geretto anteriore",
        "Foreshank",
        True,
        ["muscolo anteriore", "gamboncello", "ossobuco", "muscolo di spalla", "muscolo diritto"],
        [],
    ),
    (
        10,
        "Lombata",
        "Loin",
        True,
        [
            "controfiletto",
            "lombo",
            "roast-beef",
            "lonza",
            "biffo",
            "trinca",
            "lai sottile",
            "costata",
        ],
        ["strip loin"],
    ),
    (11, "Filetto", "Tenderloin", True, [], ["fillet"]),
    (
        12,
        "Taglio reale",
        "Chuck-rib set",
        True,
        [
            "biancostato",
            "spuntature",
            "restringitura",
            "costata",
            "corazza",
            "stecca",
            "fracosta",
            "ossette",
        ],
        ["chuck short ribs"],
    ),
    (
        13,
        "Pancia",
        "Belly",
        True,
        [
            "scalfo",
            "falda",
            "spuntature di lombo",
            "pancettone",
            "panzetta",
            "finta cartella",
            "tasto",
            "spezzato",
        ],
        ["flank", "plate"],
    ),
    (
        14,
        "Scamone",
        "Rump",
        True,
        [
            "pezza",
            "groppa",
            "culaccio",
            "culatello",
            "fetta",
            "cima",
            "colarda",
            "straculo",
            "sottofilettone",
        ],
        ["top sirloin"],
    ),
    (
        15,
        "Fesa esterna",
        "Bottom round flat",
        True,
        ["sottofesa", "controgirello", "lucertolo", "fetta di mezzo", "culatta", "dietrocoscia"],
        ["outside round"],
    ),
    (
        16,
        "Girello di coscia",
        "Eye of round",
        True,
        ["magatello", "lacerto", "coscia rotonda", "lai di fuori", "rotondino", "girello"],
        [],
    ),
    (
        17,
        "Fesa interna",
        "Top round",
        True,
        ["rosa", "scannello", "fesa", "natica", "sfasciatura", "schenello", "lai de dentro"],
        ["inside round"],
    ),
    (
        18,
        "Noce",
        "Knuckle",
        True,
        [
            "soccoscio",
            "boccia grande",
            "bordone",
            "culatta",
            "pescetto",
            "bausa",
            "pezza a cannello",
        ],
        ["sirloin tip"],
    ),
    (
        19,
        "Pesce",
        "Heel of round",
        True,
        [
            "campanello",
            "piccione",
            "callo del campanello",
            "muscolo posteriore",
            "muscolo",
            "gallinella",
        ],
        ["heel"],
    ),
    (
        20,
        "Geretto posteriore",
        "Hindshank",
        True,
        ["giaret", "gamboncello", "muscolo posteriore", "ossobuco", "geretto"],
        [],
    ),
    (21, "Lingua", "Tongue", False, [], ["ox tongue"]),
    (22, "Guancia", "Cheek", False, ["guanciale", "ganassino"], ["ox cheek"]),
    (23, "Coda", "Oxtail", False, [], []),
    (24, "Trippa", "Tripe", False, ["busecca", "lampredotto", "cuffia", "centopelli"], []),
    (25, "Fegato", "Liver", False, [], []),
    (26, "Cuore", "Heart", False, [], []),
    (27, "Rognone", "Kidney", False, [], []),
    (28, "Animelle", "Sweetbreads", False, [], []),
    (
        29,
        "Mezzena / bovino intero",
        "Whole animal",
        False,
        ["mezzena", "quarto anteriore", "quarto posteriore"],
        ["side", "carcass"],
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
