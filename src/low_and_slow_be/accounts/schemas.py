from typing import Literal

from pydantic import BaseModel

Language = Literal["it", "en"]


class Me(BaseModel):
    display_name: str
    language: Language | None


class MeUpdate(BaseModel):
    language: Language


class LogoutResponse(BaseModel):
    redirect_to: str
