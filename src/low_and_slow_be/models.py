"""Model registry: import every feature's `models` module here so Alembic sees its tables."""

from low_and_slow_be.core.models import Base

metadata = Base.metadata

__all__ = ["metadata"]
