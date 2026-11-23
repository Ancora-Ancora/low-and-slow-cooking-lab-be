"""add cooks and user units

Revision ID: 1a40a1a60abf
Revises: 4c9a1f7d3b85
Create Date: 2026-11-19 10:31:46.333117

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1a40a1a60abf"
down_revision: str | Sequence[str] | None = "4c9a1f7d3b85"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cooks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("cut_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("method", sa.String(), nullable=False),
        sa.Column("method_key", sa.String(), nullable=False),
        sa.Column("name_search", sa.String(), nullable=False),
        sa.Column("method_search", sa.String(), nullable=False),
        sa.Column("notes_search", sa.String(), nullable=False),
        sa.Column("cooking_temperature_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("cooking_time_min", sa.Integer(), nullable=True),
        sa.Column("core_temperature_c", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("weight_kg", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("rating", sa.SmallInteger(), nullable=True),
        sa.Column("favorite", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("last_cooked", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "cooking_temperature_c BETWEEN 0 AND 500",
            name=op.f("ck_cooks_cooking_temperature_range"),
        ),
        sa.CheckConstraint(
            "cooking_time_min BETWEEN 1 AND 20160", name=op.f("ck_cooks_cooking_time_range")
        ),
        sa.CheckConstraint(
            "core_temperature_c BETWEEN 0 AND 150", name=op.f("ck_cooks_core_temperature_range")
        ),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name=op.f("ck_cooks_rating_range")),
        sa.CheckConstraint("weight_kg BETWEEN 0.01 AND 200", name=op.f("ck_cooks_weight_range")),
        sa.ForeignKeyConstraint(["cut_id"], ["cuts.id"], name=op.f("fk_cooks_cut_id_cuts")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_cooks_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cooks")),
    )
    op.create_index(op.f("ix_cooks_cut_id"), "cooks", ["cut_id"], unique=False)
    op.create_index(op.f("ix_cooks_owner_id"), "cooks", ["owner_id"], unique=False)
    op.add_column("users", sa.Column("units", sa.String(), server_default="metric", nullable=False))
    op.create_check_constraint(op.f("ck_users_units"), "users", "units IN ('metric','us')")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_users_units"), "users", type_="check")
    op.drop_column("users", "units")
    op.drop_index(op.f("ix_cooks_owner_id"), table_name="cooks")
    op.drop_index(op.f("ix_cooks_cut_id"), table_name="cooks")
    op.drop_table("cooks")
