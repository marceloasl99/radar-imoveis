"""Coletor Lopes (lopes.com.br) — lê o estado Angular (`ng-state`) das páginas de busca.

Cada página de busca traz `products.content` com até 23 imóveis e `products.totalPages`.
A paginação é por caminho: `/busca/venda/br/sp/sao-paulo/apartamento/pagina/N`.
"""

import json
import logging
import re
from collections.abc import Callable
from typing import ClassVar

from bs4 import BeautifulSoup

from ..domain.geo_sp import BAIRROS_SP, strip_accents
from ..domain.normalization import parse_brl_price
from ..domain.policies import BlockedError
from ..settings import settings
from .base import BaseCollector, CollectionResult
from .common import build_item, is_acceptable
from .http_html import make_client, polite_get

logger = logging.getLogger(__name__)


def parse_ng_state_products(html: str) -> tuple[list[dict], int]:
    """Extrai (produtos, total_de_paginas) do script ng-state. (lista vazia, 0) se ausente."""
    soup = BeautifulSoup(html, "html.parser")
    script = soup.find("script", id="ng-state")
    if not script or not script.string:
        return [], 0
    try:
        data = json.loads(script.string)
    except Exception:
        return [], 0
    for v in data.values():
        if isinstance(v, dict) and isinstance(v.get("b"), dict) and "products" in v["b"]:
            prods = v["b"]["products"]
            return list(prods.get("content") or []), int(prods.get("totalPages") or 0)
    return [], 0


def product_to_item(prod: dict, source_id: int, operation: str, base_url: str) -> dict | None:
    sku = prod.get("sku") or prod.get("id")
    if not sku:
        return None
    url = f"{base_url}/imovel/{sku}/"
    price = parse_brl_price(prod.get("sellingPriceFormat") or prod.get("priceFormat") or "")
    condo = None
    sub = prod.get("subPrice") or ""
    if "condom" in sub.lower():
        condo = parse_brl_price(sub)
    area = bed = bath = park = suites = None
    for attr in prod.get("attributes", []) or []:
        atype, aval = attr.get("type", ""), str(attr.get("value", ""))
        m = re.search(r"(\d+(?:[.,]\d+)?)", aval)
        if not m:
            continue
        num = float(m.group(1).replace(",", "."))
        if atype == "area_attr":
            area = num
        elif atype == "bedroom_attr":
            bed = int(num)
        elif atype == "bathroom_attr":
            bath = int(num)
        elif atype == "parking_lots_attr":
            park = int(num)
        elif atype == "suite_attr":
            suites = int(num)
    neighborhood_text = prod.get("neighborhood") or ""
    street = prod.get("street") or None
    title = prod.get("name") or prod.get("imageAlternateText") or ""
    return build_item(
        source_id=source_id,
        canonical_url=url,
        operation=operation,
        title=title,
        external_id=sku,
        price=price,
        area_useful_m2=area,
        bedrooms=bed,
        bathrooms=bath,
        suites=suites,
        parking_spaces=park,
        condo_fee=condo,
        neighborhood_text=neighborhood_text,
        street=street,
        type_hint=prod.get("type"),
    )


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", strip_accents(name).lower()).strip("-")


# A busca da Lopes devolve no máximo 20 páginas por consulta; para ir além, a consulta é
# repartida por bairro quando a consulta geral atinge esse teto.
LOPES_PAGE_CAP = 20
BAIRRO_SLUGS: list[str] = list(dict.fromkeys(_slug(b) for b in BAIRROS_SP))


class LopesCollector(BaseCollector):
    BASE_URL = "https://www.lopes.com.br"

    TIPOS: ClassVar[list[str]] = ["apartamento", "casa", "cobertura", "comercial", "terreno", ""]
    OPERACOES: ClassVar[list[tuple[str, str]]] = [("sale", "venda"), ("rent", "aluguel")]
    split_by_neighborhood: bool = True

    def collect(
        self,
        profile=None,
        dry_run: bool = False,
        max_pages: int | None = None,
        log_callback: Callable[[str], None] | None = None,
        on_batch: Callable[[list[dict]], None] | None = None,
    ) -> CollectionResult:
        self.check_permissions()
        result = CollectionResult()
        max_pages = max_pages or self.source.max_pages or settings.max_pages_per_query
        max_items = settings.max_items_per_source

        def _log(msg: str):
            logger.info("[Lopes] %s", msg)
            if log_callback:
                log_callback(msg)

        seen: set[str] = set()
        batch: list[dict] = []

        def _flush():
            if on_batch and batch:
                on_batch(list(batch))
                batch.clear()

        def _run_query(client, op: str, base: str, label: str) -> int:
            """Percorre as páginas de uma consulta. Devolve o total de páginas informado pela fonte."""
            page, total_pages, empty_streak = 1, 1, 0
            while page <= total_pages and page <= max_pages:
                url = base if page == 1 else f"{base}/pagina/{page}"
                result.pages_visited += 1
                try:
                    resp = polite_get(client, url, self.source.default_delay_seconds)
                except BlockedError:
                    raise
                except Exception as e:
                    logger.warning("Falha em %s: %s", url, e)
                    result.http_errors += 1
                    return total_pages
                if resp.status_code != 200:
                    result.http_errors += 1
                    return total_pages
                prods, tp = parse_ng_state_products(resp.text)
                if page == 1:
                    total_pages = tp or 1
                    _log(f"{label}: {total_pages} páginas (limite {max_pages})")
                new_here = 0
                for prod in prods:
                    result.items_found += 1
                    try:
                        item = product_to_item(prod, self.source.id, op, self.BASE_URL)
                    except Exception as e:
                        result.parse_errors += 1
                        logger.debug("Erro no produto Lopes: %s", e)
                        continue
                    if not item or item["external_id"] in seen:
                        continue
                    seen.add(item["external_id"])
                    if is_acceptable(item):
                        result.items_valid.append(item)
                        batch.append(item)
                        new_here += 1
                    else:
                        result.items_rejected.append({"url": item["canonical_url"], "reason": "sem preço e sem área"})
                if len(batch) >= settings.commit_batch_size:
                    _flush()
                empty_streak = empty_streak + 1 if new_here == 0 else 0
                if not prods or empty_streak >= 3 or len(result.items_valid) >= max_items:
                    break
                page += 1
            return total_pages

        with make_client() as client:
            for op, op_path in self.OPERACOES:
                for tipo in self.TIPOS:
                    city_base = f"{self.BASE_URL}/busca/{op_path}/br/sp/sao-paulo"
                    base = city_base + (f"/{tipo}" if tipo else "")
                    tp = _run_query(client, op, base, f"{op_path}/{tipo or 'todos'}")
                    if len(result.items_valid) >= max_items:
                        break
                    if tp >= LOPES_PAGE_CAP and tipo and self.split_by_neighborhood:
                        for slug in BAIRRO_SLUGS:
                            _run_query(client, op, f"{city_base}/{slug}/{tipo}", f"{op_path}/{slug}/{tipo}")
                            if len(result.items_valid) >= max_items:
                                break
                if len(result.items_valid) >= max_items:
                    _log(f"Teto de {max_items} itens atingido nesta execução.")
                    break
        _flush()
        result.summary = f"Lopes: {len(result.items_valid)} anúncios válidos em {result.pages_visited} páginas."
        _log(result.summary)
        return result
