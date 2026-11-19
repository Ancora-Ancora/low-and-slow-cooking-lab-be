import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, SmallInteger
from sqlalchemy.orm import Mapped, mapped_column

from low_and_slow_be.core.models import Base


class Cook(Base):
    __tablename__ = "cooks"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        CheckConstraint(
            "cooking_temperature_c BETWEEN 0 AND 500", name="cooking_temperature_range"
        ),
        CheckConstraint("core_temperature_c BETWEEN 0 AND 150", name="core_temperature_range"),
        CheckConstraint("cooking_time_min BETWEEN 1 AND 20160", name="cooking_time_range"),
        CheckConstraint("weight_kg BETWEEN 0.01 AND 200", name="weight_range"),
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
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    notes: Mapped[str | None]
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    favorite: Mapped[bool]
    position: Mapped[int]
    last_cooked: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
