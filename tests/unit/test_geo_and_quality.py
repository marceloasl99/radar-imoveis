from radar.collectors.common import build_item, is_acceptable
from radar.domain.geo_sp import is_street, match_neighborhood, split_location
from radar.domain.normalization import (
    build_standard_title,
    infer_property_type,
    is_weak_title,
    parse_bedrooms_text,
)
from radar.domain.validation import quality_score, validate_item


def test_match_neighborhood_exact_alias_and_fuzzy():
    assert match_neighborhood("Pinheiros") == "Pinheiros"
    assert match_neighborhood("cerqueira cesar") == "Cerqueira César"
    assert match_neighborhood("Vila Olimpia") == "Vila Olímpia"
    assert match_neighborhood("JARDIM PAULISTA ") == "Jardim Paulista"
    assert match_neighborhood("Rua Harmonia") is None
    assert match_neighborhood("São Paulo") is None


def test_split_location():
    assert split_location("Rua Harmonia, Vila Madalena, São Paulo - SP") == ("Vila Madalena", "Rua Harmonia")
    assert split_location("Pinheiros - São Paulo") == ("Pinheiros", None)
    assert split_location("Rua Gomes de Carvalho") == (None, "Rua Gomes de Carvalho")
    assert split_location("Cerqueira Cesar, São Paulo") == ("Cerqueira César", None)
    assert split_location("Barra Funda, São Paulo/SP") == ("Barra Funda", None)
    assert is_street("Avenida Paulista")


def test_infer_property_type():
    assert infer_property_type("Apartamento com 2 quartos") == "apartamento"
    assert infer_property_type("Sobrado em condomínio") == "sobrado"
    assert infer_property_type("Galpão industrial 544 m²") == "galpao"
    assert infer_property_type("Sala comercial para alugar") == "sala"
    assert infer_property_type("Kitnet na Bela Vista") == "kitnet"
    assert infer_property_type("Cobertura duplex", "/imovel/x") == "cobertura"
    assert infer_property_type(None, "/imovel/REO1/venda-terreno-sao-paulo") == "terreno"
    assert infer_property_type("Lajes corporativas") == "sala"


def test_weak_title_and_standard_title():
    assert is_weak_title("Cód:")
    assert is_weak_title("AP2054-SABEL")
    assert is_weak_title("8")
    assert not is_weak_title("Apartamento com 3 dormitórios à venda, 135 m²")
    item = {"property_type": "apartamento", "bedrooms": 2, "area_useful_m2": 65.4, "neighborhood": "Pinheiros", "operation": "sale"}
    assert build_standard_title(item) == "Apartamento 2 quartos, 65 m², Pinheiros à venda"


def test_parse_bedrooms_text():
    assert parse_bedrooms_text("1 a 2") == 1
    assert parse_bedrooms_text(3) == 3
    assert parse_bedrooms_text("$undefined") is None


def test_validate_item_flags_and_score():
    good = {"source_id": 1, "canonical_url": "https://x.com/i/1", "title": "Apartamento 2 quartos em Pinheiros",
            "operation": "sale", "property_type": "apartamento", "price": 60000000, "area_useful_m2": 70.0,
            "price_per_m2": 857142, "bedrooms": 2, "neighborhood": "Pinheiros"}
    ok, flags = validate_item(good)
    assert ok and flags == []
    assert quality_score([], 1.0) == 1.0
    bad = dict(good, price=100, price_per_m2=1, neighborhood="Desconhecido", title="Cód:")
    ok, flags = validate_item(bad)
    assert ok
    assert {"preco_fora_faixa", "preco_m2_implausivel", "sem_bairro", "titulo_fraco"} <= set(flags)
    assert quality_score(flags, 0.5) < 0.5
    ok, flags = validate_item(dict(good, canonical_url="not-a-url"))
    assert not ok


def test_build_item_never_invents_values():
    item = build_item(source_id=1, canonical_url="https://x.com/imovel/123/?utm_source=a", operation="rent", title="Cód:",
                      external_id=123, price=250000, area_useful_m2=40.0, bedrooms=1,
                      neighborhood_text="Rua Augusta, Consolação, São Paulo - SP", type_hint="Apartamento")
    assert item["canonical_url"] == "https://x.com/imovel/123"
    assert item["bathrooms"] is None and item["published_at"] is None and item["area_total_m2"] is None
    assert item["neighborhood"] == "Consolação" and item["street"] == "Rua Augusta"
    assert item["rent_price"] == 250000 and item["price"] is None
    assert item["title"].startswith("Apartamento 1 quarto, 40 m², Consolação")
    assert item["external_id"] == "123"
    assert is_acceptable(item)
    empty = build_item(source_id=1, canonical_url="https://x.com/imovel/9", operation="sale", title="Casa")
    assert not is_acceptable(empty)


def test_build_item_flags_other_city():
    item = build_item(source_id=1, canonical_url="https://x.com/imovel/55", operation="sale", title="Casa na Riviera",
                      price=300000000, area_useful_m2=300.0, city_text="Bertioga")
    assert item["city"] == "Bertioga" and "fora_de_sao_paulo" in item["quality_flags"]
    item2 = build_item(source_id=1, canonical_url="https://x.com/imovel/56", operation="sale", title="Apto",
                       price=300000000, area_useful_m2=100.0, city_text="São Paulo")
    assert item2["city"] == "São Paulo"
