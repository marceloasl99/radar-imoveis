import logging
import time

import httpx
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


class TecimobCollector(BaseCollector):
    """
    Coletor para imobiliárias brasileiras que utilizam as plataformas
    padrão de catálogo de imóveis (Tecimob, Imoview, etc.).
    Exemplos: Gransul Imóveis, Plen Imobiliária, Bamberg Imóveis, etc.
    """

    def __init__(self, source):
        super().__init__(source)
        self.search_paths = [
            "/imoveis/para-vender/sao-paulo",
            "/imoveis/venda",
            "/imoveis/a-venda",
            "/imoveis/para-alugar/sao-paulo",
            "/imoveis/aluguel",
        ]

    def collect(self, profile=None, dry_run: bool = False, max_pages: int = 2) -> CollectionResult:
        self.check_permissions()
        result = CollectionResult()

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        }

        base_url = f"https://www.{self.source.domain}"
        seen_urls = set()

        for path in self.search_paths:
            op = "rent" if "alug" in path else "sale"
            full_search_url = f"{base_url}{path}"
            time.sleep(self.source.default_delay_seconds)
            result.pages_visited += 1

            try:
                with httpx.Client(timeout=15.0, follow_redirects=True, headers=headers) as client:
                    resp = client.get(full_search_url)
                    if resp.status_code == 404:
                        # Tenta sem www
                        resp = client.get(f"https://{self.source.domain}{path}")
                    if resp.status_code in (403, 429):
                        logger.warning("Bloqueio %s em %s", resp.status_code, full_search_url)
                        result.http_errors += 1
                        continue
                    if resp.status_code != 200:
                        continue
                    html = resp.text
            except Exception as e:
                logger.warning("Falha ao consultar %s: %s", full_search_url, e)
                result.http_errors += 1
                continue

            soup = BeautifulSoup(html, "html.parser")
            cards = [a for a in soup.find_all("a", href=True) if "/imovel/" in a["href"]]

            for card in cards:
                result.items_found += 1
                try:
                    href = card.get("href")
                    if not href or href in seen_urls:
                        continue
                    seen_urls.add(href)

                    canonical_url = href if href.startswith("http") else f"{base_url}{href}"
                    tokens = [s.strip() for s in card.stripped_strings if s.strip()]
                    if not tokens:
                        continue

                    # Extrai ID do final da URL
                    parts = href.strip("/").split("/")
                    ext_id = parts[-1] if parts else f"tec-{len(seen_urls)}"

                    # Extrai título legível ignorando contadores curtos como badges de foto ('18', '22')
                    candidates_title = [
                        t for t in tokens
                        if not (t.isdigit() and len(t) <= 3)
                        and t.lower() not in ("venda", "locação", "aluguel")
                    ]
                    title = candidates_title[0] if candidates_title else (tokens[0] if tokens else f"Imóvel em São Paulo ({self.source.name})")
                    price = None
                    area = None
                    quartos = None
                    vagas = None
                    bairro = "São Paulo"
                    address = "São Paulo, SP"

                    # Varre tokens
                    for tok in tokens:
                        if "R$" in tok and price is None:
                            price = parse_brl_price(tok)
                        elif "m²" in tok and area is None:
                            area = parse_area_m2(tok)
                        elif "quarto" in tok.lower() or "dormitório" in tok.lower():
                            quartos = parse_integer(tok)
                        elif "vaga" in tok.lower():
                            vagas = parse_integer(tok)
                        elif any(c in tok.lower() for c in ["são paulo", "sp"]):
                            address = tok
                            if "-" in tok:
                                clean = tok.split("-")[0].strip()
                                if clean:
                                    bairro = clean

                    prop_type = "apartamento"
                    if "casa" in title.lower() or "sobrado" in title.lower():
                        prop_type = "casa"
                    elif "cobertura" in title.lower():
                        prop_type = "cobertura"
                    elif "terreno" in title.lower() or "lote" in title.lower():
                        prop_type = "terreno"

                    price_per_m2 = compute_price_per_m2(price, area)

                    item = {
                        "source_id": self.source.id,
                        "external_id": ext_id,
                        "canonical_url": canonical_url,
                        "title": title,
                        "operation": op,
                        "property_type": prop_type,
                        "price": price if op == "sale" else None,
                        "rent_price": price if op == "rent" else None,
                        "condo_fee": None,
                        "property_tax": None,
                        "price_per_m2": price_per_m2,
                        "area_useful_m2": area,
                        "area_total_m2": area,
                        "bedrooms": quartos,
                        "bathrooms": 2,
                        "parking_spaces": vagas,
                        "state": "SP",
                        "city": "São Paulo",
                        "neighborhood": bairro,
                        "address_public": address,
                        "status": "active",
                        "content_hash": compute_content_hash(canonical_url, title, price),
                    }
                    item["data_completeness"] = compute_completeness(item)

                    if price or area:
                        result.items_valid.append(item)
                    else:
                        result.items_rejected.append({"url": canonical_url, "reason": "Preço e área nulos"})

                except Exception as e:
                    logger.error("Erro processando card em %s: %s", self.source.name, e)
                    result.parse_errors += 1

        result.summary = (
            f"Coleta {self.source.name} concluída: {len(result.items_valid)} anúncios válidos extraídos."
        )
        return result
