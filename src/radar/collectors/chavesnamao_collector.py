"""Coletor Chaves na Mão — lê os blocos `listingPreview` embutidos no HTML (dados estruturados
do framework da página). Paginação por `?pagina=N`, 15 anúncios por página."""

import json
import logging
import re
from collections.abc import Callable
from typing import ClassVar

from ..domain.normalization import parse_bedrooms_text
from ..domain.policies import BlockedError
from ..settings import settings
from .base import BaseCollector, CollectionResult
from .common import build_item, is_acceptable
from .http_html import make_client, polite_get

logger = logging.getLogger(__name__)

_MARK = '\\"listingPreview\\":'


def _balanced(s: str, start: int) -> str | None:
    depth = 0
    for i in range(start, len(s)):
        c = s[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[start : i + 1]
    return None


def parse_listing_previews(html: str) -> tuple[list[dict], int]:
    """Extrai (lista de previews, total_de_paginas) do HTML da listagem."""
    previews: list[dict] = []
    for m in re.finditer(re.escape(_MARK), html):
        raw = _balanced(html, m.end())
        if not raw:
            continue
        txt = raw.replace('\\"', '"').replace("\\\\", "\\")
        try:
            previews.append(json.loads(txt))
        except Exception:
            continue
    m_tp = re.search(r'\\"totalPages\\":(\d+)', html)
    total_pages = int(m_tp.group(1)) if m_tp else 0
    return previews, total_pages


def _num(v) -> float | None:
    if v is None or v == "$undefined":
        return None
    try:
        return float(str(v).replace(",", "."))
    except Exception:
        return None


def preview_to_item(p: dict, source_id: int, base_url: str) -> dict | None:
    url_path = p.get("url")
    pid = p.get("id")
    if not url_path or pid is None:
        return None
    op = "rent" if p.get("transaction") == "rent" else "sale"
    price_val = _num(p.get("price"))
    price = round(price_val * 100) if price_val else None
    area = _num(p.get("area"))
    street = p.get("street") or None
    number = p.get("addressNumber")
    address = f"{street}, {number}" if street and number and number != "$undefined" else street
    return build_item(
        source_id=source_id,
        canonical_url=f"{base_url}{url_path}",
        operation=op,
        title=p.get("title") or "",
        external_id=str(pid),
        price=price,
        area_useful_m2=area,
        bedrooms=parse_bedrooms_text(p.get("bedrooms")),
        bathrooms=parse_bedrooms_text(p.get("bathrooms")),
        parking_spaces=parse_bedrooms_text(p.get("garages")),
        neighborhood_text=p.get("location"),
        street=street,
        address_public=address,
        latitude=_num(p.get("lat")),
        longitude=_num(p.get("lon")),
        type_hint=p.get("realtyType"),
    )


class ChavesNaMaoCollector(BaseCollector):
    BASE_URL = "https://www.chavesnamao.com.br"

    ROUTES: ClassVar[list[str]] = [
        "/apartamentos-a-venda/sp-sao-paulo/",
        "/casas-a-venda/sp-sao-paulo/",
        "/imoveis-a-venda/sp-sao-paulo/",
        "/apartamentos-para-alugar/sp-sao-paulo/",
        "/casas-para-alugar/sp-sao-paulo/",
        "/imoveis-para-alugar/sp-sao-paulo/",
    ]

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
            logger.info("[ChavesNaMao] %s", msg)
            if log_callback:
                log_callback(msg)

        seen: set[str] = set()
        batch: list[dict] = []

        def _flush():
            if on_batch and batch:
                on_batch(list(batch))
                batch.clear()

        with make_client() as client:
            for route in self.ROUTES:
                page, total_pages, empty_streak = 1, 1, 0
                while page <= total_pages and page <= max_pages:
                    url = f"{self.BASE_URL}{route}" + (f"?pagina={page}" if page > 1 else "")
                    result.pages_visited += 1
                    try:
                        resp = polite_get(client, url, self.source.default_delay_seconds)
                    except BlockedError:
                        raise
                    except Exception as e:
                        logger.warning("Falha em %s: %s", url, e)
                        result.http_errors += 1
                        break
                    if resp.status_code != 200:
                        result.http_errors += 1
                        break
                    previews, tp = parse_listing_previews(resp.text)
                    if page == 1:
                        total_pages = tp or 1
                        _log(f"{route}: {total_pages} páginas disponíveis (limite {max_pages})")
                    new_here = 0
                    for p in previews:
                        result.items_found += 1
                        try:
                            item = preview_to_item(p, self.source.id, self.BASE_URL)
                        except Exception as e:
                            result.parse_errors += 1
                            logger.debug("Erro no preview: %s", e)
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
                    if not previews or empty_streak >= 3 or len(result.items_valid) >= max_items:
                        break
                    page += 1
                if len(result.items_valid) >= max_items:
                    _log(f"Teto de {max_items} itens atingido nesta execução.")
                    break
        _flush()
        result.summary = f"Chaves na Mão: {len(result.items_valid)} anúncios válidos em {result.pages_visited} páginas."
        _log(result.summary)
        return result
