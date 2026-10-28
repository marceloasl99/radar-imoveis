import logging
import re
import time

import httpx
from bs4 import BeautifulSoup

from ..domain.normalization import (
    compute_completeness,
    compute_content_hash,
    compute_price_per_m2,
    parse_brl_price,
)
from ..domain.policies import BlockedError
from .base import BaseCollector, CollectionResult

logger = logging.getLogger(__name__)


class LopesCollector(BaseCollector):
    """
    Coletor para a Lopes Imóveis (São Paulo, SP).
    Extrai anúncios reais diretamente das páginas de listagem públicas.
    """

    BASE_URL = "https://www.lopes.com.br"

    def collect(self, profile=None, dry_run: bool = False, max_pages: int = 3) -> CollectionResult:
        self.check_permissions()
        result = CollectionResult()

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        }

        # Páginas de busca de venda e aluguel em SP
        search_urls = [
            ("sale", f"{self.BASE_URL}/busca/venda/br/sp/sao-paulo"),
            ("rent", f"{self.BASE_URL}/busca/aluguel/br/sp/sao-paulo"),
        ]

        seen_urls = set()

        for op, base_search in search_urls:
            for page in range(1, max_pages + 1):
                url = f"{base_search}?pagina={page}"
                time.sleep(self.source.default_delay_seconds)
                result.pages_visited += 1

                try:
                    with httpx.Client(timeout=20.0, follow_redirects=True, headers=headers) as client:
                        resp = client.get(url)
                        if resp.status_code in (403, 429):
                            raise BlockedError(f"Acesso bloqueado HTTP {resp.status_code} na Lopes")
                        resp.raise_for_status()
                        html = resp.text
                except Exception as e:
                    logger.warning("Falha ao consultar página %s da Lopes: %s", url, e)
                    result.http_errors += 1
                    continue

                soup = BeautifulSoup(html, "html.parser")
                cards = soup.find_all("a", href=re.compile(r"^/imovel/"))

                if not cards:
                    logger.info("Nenhum card encontrado na página %s da Lopes", url)
                    break

                for card in cards:
                    result.items_found += 1
                    try:
                        href = card.get("href")
                        if not href or href in seen_urls:
                            continue
                        seen_urls.add(href)

                        canonical_url = f"{self.BASE_URL}{href}"
                        tokens = [s.strip() for s in card.stripped_strings if s.strip()]
                        if not tokens:
                            continue

                        # Extrai ID
                        ext_id = None
                        parts = href.strip("/").split("/")
                        if len(parts) >= 2:
                            ext_id = parts[1]

                        # Extrai Preço e Condo
                        price = None
                        condo = None
                        area = None
                        quartos = None
                        banheiros = None
                        vagas = None
                        prop_type = "Apartamento"
                        bairro = "São Paulo"
                        address = "São Paulo, SP"

                        for tok in tokens:
                            if tok.startswith("R$") and price is None:
                                price = parse_brl_price(tok)
                            elif tok.startswith("Condo"):
                                condo = parse_brl_price(tok)
                            elif re.search(r"\d+\s*m²", tok):
                                m_area = re.search(r"(\d+)\s*m²", tok)
                                if m_area:
                                    area = float(m_area.group(1))
                            elif "quarto" in tok:
                                m_q = re.search(r"(\d+)", tok)
                                if m_q:
                                    quartos = int(m_q.group(1))
                            elif "banheiro" in tok:
                                m_b = re.search(r"(\d+)", tok)
                                if m_b:
                                    banheiros = int(m_b.group(1))
                            elif "vaga" in tok:
                                m_v = re.search(r"(\d+)", tok)
                                if m_v:
                                    vagas = int(m_v.group(1))
                            elif any(t in tok.lower() for t in ["apartamento", "casa", "sobrado", "cobertura", "studio", "loft", "sala"]):
                                prop_type = tok.capitalize()
                            elif "- São Paulo" in tok:
                                address = tok
                                clean_end = tok.replace("- São Paulo", "").strip()
                                if "," in clean_end:
                                    bairro = clean_end.split(",")[-1].strip()
                                else:
                                    bairro = clean_end.strip()

                        title = f"{prop_type} com {quartos or ''} quartos no {bairro}"
                        if len(tokens) > 1 and not tokens[1].startswith("R$") and not "m²" in tokens[1]:
                            title = f"{tokens[1]} em {bairro} - São Paulo"

                        price_per_m2 = compute_price_per_m2(price, area)

                        item = {
                            "source_id": self.source.id,
                            "external_id": ext_id or f"lopes-{len(seen_urls)}",
                            "canonical_url": canonical_url,
                            "title": title,
                            "operation": op,
                            "property_type": prop_type.lower(),
                            "price": price if op == "sale" else None,
                            "rent_price": price if op == "rent" else None,
                            "condo_fee": condo,
                            "property_tax": None,
                            "price_per_m2": price_per_m2,
                            "area_useful_m2": area,
                            "area_total_m2": area,
                            "bedrooms": quartos,
                            "bathrooms": banheiros,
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
                        logger.error("Erro ao processar card Lopes: %s", e)
                        result.parse_errors += 1

        result.summary = (
            f"Coleta Lopes SP concluída: {len(result.items_valid)} anúncios válidos extraídos "
            f"em {result.pages_visited} páginas."
        )
        return result
