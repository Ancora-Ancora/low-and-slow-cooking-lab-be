import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from low_and_slow_be.accounts.models import User
from low_and_slow_be.cooks.models import Cook


def visible_cook(db: Session, user_id: uuid.UUID, cook_id: str) -> Cook | None:
    """The user's cook, or None for another user's, an unknown or a malformed id."""
    try:
        cook_uuid = uuid.UUID(cook_id)
    except ValueError:
        return None
    return db.scalars(select(Cook).where(Cook.id == cook_uuid, Cook.owner_id == user_id)).first()


def lock_user(db: Session, user_id: uuid.UUID) -> None:
    """Serialise the writes that take or rewrite this user's positions."""
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def next_position(db: Session, user_id: uuid.UUID) -> int:
    top = db.scalar(select(func.max(Cook.position)).where(Cook.owner_id == user_id))
    return (top or 0) + 1


def method_spelling(
    db: Session, user_id: uuid.UUID, method_key: str, exclude_id: uuid.UUID | None
) -> str | None:
    """The spelling the user's other cooks give this method, oldest first."""
    stmt = select(Cook.method).where(Cook.owner_id == user_id, Cook.method_key == method_key)
    if exclude_id is not None:
        stmt = stmt.where(Cook.id != exclude_id)
    return db.scalars(stmt.order_by(Cook.created_at, Cook.id).limit(1)).first()
