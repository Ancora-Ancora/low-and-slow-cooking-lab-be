from typing import Literal

from pydantic import BaseModel, model_validator

Language = Literal["it", "en"]
Units = Literal["metric", "us"]


class Me(BaseModel):
    display_name: str
    language: Language | None
    units: Units


class MeUpdate(BaseModel):
    language: Language = None  # type: ignore[assignment]
    units: Units = None  # type: ignore[assignment]

    @model_validator(mode="after")
    def _something_to_change(self) -> "MeUpdate":
        if not self.model_fields_set:
            raise ValueError("give language or units")
        return self


class LogoutResponse(BaseModel):
    redirect_to: str
