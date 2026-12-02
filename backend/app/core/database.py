import warnings
from typing import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import settings

# SQLite stores NUMERIC as float; SQLAlchemy warns about it. Money is quantized to 2dp
# on the way out, which is fine for this scale (use PostgreSQL for real money).
warnings.filterwarnings("ignore", message="Dialect sqlite\\+aiosqlite does \\*not\\* support Decimal")


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None):
    engine = create_async_engine(url or settings.database_url, future=True)
    if (url or settings.database_url).startswith("sqlite"):

        @event.listens_for(engine.sync_engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


engine = make_engine()
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def init_db(bind=None) -> None:
    from .. import models  # noqa: F401  (register tables)

    async with (bind or engine).begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
