from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from low_and_slow_be.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    # create_engine does not connect: an unreachable database only fails on first use.
    return create_engine(get_settings().database_url)


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, committed after the handler."""
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# scope="function" ends the dependency (commit included) before the response is sent, so a
# failing commit becomes a 500 instead of a lost write behind a 200.
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
