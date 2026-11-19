import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from low_and_slow_be.core.models import Base


def _owner_id() -> Mapped[uuid.UUID | None]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class ButcheryStyle(Base):
    __tablename__ = "butchery_styles"

    id: Mapped[str] = mapped_column(primary_key=True)
    name_it: Mapped[str]
    name_en: Mapped[str]
    position: Mapped[int]


class Animal(Base):
    __tablename__ = "animals"

    id: Mapped[str] = mapped_column(primary_key=True)
    owner_id: Mapped[uuid.UUID | None] = _owner_id()
    name_it: Mapped[str]
    name_en: Mapped[str]
    position: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ButcherChart(Base):
    __tablename__ = "butcher_charts"
    __table_args__ = (
        UniqueConstraint(
            "animal_id",
            "style_id",
            name="uq_butcher_charts_animal_style",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    animal_id: Mapped[str] = mapped_column(ForeignKey("animals.id", ondelete="CASCADE"))
    style_id: Mapped[str | None] = mapped_column(ForeignKey("butchery_styles.id"))
    owner_id: Mapped[uuid.UUID | None] = _owner_id()


class Cut(Base):
    __tablename__ = "cuts"
    __table_args__ = (
        UniqueConstraint(
            "chart_id",
            "owner_id",
            "number",
            name="uq_cuts_chart_owner_number",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("number >= 1", name="number_positive"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    chart_id: Mapped[str] = mapped_column(ForeignKey("butcher_charts.id", ondelete="CASCADE"))
    owner_id: Mapped[uuid.UUID | None] = _owner_id()
    number: Mapped[int]
    name_it: Mapped[str]
    name_en: Mapped[str]
    has_area: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CutSynonym(Base):
    __tablename__ = "cut_synonyms"
    __table_args__ = (
        PrimaryKeyConstraint("cut_id", "language", "synonym", name="pk_cut_synonyms"),
        CheckConstraint("language IN ('it','en')", name="language"),
    )

    cut_id: Mapped[str] = mapped_column(ForeignKey("cuts.id", ondelete="CASCADE"))
    language: Mapped[str]
    synonym: Mapped[str]


class CutPart(Base):
    __tablename__ = "cut_parts"

    cut_id: Mapped[str] = mapped_column(ForeignKey("cuts.id", ondelete="CASCADE"), primary_key=True)
    part_id: Mapped[str] = mapped_column(
        ForeignKey("cuts.id", ondelete="CASCADE"), primary_key=True
    )


class NameKey(Base):
    __tablename__ = "name_keys"
    __table_args__ = (
        CheckConstraint("(animal_id IS NULL) <> (cut_id IS NULL)", name="exactly_one_target"),
        Index(
            "ix_name_keys_search_key_trgm",
            "search_key",
            postgresql_using="gin",
            postgresql_ops={"search_key": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    animal_id: Mapped[str | None] = mapped_column(
        ForeignKey("animals.id", ondelete="CASCADE"), index=True
    )
    cut_id: Mapped[str | None] = mapped_column(
        ForeignKey("cuts.id", ondelete="CASCADE"), index=True
    )
    chart_id: Mapped[str | None] = mapped_column(
        ForeignKey("butcher_charts.id", ondelete="CASCADE"), index=True
    )
    owner_id: Mapped[uuid.UUID | None] = _owner_id()
    name_key: Mapped[str] = mapped_column(index=True)
    search_key: Mapped[str]


class CustomCutCounter(Base):
    __tablename__ = "custom_cut_counters"

    chart_id: Mapped[str] = mapped_column(
        ForeignKey("butcher_charts.id", ondelete="CASCADE"), primary_key=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    last_number: Mapped[int]
