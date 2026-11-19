"""add catalog tables

Revision ID: f420061feaac
Revises: b4bd9550f5b4
Create Date: 2026-11-17 23:10:00.875620

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f420061feaac"
down_revision: str | Sequence[str] | None = "b4bd9550f5b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "butchery_styles",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name_it", sa.String(), nullable=False),
        sa.Column("name_en", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_butchery_styles")),
    )
    op.create_table(
        "animals",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("name_it", sa.String(), nullable=False),
        sa.Column("name_en", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_animals_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_animals")),
    )
    op.create_index(op.f("ix_animals_owner_id"), "animals", ["owner_id"], unique=False)
    op.create_table(
        "butcher_charts",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("animal_id", sa.String(), nullable=False),
        sa.Column("style_id", sa.String(), nullable=True),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["animal_id"],
            ["animals.id"],
            name=op.f("fk_butcher_charts_animal_id_animals"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_butcher_charts_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["style_id"],
            ["butchery_styles.id"],
            name=op.f("fk_butcher_charts_style_id_butchery_styles"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_butcher_charts")),
        sa.UniqueConstraint(
            "animal_id",
            "style_id",
            name="uq_butcher_charts_animal_style",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(
        op.f("ix_butcher_charts_owner_id"), "butcher_charts", ["owner_id"], unique=False
    )
    op.create_table(
        "custom_cut_counters",
        sa.Column("chart_id", sa.String(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("last_number", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["chart_id"],
            ["butcher_charts.id"],
            name=op.f("fk_custom_cut_counters_chart_id_butcher_charts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_custom_cut_counters_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("chart_id", "owner_id", name=op.f("pk_custom_cut_counters")),
    )
    op.create_index(
        op.f("ix_custom_cut_counters_owner_id"), "custom_cut_counters", ["owner_id"], unique=False
    )
    op.create_table(
        "cuts",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("chart_id", sa.String(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("name_it", sa.String(), nullable=False),
        sa.Column("name_en", sa.String(), nullable=False),
        sa.Column("has_area", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("number >= 1", name=op.f("ck_cuts_number_positive")),
        sa.ForeignKeyConstraint(
            ["chart_id"],
            ["butcher_charts.id"],
            name=op.f("fk_cuts_chart_id_butcher_charts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_cuts_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cuts")),
        sa.UniqueConstraint(
            "chart_id",
            "owner_id",
            "number",
            name="uq_cuts_chart_owner_number",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(op.f("ix_cuts_owner_id"), "cuts", ["owner_id"], unique=False)
    op.create_table(
        "cut_parts",
        sa.Column("cut_id", sa.String(), nullable=False),
        sa.Column("part_id", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["cut_id"], ["cuts.id"], name=op.f("fk_cut_parts_cut_id_cuts"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["part_id"], ["cuts.id"], name=op.f("fk_cut_parts_part_id_cuts"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("cut_id", "part_id", name=op.f("pk_cut_parts")),
    )
    op.create_table(
        "cut_synonyms",
        sa.Column("cut_id", sa.String(), nullable=False),
        sa.Column("language", sa.String(), nullable=False),
        sa.Column("synonym", sa.String(), nullable=False),
        sa.CheckConstraint("language IN ('it','en')", name=op.f("ck_cut_synonyms_language")),
        sa.ForeignKeyConstraint(
            ["cut_id"], ["cuts.id"], name=op.f("fk_cut_synonyms_cut_id_cuts"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("cut_id", "language", "synonym", name="pk_cut_synonyms"),
    )
    op.create_table(
        "name_keys",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("animal_id", sa.String(), nullable=True),
        sa.Column("cut_id", sa.String(), nullable=True),
        sa.Column("chart_id", sa.String(), nullable=True),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("name_key", sa.String(), nullable=False),
        sa.Column("search_key", sa.String(), nullable=False),
        sa.CheckConstraint(
            "(animal_id IS NULL) <> (cut_id IS NULL)", name=op.f("ck_name_keys_exactly_one_target")
        ),
        sa.ForeignKeyConstraint(
            ["animal_id"],
            ["animals.id"],
            name=op.f("fk_name_keys_animal_id_animals"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["chart_id"],
            ["butcher_charts.id"],
            name=op.f("fk_name_keys_chart_id_butcher_charts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["cut_id"], ["cuts.id"], name=op.f("fk_name_keys_cut_id_cuts"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_name_keys_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_name_keys")),
    )
    op.create_index(op.f("ix_name_keys_animal_id"), "name_keys", ["animal_id"], unique=False)
    op.create_index(op.f("ix_name_keys_chart_id"), "name_keys", ["chart_id"], unique=False)
    op.create_index(op.f("ix_name_keys_cut_id"), "name_keys", ["cut_id"], unique=False)
    op.create_index(op.f("ix_name_keys_name_key"), "name_keys", ["name_key"], unique=False)
    op.create_index(op.f("ix_name_keys_owner_id"), "name_keys", ["owner_id"], unique=False)
    op.create_index(
        "ix_name_keys_search_key_trgm",
        "name_keys",
        ["search_key"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"search_key": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index(
        "ix_name_keys_search_key_trgm",
        table_name="name_keys",
        postgresql_using="gin",
        postgresql_ops={"search_key": "gin_trgm_ops"},
    )
    op.drop_index(op.f("ix_name_keys_owner_id"), table_name="name_keys")
    op.drop_index(op.f("ix_name_keys_name_key"), table_name="name_keys")
    op.drop_index(op.f("ix_name_keys_cut_id"), table_name="name_keys")
    op.drop_index(op.f("ix_name_keys_chart_id"), table_name="name_keys")
    op.drop_index(op.f("ix_name_keys_animal_id"), table_name="name_keys")
    op.drop_table("name_keys")
    op.drop_table("cut_synonyms")
    op.drop_table("cut_parts")
    op.drop_index(op.f("ix_cuts_owner_id"), table_name="cuts")
    op.drop_table("cuts")
    op.drop_index(op.f("ix_custom_cut_counters_owner_id"), table_name="custom_cut_counters")
    op.drop_table("custom_cut_counters")
    op.drop_index(op.f("ix_butcher_charts_owner_id"), table_name="butcher_charts")
    op.drop_table("butcher_charts")
    op.drop_index(op.f("ix_animals_owner_id"), table_name="animals")
    op.drop_table("animals")
    op.drop_table("butchery_styles")
