import unicodedata
from typing import Annotated

from fastapi import Query
from pydantic import AfterValidator


def has_control_char(value: str) -> bool:
    """True when `value` has a control character (category Cc, NUL included)."""
    return any(unicodedata.category(c) == "Cc" for c in value)


def _trimmed_query(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 60:
        raise ValueError("q must be 1 to 60 characters long")
    if has_control_char(value):
        raise ValueError("q must not contain control characters")
    return value


SearchQuery = Annotated[str, Query(), AfterValidator(_trimmed_query)]
