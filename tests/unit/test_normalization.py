from radar.domain.normalization import (
    compute_completeness,
    compute_price_per_m2,
    parse_area_m2,
    parse_brl_price,
    parse_integer,
)


def test_parse_brl_price():
    assert parse_brl_price("R$ 520.000") == 52000000
    assert parse_brl_price("R$ 2.500,50") == 250050
    assert parse_brl_price("R$ 2.500/mês") == 250000
    assert parse_brl_price("500 mil") == 50000000
    assert parse_brl_price("1,2 milhão") == 120000000
    assert parse_brl_price("Casa com 3 dormitórios à venda por R$ 450.000,00") == 45000000
    assert parse_brl_price("Apartamento com 2 quartos por R$ 1.200/mês") == 120000
    assert parse_brl_price("Vitória Flats ... RS4000/id-47822834/") == 400000
    assert parse_brl_price("consulte") is None
    assert parse_brl_price("") is None
    assert parse_brl_price(None) is None


def test_parse_area_m2():
    assert parse_area_m2("72 m²") == 72.0
    assert parse_area_m2("115,5 m2 úteis") == 115.5
    assert parse_area_m2("38 m2") == 38.0
    assert parse_area_m2("") is None
    assert parse_area_m2(None) is None


def test_parse_integer():
    assert parse_integer("2 quartos") == 2
    assert parse_integer("3 dormitórios") == 3
    assert parse_integer("0 vagas") == 0
    assert parse_integer("nenhum") is None


def test_compute_price_per_m2():
    # R$ 500.000 (50.000.000 centavos) / 100 m² = R$ 5.000/m² (500.000 centavos)
    assert compute_price_per_m2(50000000, 100.0) == 500000
    assert compute_price_per_m2(None, 100.0) is None
    assert compute_price_per_m2(50000000, 0) is None
    assert compute_price_per_m2(50000000, None) is None


def test_compute_completeness():
    full = {
        "operation": "sale",
        "price": 50000000,
        "area_useful_m2": 70.0,
        "bedrooms": 2,
        "bathrooms": 1,
        "parking_spaces": 1,
        "street": "Rua dos Pinheiros",
        "neighborhood": "Pinheiros",
        "city": "São Paulo",
        "canonical_url": "http://example.com/1",
    }
    assert compute_completeness(full) == 1.0
    assert compute_completeness(dict(full, neighborhood="Desconhecido")) < 1.0

    partial = {
        "price": 50000000,
        "canonical_url": "http://example.com/1",
    }
    assert compute_completeness(partial) < 1.0
