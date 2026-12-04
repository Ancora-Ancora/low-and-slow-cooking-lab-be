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


RequiredCookingTemperature = Annotated[float, Field(ge=0, le=500)]
RequiredCoreTemperature = Annotated[float, Field(ge=0, le=150)]
RequiredCookingTime = Annotated[int, Field(ge=1, le=20160)]


class Cook(BaseModel):
    id: str
    number: int
    name: str | None
    cut: CutDetail
    method: str
    cooking_temperature_c: float | None
    core_temperature_c: float | None
    cooking_time_min: int | None
    notes: str | None
    favorite: bool
    rating: float | None = Field(description="Average of the rated sessions, unrounded.")
    last_cooked: date = Field(description="The latest session day.")
    session_count: int
    created_at: datetime
    updated_at: datetime


class CookingSession(BaseModel):
    id: str
    day: date
    weight_kg: float | None
    rating: int | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class CookDetail(Cook):
    sessions: list[CookingSession] = Field(description="Latest day first, then latest written.")


class CookingCreate(BaseModel):
    """One cooking: it goes to the cook with the same cut, method and parameters."""

    model_config = ConfigDict(extra="forbid")

    cut_id: str
    method: Method
    cooking_temperature_c: RequiredCookingTemperature
    core_temperature_c: RequiredCoreTemperature
    cooking_time_min: RequiredCookingTime
    day: date
    weight_kg: Weight = None
    rating: Rating = None
    notes: Notes = None


class Recorded(BaseModel):
    cook: Cook
    session: CookingSession
    new_cook: bool


class CookUpdate(BaseModel):
    """Only the fields sent are applied; `null` clears the name or the notes."""

    model_config = ConfigDict(extra="forbid")

    # Not nullable: a `null` is refused (422) instead of reaching the NOT NULL columns.
    cut_id: str = Field(default=None)  # type: ignore[assignment]
    method: Method = Field(default=None)  # type: ignore[assignment]
    name: Name = None
    cooking_temperature_c: RequiredCookingTemperature = Field(default=None)  # type: ignore[assignment]
    core_temperature_c: RequiredCoreTemperature = Field(default=None)  # type: ignore[assignment]
    cooking_time_min: RequiredCookingTime = Field(default=None)  # type: ignore[assignment]
    notes: Notes = None
    favorite: bool = Field(default=None)  # type: ignore[assignment]
    merge: bool = Field(
        default=False,
        description="When the edit gives the cook the identity of another cook, merge into it "
        "instead of answering 409.",
    )


class SessionUpdate(BaseModel):
    """Only the fields sent are applied; `null` clears the weight, the rating or the notes."""

    model_config = ConfigDict(extra="forbid")

    # Not nullable: a `null` day is refused (422) instead of reaching the NOT NULL column.
    day: date = Field(default=None)  # type: ignore[assignment]
    weight_kg: Weight = None
    rating: Rating = None
    notes: Notes = None


class SessionDeleted(BaseModel):
    cook_deleted: bool = Field(
        description="True when the deleted session was the cook's last: the cook went with it."
    )


class CookOrder(BaseModel):
    """Every cook id of the user, in the order they should be listed."""

    model_config = ConfigDict(extra="forbid")

    ids: list[str] = Field(max_length=1000)


class CookFacets(BaseModel):
    """The values a user's cooks offer as filters."""

    animals: list[AnimalRef]
    methods: list[str]
