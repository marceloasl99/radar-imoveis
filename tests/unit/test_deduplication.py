from radar.domain.deduplication import find_possible_duplicates, score_pair
from radar.models.listing import Listing


def _l(**kw):
    base = dict(id=1, source_id=1, operation="sale", property_type="apartamento", neighborhood="Pinheiros",
                area_useful_m2=70.0, bedrooms=2, parking_spaces=1, price=70000000, street="Rua dos Pinheiros")
    base.update(kw)
    return Listing(**base)


def test_find_possible_duplicates():
    base = _l()
    dup = _l(id=2, source_id=2, area_useful_m2=71.0, price=71000000)
    other = _l(id=3, source_id=2, neighborhood="Moema", area_useful_m2=120.0, bedrooms=3, price=150000000, street=None)
    same_source = _l(id=4, source_id=1)
    results = find_possible_duplicates(base, [dup, other, same_source])
    assert [r[0].id for r in results] == [2]
    assert results[0][1] >= 0.70


def test_score_pair_ignores_different_operation():
    a, b = _l(), _l(id=2, source_id=2, operation="rent")
    assert score_pair(a, b) == (0.0, "")
