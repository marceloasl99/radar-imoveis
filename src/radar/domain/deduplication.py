"""Detecção de anúncios equivalentes entre fontes diferentes (sem fusão automática)."""

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ..models.duplicate_candidate import DuplicateCandidate
from ..models.listing import Listing

MIN_SCORE = 0.70


def score_pair(a: Listing, b: Listing) -> tuple[float, str]:
    """Pontua a semelhança entre dois anúncios de fontes distintas (0..1) e explica o motivo."""
    if a.source_id == b.source_id or a.operation != b.operation:
        return 0.0, ""
    score, reasons = 0.0, []
    if a.neighborhood and b.neighborhood and a.neighborhood != "Desconhecido" and a.neighborhood == b.neighborhood:
        score += 0.25
        reasons.append("bairro")
    if a.street and b.street and a.street.strip().lower() == b.street.strip().lower():
        score += 0.20
        reasons.append("rua")
    if a.area_useful_m2 and b.area_useful_m2:
        diff = abs(a.area_useful_m2 - b.area_useful_m2) / a.area_useful_m2
        if diff <= 0.03:
            score += 0.25
            reasons.append("área")
        elif diff <= 0.10:
            score += 0.10
    if a.bedrooms is not None and b.bedrooms is not None and a.bedrooms == b.bedrooms:
        score += 0.10
        reasons.append("quartos")
    if a.parking_spaces is not None and b.parking_spaces is not None and a.parking_spaces == b.parking_spaces:
        score += 0.05
    pa, pb = a.effective_price, b.effective_price
    if pa and pb:
        diff = abs(pa - pb) / pa
        if diff <= 0.03:
            score += 0.20
            reasons.append("preço")
        elif diff <= 0.08:
            score += 0.10
    if a.property_type == b.property_type:
        score += 0.05
    return round(min(score, 1.0), 2), ", ".join(reasons)


def find_possible_duplicates(target: Listing, candidates: list[Listing]) -> list[tuple[Listing, float]]:
    out = []
    for c in candidates:
        if c.id == target.id:
            continue
        s, _ = score_pair(target, c)
        if s >= MIN_SCORE:
            out.append((c, s))
    return sorted(out, key=lambda x: x[1], reverse=True)


def candidates_query(listing: Listing):
    """Consulta restrita por índice: mesmo bairro, operação, quartos, área ±10%."""
    conds = [
        Listing.id != listing.id,
        Listing.source_id != listing.source_id,
        Listing.operation == listing.operation,
        Listing.status != "inactive",
    ]
    if listing.neighborhood and listing.neighborhood != "Desconhecido":
        conds.append(Listing.neighborhood == listing.neighborhood)
    else:
        return None
    if listing.bedrooms is not None:
        conds.append(Listing.bedrooms == listing.bedrooms)
    if listing.area_useful_m2:
        conds.append(Listing.area_useful_m2.between(listing.area_useful_m2 * 0.9, listing.area_useful_m2 * 1.1))
    else:
        return None
    return select(Listing).where(and_(*conds)).limit(200)


def detect_for_listings(session: Session, listings: list[Listing]) -> int:
    """Registra pares candidatos para os anúncios informados. Retorna quantos pares novos."""
    new_pairs = 0
    for lst in listings:
        q = candidates_query(lst)
        if q is None:
            continue
        cands = list(session.scalars(q).all())
        for cand, s in find_possible_duplicates(lst, cands):
            a_id, b_id = sorted((lst.id, cand.id))
            exists = session.scalar(
                select(DuplicateCandidate.id).where(
                    DuplicateCandidate.listing_a_id == a_id, DuplicateCandidate.listing_b_id == b_id
                )
            )
            if exists:
                continue
            _, reason = score_pair(lst, cand)
            session.add(DuplicateCandidate(listing_a_id=a_id, listing_b_id=b_id, score=s, reason=reason))
            new_pairs += 1
    session.flush()
    return new_pairs
