from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from low_and_slow_be.catalog.schemas import AnimalRef, CutDetail
from low_and_slow_be.core.params import has_control_char


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def _no_control(value: str | None) -> str | None:
    if value is not None and has_control_char(value):
        raise ValueError("must not contain control characters")
    return value


def _method(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 40:
        raise ValueError("method must be 1 to 40 characters long")
    return _no_control(value) or value


def _name(value: str | None) -> str | None:
    value = _blank_to_none(value)
    if value is not None and len(value) > 60:
        raise ValueError("name must be at most 60 characters long")
    return _no_control(value)


def _notes(value: str | None) -> str | None:
    if value is not None and "\x00" in value:
        raise ValueError("must not contain NUL characters")
    value = _blank_to_none(value)
    if value is not None and len(value) > 10000:
        raise ValueError("notes must be at most 10000 characters long")
    return value


Method = Annotated[str, AfterValidator(_method)]
Name = Annotated[str | None, AfterValidator(_name)]
Notes = Annotated[str | None, AfterValidator(_notes)]
CookingTemperature = Annotated[float | None, Field(ge=0, le=500)]
CoreTemperature = Annotated[float | None, Field(ge=0, le=150)]
CookingTime = Annotated[int | None, Field(ge=1, le=20160)]
Weight = Annotated[float | None, Field(ge=0.01, le=200)]
Rating = Annotated[int | None, Field(ge=1, le=5)]

CookListOrder = Literal["custom", "last_cooked", "rating"]


class Cook(BaseModel):
    id: str
    name: str | None
    cut: CutDetail
    method: str
    cooking_temperature_c: float | None
    cooking_time_min: int | None
    core_temperature_c: float | None
    weight_kg: float | None
    notes: str | None
    rating: int | None
    favorite: bool
    last_cooked: date
    created_at: datetime
    updated_at: datetime


class CookCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cut_id: str
    method: Method
    last_cooked: date
    name: Name = None
    cooking_temperature_c: CookingTemperature = None
    cooking_time_min: CookingTime = None
    core_temperature_c: CoreTemperature = None
    weight_kg: Weight = None
    notes: Notes = None
    rating: Rating = None


class CookUpdate(BaseModel):
    """Only the fields sent are applied; `null` clears an optional one."""

    model_config = ConfigDict(extra="forbid")

    # Not nullable: a `null` is refused (422) instead of reaching the NOT NULL columns.
    cut_id: str = Field(default=None)  # type: ignore[assignment]
    method: Method = Field(default=None)  # type: ignore[assignment]
    name: Name = None
    cooking_temperature_c: CookingTemperature = None
    cooking_time_min: CookingTime = None
    core_temperature_c: CoreTemperature = None
    weight_kg: Weight = None
    notes: Notes = None
    rating: Rating = None
    favorite: bool = Field(default=None)  # type: ignore[assignment]


class CookedAgain(BaseModel):
    """Log another cooking day; `rating` and `notes` sent as null are \
cleared, absent ones are kept."""

    model_config = ConfigDict(extra="forbid")

    day: date
    rating: Rating = Field(
        default=None,
        description="Sent as null, the rating is cleared; absent, it is kept.",
    )
    notes: Notes = Field(
        default=None,
        description="Sent as null, the notes are cleared; absent, they are kept.",
    )


class CookOrder(BaseModel):
    """Every cook id of the user, in the order they should be listed."""

    model_config = ConfigDict(extra="forbid")

    ids: list[str] = Field(max_length=1000)


class CookFacets(BaseModel):
    """The values a user's cooks offer as filters."""

    animals: list[AnimalRef]
    methods: list[str]
