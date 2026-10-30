import json

from radar.collectors.chavesnamao_collector import parse_listing_previews, preview_to_item
from radar.collectors.generic_collector import looks_like_listing_url
from radar.collectors.jsonld import extract_structured
from radar.collectors.lopes_collector import parse_ng_state_products, product_to_item

LOPES_PRODUCT = {
    "id": "REO1149144", "sku": "REO1149144", "type": "Apartamento", "priceFormat": "R$ 1.000.000",
    "sellingPriceFormat": "R$ 1.000.000", "subPrice": "Condomínio R$ 1.700/mês", "name": "", "street": "Rua Capote Valente",
    "neighborhood": "Cerqueira Cesar, São Paulo",
    "attributes": [{"type": "area_attr", "value": "53m²"}, {"type": "bedroom_attr", "value": "1"},
                   {"type": "bathroom_attr", "value": "1"}, {"type": "parking_lots_attr", "value": "1"}],
}


def _lopes_html(products, total_pages=20):
    state = {"abc": {"b": {"products": {"content": products, "totalPages": total_pages, "number": 0}}}}
    return f'<html><body><script id="ng-state" type="application/json">{json.dumps(state)}</script></body></html>'


def test_lopes_ng_state_parsing_and_mapping():
    prods, tp = parse_ng_state_products(_lopes_html([LOPES_PRODUCT]))
    assert tp == 20 and len(prods) == 1
    item = product_to_item(prods[0], source_id=7, operation="sale", base_url="https://www.lopes.com.br")
    assert item["external_id"] == "REO1149144"
    assert item["canonical_url"] == "https://www.lopes.com.br/imovel/REO1149144"
    assert item["price"] == 100000000 and item["condo_fee"] == 170000
    assert item["area_useful_m2"] == 53.0 and item["bedrooms"] == 1 and item["bathrooms"] == 1 and item["parking_spaces"] == 1
    assert item["neighborhood"] == "Cerqueira César" and item["street"] == "Rua Capote Valente"
    assert item["property_type"] == "apartamento"
    assert item["quality_flags"] is None
    assert parse_ng_state_products("<html></html>") == ([], 0)


CNM_PREVIEW = {
    "approximateLocation": False, "street": "Rua Aguapeí", "addressNumber": "780", "area": "204", "bathrooms": 7,
    "bedrooms": 4, "garages": 3, "id": 37990007, "lat": -23.55101, "lon": -46.55458,
    "location": "Vila Santo Estevão, São Paulo/SP", "price": 1600000, "realtyType": "Apartamento",
    "title": "Apartamento Duplex com 4 dormitórios à venda, 204 m² - Vila Santo Estevão - São Paulo/SP",
    "transaction": "sale", "url": "/imovel/apartamento-a-venda-4-quartos-sp-sao-paulo-vila-santo-estevao-204m2-RS1600000/id-37990007/",
}


def _cnm_html(previews, total_pages=37658):
    inner = ",".join(
        '{\\"id\\":' + str(p["id"]) + ',\\"listingPreview\\":' + json.dumps(p, ensure_ascii=False).replace('"', '\\"') + "}"
        for p in previews
    )
    return f'<html><script>self.__next_f.push([1,"[{inner}],\\"totalPages\\":{total_pages}"])</script></html>'


def test_chavesnamao_preview_parsing_and_mapping():
    previews, tp = parse_listing_previews(_cnm_html([CNM_PREVIEW, dict(CNM_PREVIEW, id=2, area="$undefined", bedrooms="1 a 2", transaction="rent", price=2500)]))
    assert tp == 37658 and len(previews) == 2
    item = preview_to_item(previews[0], source_id=3, base_url="https://www.chavesnamao.com.br")
    assert item["external_id"] == "37990007" and item["price"] == 160000000
    assert item["area_useful_m2"] == 204.0 and item["bedrooms"] == 4 and item["bathrooms"] == 7 and item["parking_spaces"] == 3
    assert item["neighborhood"] == "Vila Santo Estevão" and item["street"] == "Rua Aguapeí" and item["latitude"] == -23.55101
    item2 = preview_to_item(previews[1], source_id=3, base_url="https://www.chavesnamao.com.br")
    assert item2["area_useful_m2"] is None and item2["bedrooms"] == 1 and item2["rent_price"] == 250000 and item2["price"] is None


def test_jsonld_extraction():
    html = """<html><head><script type="application/ld+json">
    {"@context":"https://schema.org","@type":"RealEstateListing","name":"Apartamento Moema 3 quartos",
     "offers":{"@type":"Offer","price":"1250000.00","priceCurrency":"BRL"},
     "address":{"@type":"PostalAddress","streetAddress":"Alameda dos Anapurus","addressLocality":"Moema","addressRegion":"SP"},
     "geo":{"@type":"GeoCoordinates","latitude":-23.6,"longitude":-46.66},"floorSize":{"value":"120"},"numberOfRooms":3,
     "datePosted":"2026-10-01"}</script></head><body>Condomínio: R$ 1.900,00 IPTU: R$ 350,00 2 banheiros 2 vagas 1 suíte</body></html>"""
    d = extract_structured(html)
    assert d["price"] == 125000000 and d["area"] == 120.0 and d["bedrooms"] == 3
    assert d["street"] == "Alameda dos Anapurus" and d["neighborhood"] == "Moema" and "city" not in d
    assert d["latitude"] == -23.6 and d["condo_fee"] == 190000 and d["property_tax"] == 35000
    assert d["bathrooms"] == 2 and d["parking_spaces"] == 2 and d["suites"] == 1 and d["published_at"].startswith("2026-10-01")
    assert extract_structured("<html><body>nada</body></html>") == {}


def test_looks_like_listing_url():
    assert looks_like_listing_url("https://x.com.br/imovel/apartamento-pinheiros-2-quartos/12345")
    assert looks_like_listing_url("https://x.com.br/comprar/apartamento-vila-mariana-3-dorms-100m2")
    assert not looks_like_listing_url("https://x.com.br/blog/imovel/dicas-123")
    assert not looks_like_listing_url("https://x.com.br/imoveis/busca")
    assert not looks_like_listing_url("https://x.com.br/contato")


def test_lopes_bairro_slugs_and_cap():
    from radar.collectors.lopes_collector import BAIRRO_SLUGS, LOPES_PAGE_CAP

    assert "vila-madalena" in BAIRRO_SLUGS and "jardim-paulista" in BAIRRO_SLUGS
    assert len(BAIRRO_SLUGS) == len(set(BAIRRO_SLUGS)) and LOPES_PAGE_CAP == 20
