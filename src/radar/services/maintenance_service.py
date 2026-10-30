"""Rotinas pós-coleta: renormalização de registros legados, pontuação e limpeza."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..collectors.common import build_item
from ..domain.deduplication import detect_for_listings
from ..domain.scoring import mark_stale_runs, rescore_all
from ..models import Listing
from ..models.duplicate_candidate import DuplicateCandidate

logger = logging.getLogger(__name__)


def renormalize_all(session: Session, batch: int = 1000, log=None) -> int:
    """Reaplica normalização (bairro/rua, tipo, título, flags, qualidade) a todos os anúncios."""
    total = 0
    last_id = 0
    while True:
        rows = list(session.scalars(select(Listing).where(Listing.id > last_id).order_by(Listing.id).limit(batch)).all())
        if not rows:
            break
        for lst in rows:
            last_id = lst.id
            raw_loc = lst.neighborhood_raw or (lst.neighborhood if lst.neighborhood != "Desconhecido" else None)
            item = build_item(
                source_id=lst.source_id,
                canonical_url=lst.canonical_url,
                operation=lst.operation,
                title=lst.title,
                external_id=lst.external_id,
                price=lst.effective_price,
                area_useful_m2=lst.area_useful_m2,
                area_total_m2=lst.area_total_m2,
                bedrooms=lst.bedrooms,
                suites=lst.suites,
                bathrooms=lst.bathrooms,
                parking_spaces=lst.parking_spaces,
                condo_fee=lst.condo_fee,
                property_tax=lst.property_tax,
                neighborhood_text=raw_loc,
                street=lst.street,
                address_public=lst.address_public,
                latitude=lst.latitude,
                longitude=lst.longitude,
                type_hint=None,
                published_at=lst.published_at,
                description_excerpt=lst.description_excerpt,
            )
            for key in ("title", "property_type", "neighborhood", "street", "address_public", "price_per_m2",
                        "data_completeness", "quality_flags", "quality_score"):
                setattr(lst, key, item[key])
            if lst.neighborhood_raw is None and raw_loc:
                lst.neighborhood_raw = raw_loc
            total += 1
        session.commit()
        if log:
            log(f"Renormalizados {total} anúncios")
    return total


def refresh_seen_in_sources(session: Session) -> int:
    """Atualiza `seen_in_sources` a partir dos pares de duplicatas registrados."""
    pairs = session.execute(select(DuplicateCandidate.listing_a_id, DuplicateCandidate.listing_b_id)).all()
    counts: dict[int, set[int]] = {}
    for a, b in pairs:
        counts.setdefault(a, set()).add(b)
        counts.setdefault(b, set()).add(a)
    if not counts:
        return 0
    for lst in session.scalars(select(Listing).where(Listing.id.in_(list(counts.keys())))).all():
        lst.seen_in_sources = 1 + len(counts.get(lst.id, ()))
    session.commit()
    return len(counts)


def dedup_all(session: Session, batch: int = 2000, log=None) -> int:
    total = 0
    offset = 0
    while True:
        rows = list(session.scalars(select(Listing).where(Listing.status == "active").order_by(Listing.id).offset(offset).limit(batch)).all())
        if not rows:
            break
        total += detect_for_listings(session, rows)
        session.commit()
        offset += batch
        if log:
            log(f"Duplicatas: {total} pares até o anúncio #{rows[-1].id}")
    refresh_seen_in_sources(session)
    return total


def run_post_collection(session: Session, log=None) -> dict:
    stale = mark_stale_runs(session)
    scored = rescore_all(session)
    linked = refresh_seen_in_sources(session)
    if log:
        log(f"Pós-coleta: {scored} anúncios pontuados, {linked} com duplicatas vinculadas, {stale} execuções presas encerradas")
    return {"scored": scored, "linked": linked, "stale_runs": stale}
