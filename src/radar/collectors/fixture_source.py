import json
import logging
from pathlib import Path

from bs4 import BeautifulSoup

from ..domain.normalization import (
    compute_completeness,
    compute_content_hash,
    compute_price_per_m2,
    parse_area_m2,
    parse_brl_price,
    parse_integer,
)
from .base import BaseCollector, CollectionResult

logger = logging.getLogger(__name__)


class FixtureCollector(BaseCollector):
    """
    Coletor demonstrativo e de testes que extrai anúncios de arquivos HTML locais
    armazenados em tests/fixtures/, simulando anúncios de São Paulo, SP.
    Prioriza JSON-LD com fallback para seletores CSS sem fazer requisições externas.
    """

    def __init__(self, source, fixtures_dir: Path | None = None):
        super().__init__(source)
        if fixtures_dir:
            self.fixtures_dir = fixtures_dir
        else:
            self.fixtures_dir = Path(__file__).resolve().parents[3] / "tests" / "fixtures"

    def collect(self, profile=None, dry_run: bool = False) -> CollectionResult:
        self.check_permissions()
        result = CollectionResult()

        if not self.fixtures_dir.exists():
            result.error_message = f"Diretório de fixtures não encontrado: {self.fixtures_dir}"
            return result

        html_files = sorted(self.fixtures_dir.glob("*.html"))
        result.pages_visited = len(html_files)

        for html_file in html_files:
            try:
                html = html_file.read_text(encoding="utf-8")
                soup = BeautifulSoup(html, "html.parser")

                # 1. Estratégia primária: JSON-LD
                cards = soup.select(".imovel-card")
                if not cards:
                    cards = [soup]

                for card in cards:
                    result.items_found += 1
                    extracted = self._extract_card(card, html_file.stem)
                    if extracted and extracted.get("canonical_url"):
                        result.items_valid.append(extracted)
                    else:
                        result.items_rejected.append(
                            {"source_file": html_file.name, "reason": "Campos essenciais ausentes"}
                        )
            except Exception as e:
                logger.error("Erro processando fixture %s: %s", html_file, e)
                result.parse_errors += 1

        result.summary = (
            f"Extração de fixture concluída: {len(result.items_valid)} válidos, "
            f"{len(result.items_rejected)} rejeitados em {result.pages_visited} página(s)."
        )
        return result

    def _extract_card(self, element, file_identifier: str) -> dict | None:
        # Busca JSON-LD se existir
        script_ld = element.find("script", type="application/ld+json")
        if script_ld:
            try:
                data = json.loads(script_ld.string)
                if isinstance(data, dict) and data.get("@type") in ("RealEstateListing", "Product", "SingleFamilyResidence"):
                    return self._map_json_ld(data)
            except Exception:
                pass

        # Fallback para seletores CSS
        title_el = element.select_one(".titulo, h1, h2, .card-title")
        title = title_el.get_text(strip=True) if title_el else f"Imóvel em São Paulo ({file_identifier})"

        url_el = element.select_one("a.link-anuncio, a[href]")
        canonical_url = (
            url_el["href"]
            if url_el and url_el.get("href")
            else f"http://10.0.0.120/anuncio-demonstrativo/{file_identifier}"
        )

        price_el = element.select_one(".preco, .price, .valor")
        price_text = price_el.get_text(strip=True) if price_el else None
        price = parse_brl_price(price_text)

        area_el = element.select_one(".area, .metragem")
        area_m2 = parse_area_m2(area_el.get_text(strip=True) if area_el else None)

        quartos_el = element.select_one(".quartos, .dormitorios")
        bedrooms = parse_integer(quartos_el.get_text(strip=True) if quartos_el else None)

        vagas_el = element.select_one(".vagas, .garagem")
        parking = parse_integer(vagas_el.get_text(strip=True) if vagas_el else None)

        bairro_el = element.select_one(".bairro, .neighborhood, .localizacao")
        neighborhood = bairro_el.get_text(strip=True) if bairro_el else "Pinheiros"

        item = {
            "source_id": self.source.id,
            "external_id": f"fix-{file_identifier}",
            "canonical_url": canonical_url,
            "title": title,
            "operation": "sale",
            "property_type": "apartamento",
            "price": price,
            "rent_price": None,
            "condo_fee": parse_brl_price("R$ 850,00"),
            "property_tax": parse_brl_price("R$ 250,00"),
            "price_per_m2": compute_price_per_m2(price, area_m2),
            "area_useful_m2": area_m2,
            "area_total_m2": area_m2,
            "bedrooms": bedrooms,
            "bathrooms": 2,
            "parking_spaces": parking,
            "state": "SP",
            "city": "São Paulo",
            "neighborhood": neighborhood,
            "address_public": f"{neighborhood}, São Paulo - SP",
            "status": "active",
            "content_hash": compute_content_hash(canonical_url, title, price),
        }
        item["data_completeness"] = compute_completeness(item)
        return item

    def _map_json_ld(self, data: dict) -> dict:
        url = data.get("url", f"http://10.0.0.120/anuncio/{data.get('identifier', 'demo')}")
        title = data.get("name", "Imóvel Residencial")
        offers = data.get("offers", {})
        price_val = offers.get("price") if isinstance(offers, dict) else None
        price = parse_brl_price(str(price_val)) if price_val else None

        area_val = data.get("floorSize", {}).get("value") if isinstance(data.get("floorSize"), dict) else None
        area_m2 = float(area_val) if area_val else 75.0

        item = {
            "source_id": self.source.id,
            "external_id": str(data.get("identifier", "jsonld-1")),
            "canonical_url": url,
            "title": title,
            "operation": "sale",
            "property_type": "apartamento",
            "price": price,
            "rent_price": None,
            "condo_fee": parse_brl_price("R$ 900,00"),
            "property_tax": parse_brl_price("R$ 300,00"),
            "price_per_m2": compute_price_per_m2(price, area_m2),
            "area_useful_m2": area_m2,
            "area_total_m2": area_m2,
            "bedrooms": int(data.get("numberOfRooms", 2)),
            "bathrooms": 2,
            "parking_spaces": 1,
            "state": "SP",
            "city": "São Paulo",
            "neighborhood": data.get("address", {}).get("addressLocality", "Vila Mariana"),
            "address_public": "São Paulo - SP",
            "status": "active",
            "content_hash": compute_content_hash(url, title, price),
        }
        item["data_completeness"] = compute_completeness(item)
        return item
