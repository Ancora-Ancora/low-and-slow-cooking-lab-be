import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from low_and_slow_be.core.models import Base


class Cook(Base):
    __tablename__ = "cooks"
    __table_args__ = (
        CheckConstraint(
            "cooking_temperature_c BETWEEN 0 AND 500", name="cooking_temperature_range"
        ),
        CheckConstraint("core_temperature_c BETWEEN 0 AND 150", name="core_temperature_range"),
        CheckConstraint("cooking_time_min BETWEEN 1 AND 20160", name="cooking_time_range"),
        UniqueConstraint("owner_id", "cut_id", "number", name="uq_cooks_number"),
        # Two cooks of a user with the same identity are one cook (D1); a missing value counts
        # as a value, hence NULLS NOT DISTINCT.
        UniqueConstraint(
            "owner_id",
            "cut_id",
            "method_key",
            "cooking_temperature_c",
            "core_temperature_c",
            "cooking_time_min",
            name="uq_cooks_identity",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # No ondelete (NO ACTION), deliberately not RESTRICT: deleting a user cascades to both
    # their custom cuts and their cooks, and only NO ACTION is checked at end of statement.
    cut_id: Mapped[str] = mapped_column(ForeignKey("cuts.id"), index=True)
    name: Mapped[str | None]
    method: Mapped[str]
    method_key: Mapped[str]
    # search_key of name, method and notes ('' when the source is null).
    name_search: Mapped[str]
    method_search: Mapped[str]
    notes_search: Mapped[str]
    cooking_temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    cooking_time_min: Mapped[int | None]
    core_temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    notes: Mapped[str | None]
    favorite: Mapped[bool]
    position: Mapped[int]
    # 1, 2, ... per user and cut, never reused (see CookNumber).
    number: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CookingSession(Base):
    """One day a cook was cooked: the weight, rating and notes of that time."""

    __tablename__ = "cooking_sessions"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        CheckConstraint("weight_kg BETWEEN 0.01 AND 200", name="weight_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cook_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cooks.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date]
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    notes: Mapped[str | None]
    # search_key of notes ('' when null).
    notes_search: Mapped[str] = mapped_column(server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CookNumber(Base):
    """The last cook number handed out per user and cut: numbers are never reused."""

    __tablename__ = "cook_numbers"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    cut_id: Mapped[str] = mapped_column(ForeignKey("cuts.id", ondelete="CASCADE"), primary_key=True)
    last_number: Mapped[int]
