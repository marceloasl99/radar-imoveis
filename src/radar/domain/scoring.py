"""Score de oportunidade (0..100) por anúncio.

Combina: desconto do preço/m² em relação à mediana do bairro (mesma operação e tipo),
qualidade do dado, frescor, quedas de preço registradas e presença em várias fontes.
"""

import statistics
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..models.base import as_utc, utcnow
from ..models.listing import Listing
from ..models.listing_snapshot import ListingSnapshot

MIN_GROUP_SIZE = 5


def _medians(session: Session) -> dict[tuple, float]:
    rows = session.execute(
        select(Listing.neighborhood, Listing.operation, Listing.property_type, Listing.price_per_m2).where(
            Listing.status == "active",
            Listing.price_per_m2.isnot(None),
            Listing.quality_score >= 0.5,
            Listing.neighborhood != "Desconhecido",
        )
    ).all()
    groups: dict[tuple, list[int]] = {}
    for n, op, pt, ppm2 in rows:
        groups.setdefault((n, op, pt), []).append(ppm2)
    # Também mediana por (operação, tipo) na cidade como fallback
    city: dict[tuple, list[int]] = {}
    for (n, op, pt), vals in groups.items():
        city.setdefault((None, op, pt), []).extend(vals)
    out = {k: statistics.median(v) for k, v in groups.items() if len(v) >= MIN_GROUP_SIZE}
    out.update({k: statistics.median(v) for k, v in city.items() if len(v) >= MIN_GROUP_SIZE})
    return out


def compute_opportunity(listing: Listing, medians: dict, price_drops: int, now) -> tuple[float | None, float | None]:
    ppm2 = listing.price_per_m2
    if not ppm2:
        return None, None
    med = medians.get((listing.neighborhood, listing.operation, listing.property_type)) or medians.get(
        (None, listing.operation, listing.property_type)
    )
    if not med:
        return None, None
    pct = (ppm2 - med) / med * 100.0  # negativo = abaixo da mediana
    # Desconto: 0 pontos em +20% ou mais caro; 60 pontos em -40% ou mais barato (linear)
    discount_pts = max(0.0, min(60.0, (-pct + 20.0) * (60.0 / 60.0)))
    if pct < -55:  # desconto extremo costuma ser erro de dado
        discount_pts *= 0.5
    quality_pts = 20.0 * (listing.quality_score or 0.0)
    age_days = (now - as_utc(listing.first_seen_at)).days if listing.first_seen_at else 999
    fresh_pts = 10.0 if age_days <= 7 else (6.0 if age_days <= 30 else 2.0)
    drop_pts = min(10.0, 5.0 * price_drops)
    score = discount_pts + quality_pts + fresh_pts + drop_pts
    return round(min(100.0, score), 1), round(pct, 1)


def rescore_all(session: Session, batch: int = 2000) -> int:
    medians = _medians(session)
    now = utcnow()
    drops_rows = session.execute(
        select(ListingSnapshot.listing_id, func.count())
        .where(ListingSnapshot.change_summary.like("Preço alterado%"))
        .group_by(ListingSnapshot.listing_id)
    ).all()
    drops = {lid: n for lid, n in drops_rows}
    total = 0
    offset = 0
    while True:
        rows = list(session.scalars(select(Listing).where(Listing.status != "inactive").offset(offset).limit(batch)).all())
        if not rows:
            break
        for lst in rows:
            score, pct = compute_opportunity(lst, medians, drops.get(lst.id, 0), now)
            lst.opportunity_score = score
            lst.price_vs_median_pct = pct
            total += 1
        session.commit()
        offset += batch
    return total


def mark_stale_runs(session: Session, older_than_hours: int = 6) -> int:
    """Execuções presas em RUNNING por falha abrupta viram FAILED."""
    from ..models.collection_run import CollectionRun, RunStatus

    limit = utcnow() - timedelta(hours=older_than_hours)
    res = session.execute(
        update(CollectionRun)
        .where(CollectionRun.status == RunStatus.RUNNING, CollectionRun.started_at < limit)
        .values(status=RunStatus.FAILED, error_message="Execução interrompida sem conclusão", finished_at=utcnow())
    )
    session.commit()
    return res.rowcount or 0
