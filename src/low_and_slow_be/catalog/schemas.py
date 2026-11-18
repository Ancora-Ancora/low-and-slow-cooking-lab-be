import unicodedata

from pydantic import BaseModel, field_validator


class Names(BaseModel):
    it: str
    en: str


class Synonyms(BaseModel):
    it: list[str]
    en: list[str]


class Style(BaseModel):
    id: str
    names: Names


class ChartRef(BaseModel):
    id: str
    style: Style | None


class AnimalRef(BaseModel):
    id: str
    names: Names
    custom: bool


class Animal(AnimalRef):
    charts: list[ChartRef]


class Cut(BaseModel):
    id: str
    number: int
    names: Names
    synonyms: Synonyms
    custom: bool
    has_area: bool
    parts: list[str]


class CutChart(BaseModel):
    id: str
    animal: AnimalRef
    style: Style | None


class CutDetail(Cut):
    chart: CutChart


class Chart(BaseModel):
    id: str
    animal: AnimalRef
    style: Style | None
    cuts: list[Cut]


def has_control_char(value: str) -> bool:
    """True when `value` has a control character (category Cc, NUL included)."""
    return any(unicodedata.category(c) == "Cc" for c in value)


class NameIn(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def _trimmed(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 60:
            raise ValueError("name must be 1 to 60 characters long")
        if has_control_char(value):
            raise ValueError("name must not contain control characters")
        return value


class SearchResult(BaseModel):
    exact: bool
    animals: list[AnimalRef]
    cuts: list[CutDetail]
