from datetime import UTC, datetime

from sqlalchemy.orm import DeclarativeBase


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite devolve datetimes sem fuso; trata-os como UTC para comparações seguras."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
