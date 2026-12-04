"""add cooking sessions

Turns every cook into a cook with one cooking session, merges cooks equal on the
identity fields, numbers the cooks per user and cut, and creates the SQL functions
`merge_cooks` and `consolidate_cooks` (also used by later migrations).

Revision ID: c5e1a9d3f207
Revises: 1a40a1a60abf
Create Date: 2026-12-04 19:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c5e1a9d3f207"
down_revision: str | Sequence[str] | None = "1a40a1a60abf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IDENTITY = (
    "owner_id, cut_id, method_key, cooking_temperature_c, core_temperature_c, cooking_time_min"
)

MERGE_COOKS = """
CREATE FUNCTION merge_cooks(target uuid, source uuid) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    t cooks%ROWTYPE;
    s cooks%ROWTYPE;
    t_day date;
    s_day date;
    t_latest boolean;
    winner cooks%ROWTYPE;
    loser cooks%ROWTYPE;
    new_favorite boolean;
    new_position integer;
BEGIN
    SELECT * INTO t FROM cooks WHERE id = target;
    SELECT * INTO s FROM cooks WHERE id = source;
    SELECT max(day) INTO t_day FROM cooking_sessions WHERE cook_id = target;
    SELECT max(day) INTO s_day FROM cooking_sessions WHERE cook_id = source;
    -- The cook cooked most recently gives the name and the position; ties go to the target.
    t_latest := s_day IS NULL OR t_day IS NULL OR t_day >= s_day;
    IF t_latest THEN
        winner := t;
        loser := s;
    ELSE
        winner := s;
        loser := t;
    END IF;
    new_favorite := t.favorite OR s.favorite;
    new_position := winner.position;
    IF new_favorite AND NOT winner.favorite THEN
        SELECT coalesce(max(position), 0) + 1 INTO new_position
        FROM cooks
        WHERE owner_id = t.owner_id AND favorite;
    END IF;
    UPDATE cooking_sessions SET cook_id = target WHERE cook_id = source;
    DELETE FROM cooks WHERE id = source;
    UPDATE cooks SET
        favorite = new_favorite,
        name = coalesce(winner.name, loser.name),
        name_search = CASE WHEN winner.name IS NOT NULL THEN winner.name_search
                           ELSE loser.name_search END,
        position = new_position,
        notes = nullif(concat_ws(
            E'\\n\\n', nullif(winner.notes, ''), nullif(loser.notes, '')), ''),
        notes_search = btrim(concat_ws(' ', nullif(winner.notes_search, ''),
                                       nullif(loser.notes_search, ''))),
        updated_at = now()
    WHERE id = target;
END;
$$
"""

CONSOLIDATE_COOKS = f"""
CREATE FUNCTION consolidate_cooks(owner uuid DEFAULT NULL) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
    pair record;
    merges integer := 0;
BEGIN
    FOR pair IN
        SELECT first_value(id) OVER w AS target, id AS source, row_number() OVER w AS n
        FROM cooks
        WHERE owner IS NULL OR owner_id = owner
        WINDOW w AS (
            PARTITION BY {IDENTITY} ORDER BY created_at, id
        )
    LOOP
        IF pair.n > 1 THEN
            PERFORM merge_cooks(pair.target, pair.source);
            merges := merges + 1;
        END IF;
    END LOOP;
    RETURN merges;
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "cooking_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("cook_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("weight_kg", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("rating", sa.SmallInteger(), nullable=True),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("notes_search", sa.String(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name=op.f("ck_cooking_sessions_rating_range")),
        sa.CheckConstraint(
            "weight_kg BETWEEN 0.01 AND 200", name=op.f("ck_cooking_sessions_weight_range")
        ),
        sa.ForeignKeyConstraint(
            ["cook_id"],
            ["cooks.id"],
            name=op.f("fk_cooking_sessions_cook_id_cooks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cooking_sessions")),
    )
    op.create_index(
        op.f("ix_cooking_sessions_cook_id"), "cooking_sessions", ["cook_id"], unique=False
    )
    op.create_table(
        "cook_numbers",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("cut_id", sa.String(), nullable=False),
        sa.Column("last_number", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["cut_id"], ["cuts.id"], name=op.f("fk_cook_numbers_cut_id_cuts"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_cook_numbers_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("owner_id", "cut_id", name=op.f("pk_cook_numbers")),
    )

    op.execute(
        """
        INSERT INTO cooking_sessions
            (id, cook_id, day, weight_kg, rating, notes, notes_search, created_at, updated_at)
        SELECT gen_random_uuid(), id, last_cooked, weight_kg, rating, NULL, '',
               created_at, updated_at
        FROM cooks
        """
    )

    op.execute(MERGE_COOKS)
    op.execute(CONSOLIDATE_COOKS)
    op.execute("SELECT consolidate_cooks()")

    op.add_column("cooks", sa.Column("number", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE cooks SET number = numbered.n
        FROM (
            SELECT c.id, row_number() OVER (
                PARTITION BY c.owner_id, c.cut_id
                ORDER BY min(s.day), c.created_at, c.id
            ) AS n
            FROM cooks c JOIN cooking_sessions s ON s.cook_id = c.id
            GROUP BY c.id, c.owner_id, c.cut_id, c.created_at
        ) AS numbered
        WHERE cooks.id = numbered.id
        """
    )
    op.alter_column("cooks", "number", nullable=False)
    op.execute(
        """
        INSERT INTO cook_numbers (owner_id, cut_id, last_number)
        SELECT owner_id, cut_id, max(number) FROM cooks GROUP BY owner_id, cut_id
        """
    )

    op.create_unique_constraint(op.f("uq_cooks_number"), "cooks", ["owner_id", "cut_id", "number"])
    op.execute(
        f"ALTER TABLE cooks ADD CONSTRAINT uq_cooks_identity UNIQUE NULLS NOT DISTINCT ({IDENTITY})"
    )

    op.drop_column("cooks", "weight_kg")
    op.drop_column("cooks", "rating")
    op.drop_column("cooks", "last_cooked")


def downgrade() -> None:
    op.add_column("cooks", sa.Column("weight_kg", sa.Numeric(precision=6, scale=3), nullable=True))
    op.add_column("cooks", sa.Column("rating", sa.SmallInteger(), nullable=True))
    op.add_column("cooks", sa.Column("last_cooked", sa.Date(), nullable=True))
    op.execute(
        """
        UPDATE cooks SET last_cooked = latest.day, weight_kg = latest.weight_kg,
                         rating = latest.rating
        FROM (
            SELECT DISTINCT ON (cook_id) cook_id, day, weight_kg, rating
            FROM cooking_sessions
            ORDER BY cook_id, day DESC, created_at DESC, id DESC
        ) AS latest
        WHERE cooks.id = latest.cook_id
        """
    )
    op.alter_column("cooks", "last_cooked", nullable=False)
    op.create_check_constraint(op.f("ck_cooks_rating_range"), "cooks", "rating BETWEEN 1 AND 5")
    op.create_check_constraint(
        op.f("ck_cooks_weight_range"), "cooks", "weight_kg BETWEEN 0.01 AND 200"
    )

    op.drop_constraint("uq_cooks_identity", "cooks", type_="unique")
    op.drop_constraint(op.f("uq_cooks_number"), "cooks", type_="unique")
    op.drop_column("cooks", "number")
    op.execute("DROP FUNCTION consolidate_cooks(uuid)")
    op.execute("DROP FUNCTION merge_cooks(uuid, uuid)")
    op.drop_table("cook_numbers")
    op.drop_index(op.f("ix_cooking_sessions_cook_id"), table_name="cooking_sessions")
    op.drop_table("cooking_sessions")
