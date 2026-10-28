from radar.domain.deduplication import find_possible_duplicates
from radar.models.listing import Listing


def test_find_possible_duplicates():
    base = Listing(
        id=1,
        source_id=1,
        neighborhood="Pinheiros",
        area_useful_m2=70.0,
        bedrooms=2,
        price=70000000,
    )

    duplicate_candidate = Listing(
        id=2,
        source_id=2,  # fonte diferente
        neighborhood="Pinheiros",
        area_useful_m2=71.0,
        bedrooms=2,
        price=71000000,
    )

    different_property = Listing(
        id=3,
        source_id=2,
        neighborhood="Moema",
        area_useful_m2=120.0,
        bedrooms=3,
        price=150000000,
    )

    results = find_possible_duplicates(base, [duplicate_candidate, different_property])
    assert len(results) == 1
    matched_listing, score = results[0]
    assert matched_listing.id == 2
    assert score >= 0.70
