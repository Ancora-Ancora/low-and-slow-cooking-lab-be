"""Model registry: import every feature's `models` module here so Alembic sees its tables."""

from low_and_slow_be.accounts import models as accounts_models
from low_and_slow_be.catalog import models as catalog_models
from low_and_slow_be.cooks import models as cooks_models
from low_and_slow_be.core.models import Base

metadata = Base.metadata

__all__ = ["accounts_models", "catalog_models", "cooks_models", "metadata"]
