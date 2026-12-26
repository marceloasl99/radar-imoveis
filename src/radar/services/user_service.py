"""Operações sobre dados do usuário: marcações, regiões, buscas salvas e notificações."""

import json
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..models import STAGES, Listing, ListingMark, Notification, Region, SavedSearch, utcnow
from .filters import normalize_filters


# ----------------------------------------------------------------- marcações
def get_mark(session: Session, listing_id: int) -> ListingMark | None:
    return session.scalars(select(ListingMark).where(ListingMark.listing_id == listing_id)).first()


def set_mark(session: Session, listing_id: int, stage: str = "interested", note: str | None = None,
             tags: str | None = None) -> ListingMark:
    if stage not in STAGES:
        raise ValueError(f"Etapa inválida: {stage}")
    mark = get_mark(session, listing_id)
    lst = session.get(Listing, listing_id)
    if mark is None:
        mark = ListingMark(listing_id=listing_id, stage=stage, price_at_mark=lst.effective_price if lst else None)
        session.add(mark)
    mark.stage = stage
    if note is not None:
        mark.note = note.strip() or None
    if tags is not None:
        mark.tags = ", ".join(t.strip() for t in tags.split(",") if t.strip()) or None
    session.commit()
    return mark


def remove_mark(session: Session, listing_id: int) -> None:
    session.execute(delete(ListingMark).where(ListingMark.listing_id == listing_id))
    session.commit()


def marked_ids(session: Session) -> dict[int, str]:
    return {lid: st for lid, st in session.execute(select(ListingMark.listing_id, ListingMark.stage)).all()}


def list_marks(session: Session, stage: str | None = None) -> list[tuple[ListingMark, Listing]]:
    stmt = select(ListingMark, Listing).join(Listing, Listing.id == ListingMark.listing_id)
    if stage:
        stmt = stmt.where(ListingMark.stage == stage)
    return [(m, lst) for m, lst in session.execute(stmt.order_by(ListingMark.updated_at.desc())).all()]


# ------------------------------------------------------------------- regiões
def save_region(session: Session, name: str, geojson: str | dict) -> Region:
    name = name.strip()
    if not name:
        raise ValueError("Informe um nome para a região.")
    gj = geojson if isinstance(geojson, str) else json.dumps(geojson)
    region = session.scalars(select(Region).where(Region.name == name)).first()
    if region is None:
        region = Region(name=name, geojson=gj)
        session.add(region)
    else:
        region.geojson = gj
    session.commit()
    return region


def list_regions(session: Session) -> list[Region]:
    return list(session.scalars(select(Region).order_by(Region.name)).all())


def delete_region(session: Session, region_id: int) -> None:
    session.execute(delete(Region).where(Region.id == region_id))
    session.commit()


# ------------------------------------------------------------- buscas salvas
def save_search(session: Session, name: str, filters: dict, alert_enabled: bool = True) -> SavedSearch:
    name = name.strip()
    if not name:
        raise ValueError("Informe um nome para a busca.")
    filters = normalize_filters(filters)
    ss = session.scalars(select(SavedSearch).where(SavedSearch.name == name)).first()
    if ss is None:
        ss = SavedSearch(name=name, params=json.dumps(filters), alert_enabled=alert_enabled)
        session.add(ss)
    else:
        ss.params = json.dumps(filters)
        ss.alert_enabled = alert_enabled
    ss.region_id = filters.get("region_id")
    session.commit()
    return ss


def list_searches(session: Session) -> list[SavedSearch]:
    return list(session.scalars(select(SavedSearch).order_by(SavedSearch.name)).all())


def search_filters(ss: SavedSearch) -> dict:
    return normalize_filters(json.loads(ss.params))


def delete_search(session: Session, search_id: int) -> None:
    session.execute(delete(SavedSearch).where(SavedSearch.id == search_id))
    session.commit()


def touch_search_viewed(session: Session, search_id: int) -> None:
    ss = session.get(SavedSearch, search_id)
    if ss:
        ss.last_viewed_at = utcnow()
        session.commit()


# ------------------------------------------------------------- notificações
def unread_count(session: Session) -> int:
    return session.scalar(select(func.count(Notification.id)).where(Notification.read_at.is_(None))) or 0


def list_notifications(session: Session, only_unread: bool = False, limit: int = 200) -> list[Notification]:
    stmt = select(Notification).order_by(Notification.created_at.desc()).limit(limit)
    if only_unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    return list(session.scalars(stmt).all())


def mark_all_read(session: Session) -> None:
    now: datetime = utcnow()
    for n in session.scalars(select(Notification).where(Notification.read_at.is_(None))).all():
        n.read_at = now
    session.commit()


def mark_read(session: Session, notification_id: int) -> None:
    n = session.get(Notification, notification_id)
    if n and n.read_at is None:
        n.read_at = utcnow()
        session.commit()
