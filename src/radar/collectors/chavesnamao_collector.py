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


class ChavesNaMaoCollector(BaseCollector):
    """
    Coletor para Chaves na Mão (São Paulo, SP).
    Extrai anúncios reais de imobiliárias e corretores da capital paulista.
    """

    BASE_URL = "https://www.chavesnamao.com.br"

    def collect(self, profile=None, dry_run: bool = False, max_pages: int = 2) -> CollectionResult:
        self.check_permissions()
        result = CollectionResult()

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        }

        urls = [
            ("sale", f"{self.BASE_URL}/imoveis-a-venda/sp-sao-paulo/"),
            ("rent", f"{self.BASE_URL}/imoveis-para-alugar/sp-sao-paulo/"),
        ]

        seen_urls = set()

        for op, base_url in urls:
            time.sleep(self.source.default_delay_seconds)
            result.pages_visited += 1

            try:
                with httpx.Client(timeout=20.0, follow_redirects=True, headers=headers) as client:
                    resp = client.get(base_url)
                    if resp.status_code in (403, 429):
                        raise BlockedError(f"Acesso bloqueado HTTP {resp.status_code} no Chaves na Mão")
                    resp.raise_for_status()
                    html = resp.text
            except Exception as e:
                logger.warning("Falha ao consultar %s no Chaves na Mão: %s", base_url, e)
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

                    canonical_url = f"{self.BASE_URL}{href}" if href.startswith("/") else href
                    tokens = [s.strip() for s in card.stripped_strings if s.strip()]
                    if not tokens:
                        continue

                    # Extrai ID da URL: /id-12345/
                    m_id = re.search(r"id-(\d+)", href)
                    ext_id = m_id.group(1) if m_id else None

                    title = tokens[0]
                    price = None
                    area = None
                    quartos = None
                    vagas = None
                    bairro = "São Paulo"
                    address = "São Paulo, SP"

                    # 1. Extração no título primeiro
                    m_p_title = re.search(r"R\$\s*([\d\.]+(?:,\d{2})?)", title)
                    if m_p_title:
                        price = parse_brl_price(m_p_title.group(0))

                    m_q_title = re.search(r"(\d+)\s*(?:dormitório|quarto|suíte)", title, re.IGNORECASE)
                    if m_q_title:
                        quartos = int(m_q_title.group(1))

                    m_a_title = re.search(r"(\d+)\s*m²", title, re.IGNORECASE)
                    if m_a_title:
                        area = float(m_a_title.group(1))

                    # 2. Varredura nos tokens adicionais
                    for tok in tokens:
                        if "R$" in tok and price is None:
                            price = parse_brl_price(tok)
                        elif "m²" in tok and area is None:
                            m_a = re.search(r"(\d+)\s*m²", tok)
                            if m_a:
                                area = float(m_a.group(1))
                        elif "São Paulo/SP" in tok:
                            address = tok
                            bairro_candidate = tok.replace(", São Paulo/SP", "").replace("São Paulo/SP", "").strip()
                            if bairro_candidate:
                                bairro = bairro_candidate

                    # Fallback de área caso 'm²' esteja separado do número
                    if area is None:
                        for i, tok in enumerate(tokens):
                            if tok == "m²" and i > 0 and tokens[i - 1].isdigit():
                                area = float(tokens[i - 1])

                    prop_type = "apartamento"
                    if "casa" in title.lower() or "sobrado" in title.lower():
                        prop_type = "casa"
                    elif "cobertura" in title.lower():
                        prop_type = "cobertura"
                    elif "comercial" in title.lower() or "sala" in title.lower():
                        prop_type = "comercial"

                    price_per_m2 = compute_price_per_m2(price, area)

                    item = {
                        "source_id": self.source.id,
                        "external_id": ext_id or f"cnm-{len(seen_urls)}",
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
                    logger.error("Erro ao processar card Chaves na Mão: %s", e)
                    result.parse_errors += 1

        result.summary = (
            f"Coleta Chaves na Mão SP concluída: {len(result.items_valid)} anúncios válidos extraídos."
        )
        return result
