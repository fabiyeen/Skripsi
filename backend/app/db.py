from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def _engine():
    s = get_settings()
    if not s.serverless:
        return create_engine(s.database_url, pool_pre_ping=True, pool_size=10, max_overflow=20)
    # Several short-lived server copies share one small database: fewer connections each,
    # closed soon after use, and no prepared statements (the host's pooler may hand the
    # next query to another connection).
    return create_engine(s.database_url, pool_pre_ping=True, pool_size=5, max_overflow=10, pool_recycle=240,
                         connect_args={"prepare_threshold": None})


engine = _engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
