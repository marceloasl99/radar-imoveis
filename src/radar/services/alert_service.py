"""Alertas dentro do app: novos imóveis em buscas salvas, quedas de preço e inativação de imóveis marcados."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.repositories import ListingRepository
from ..models import (
    Listing,
    ListingMark,
    ListingSnapshot,
    Notification,
    Region,
    SavedSearch,
    utcnow,
)
from ..models.base import as_utc
from ..models.source import Source
from .filters import filters_to_query
from .user_service import search_filters


def _fmt(cents: int | None) -> str:
    return f"R$ {cents / 100:,.0f}".replace(",", ".") if cents else "—"


def _alerts_new_in_searches(session: Session, now) -> int:
    repo = ListingRepository(session)
    source_ids = {s.name: s.id for s in session.scalars(select(Source)).all()}
    created = 0
    for ss in session.scalars(select(SavedSearch).where(SavedSearch.alert_enabled.is_(True))).all():
        f = search_filters(ss)
        region = session.get(Region, f["region_id"]) if f.get("region_id") else None
        q = filters_to_query(f, source_ids, region.geojson if region else None)
        q.update(new_since=as_utc(ss.last_alert_at), order_by="opportunity", limit=3, offset=0)
        items, total = repo.search(**q)
        if total:
            top = items[0]
            body = f"Melhor: {top.title} — {_fmt(top.effective_price)}" if top else None
            session.add(Notification(
                kind="new_in_search", saved_search_id=ss.id, listing_id=top.id if top else None,
                title=f"{total} novo(s) imóvel(is) em “{ss.name}”", body=body,
            ))
            created += 1
        ss.last_alert_at = now
    session.commit()
    return created


def _alerts_marked(session: Session, now) -> int:
    created = 0
    rows = session.execute(
        select(ListingMark, Listing).join(Listing, Listing.id == ListingMark.listing_id)
        .where(ListingMark.stage != "discarded")
    ).all()
    for mark, lst in rows:
        since = as_utc(mark.last_notified_at or mark.created_at)
        drops = session.scalars(
            select(ListingSnapshot).where(
                ListingSnapshot.listing_id == lst.id, ListingSnapshot.observed_at > since,
                ListingSnapshot.change_summary.like("Preço alterado%"),
            ).order_by(ListingSnapshot.observed_at)
        ).all()
        for snap in drops:
            session.add(Notification(
                kind="price_drop", listing_id=lst.id,
                title=f"Preço alterado: {lst.title[:80]}", body=snap.change_summary,
            ))
            created += 1
        if lst.status in ("possibly_inactive", "inactive") and mark.last_status_notified != lst.status:
            session.add(Notification(
                kind="inactive", listing_id=lst.id,
                title=f"Possível anúncio fora do ar: {lst.title[:80]}",
                body="O anúncio não foi encontrado nas últimas coletas." if lst.status == "possibly_inactive"
                else "O anúncio foi marcado como inativo.",
            ))
            mark.last_status_notified = lst.status
            created += 1
        elif lst.status == "active":
            mark.last_status_notified = None
        mark.last_notified_at = now
    session.commit()
    return created


def run_alerts(session: Session) -> dict:
    now = utcnow()
    return {"searches": _alerts_new_in_searches(session, now), "marked": _alerts_marked(session, now)}
