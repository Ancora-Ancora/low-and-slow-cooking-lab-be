"""baseline

Revision ID: 06224cfb6d59
Revises:
Create Date: 2026-11-11 22:08:25.230206

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "06224cfb6d59"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
