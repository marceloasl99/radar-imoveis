"""Coletor genérico para sites de imobiliárias (connector_type = http_html).

Estratégia em ordem de confiabilidade:
  1. Sitemap XML (robots.txt -> Sitemap:, /sitemap.xml, índices) filtrando URLs de anúncio;
     cada URL de anúncio é lida uma vez e os dados vêm do JSON-LD / meta tags.
  2. Fallback: descoberta de rotas de catálogo na home e leitura de cards de listagem.
"""

import logging
import re
from collections.abc import Callable
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from ..domain.normalization import parse_area_m2, parse_brl_price, parse_integer
from ..domain.policies import BlockedError
from ..settings import settings
from .base import BaseCollector, CollectionResult
from .common import build_item, is_acceptable
from .http_html import make_client, polite_get
from .jsonld import extract_structured

logger = logging.getLogger(__name__)

LISTING_URL_KEYS = (
    "/imovel/", "/imoveis/", "/apartamento", "/casa", "/cobertura", "/comprar/", "/alugar/",
    "/venda/", "/aluguel/", "/locacao/", "/detalhe", "/empreendimento/", "/lancamento",
    "/terreno", "/comercial", "/sala", "/studio", "/kitnet", "/sobrado",
)
NON_LISTING_HINTS = ("blog", "noticia", "contato", "sobre", "politica", "termos", "login", "cadastro", "anuncie", "/busca", "/pesquisa", "/tag/", "/categoria")
CATALOG_KEYS = ("/imoveis", "/venda", "/comprar", "/alugar", "/aluguel", "/busca", "/buscar", "/pesquisa", "/locacao")


LISTING_SIGNALS = ("-a-venda", "-venda-", "venda-", "alug", "locacao", "quarto", "dorm", "suite", "vaga", "-m2", "-m-", "metros", "apartamento-", "casa-", "cobertura-", "/imovel/", "/id-", "codigo", "ref-")


def listing_url_priority(url: str) -> int:
    """Quanto menor, mais parece a página de um anúncio individual (e não uma landing page)."""
    low = url.lower()
    score = 0
    score -= sum(2 for k in LISTING_SIGNALS if k in low)
    score -= 3 if re.search(r"\d{3,}", urlparse(low).path) else 0
    score += 4 if any(k in low for k in ("/precos", "/imobiliaria", "/bairro", "/regiao", "/cidade", "/lancamentos")) else 0
    return score


def looks_like_listing_url(url: str) -> bool:
    low = url.lower()
    path = urlparse(low).path
    if any(h in low for h in NON_LISTING_HINTS):
        return False
    if not any(k in path for k in LISTING_URL_KEYS):
        return False
    # URL de anúncio costuma ter código numérico ou slug longo
    return re.search(r"\d{2,}", path) is not None or path.count("-") >= 3


class GenericCollector(BaseCollector):
    def __init__(self, source):
        super().__init__(source)
        self.base_candidates = [f"https://www.{source.domain}", f"https://{source.domain}", f"http://www.{source.domain}"]
        self.default_paths = [
            "/imoveis/para-vender/sao-paulo", "/imoveis/venda", "/imoveis/a-venda", "/imoveis/sp/sao-paulo",
            "/comprar/sp/sao-paulo", "/venda/sp/sao-paulo", "/imoveis/para-alugar/sao-paulo", "/imoveis/aluguel",
            "/alugar/sp/sao-paulo", "/imoveis", "/busca",
        ]

    # --------------------------------------------------------------- sitemap
    def _sitemap_urls(self, client, base: str, delay: float, limit: int) -> list[str]:
        candidates: list[str] = []
        try:
            r = polite_get(client, f"{base}/robots.txt", delay)
            if r.status_code == 200:
                candidates += re.findall(r"(?im)^sitemap:\s*(\S+)", r.text)
        except BlockedError:
            raise
        except Exception:
            pass
        candidates += [f"{base}/sitemap.xml", f"{base}/sitemap_index.xml", f"{base}/sitemap-imoveis.xml"]
        seen_sm: set[str] = set()
        urls: list[str] = []
        queue = list(dict.fromkeys(candidates))
        while queue and len(seen_sm) < 25:
            sm = queue.pop(0)
            if sm in seen_sm:
                continue
            seen_sm.add(sm)
            try:
                r = polite_get(client, sm, delay)
            except BlockedError:
                raise
            except Exception:
                continue
            if r.status_code != 200 or "<" not in r.text[:200]:
                continue
            soup = BeautifulSoup(r.text, "xml")
            if soup.find("sitemapindex"):
                subs = [loc.get_text(strip=True) for loc in soup.find_all("loc")]
                subs.sort(key=lambda u: 0 if any(k in u.lower() for k in ("imov", "venda", "alug", "prop", "listing")) else 1)
                queue.extend(subs)
                continue
            for loc in soup.find_all("loc"):
                u = loc.get_text(strip=True)
                if looks_like_listing_url(u):
                    urls.append(u)
            if len(urls) >= limit * 20:
                break
        urls = list(dict.fromkeys(urls))
        urls.sort(key=listing_url_priority)
        return urls[:limit]

    def _item_from_detail(self, client, url: str, delay: float) -> dict | None:
        r = polite_get(client, url, delay)
        if r.status_code != 200:
            return None
        data = extract_structured(r.text)
        if not data:
            return None
        low = url.lower() + " " + (data.get("title") or "").lower()
        op = "rent" if any(k in low for k in ("alug", "locac", "aluguel")) else "sale"
        return build_item(
            source_id=self.source.id,
            canonical_url=str(r.url) if r.url else url,
            operation=op,
            title=data.get("title"),
            external_id=self._ext_id(url),
            price=data.get("price"),
            area_useful_m2=data.get("area"),
            bedrooms=data.get("bedrooms"),
            bathrooms=data.get("bathrooms"),
            suites=data.get("suites"),
            parking_spaces=data.get("parking_spaces"),
            condo_fee=data.get("condo_fee"),
            property_tax=data.get("property_tax"),
            neighborhood_text=data.get("neighborhood"),
            street=data.get("street"),
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
            description_excerpt=data.get("description"),
            city_text=data.get("city"),
        )

    @staticmethod
    def _ext_id(url: str) -> str:
        path = urlparse(url).path.strip("/")
        m = re.search(r"(\d{3,})", path)
        return m.group(1) if m else (path.split("/")[-1] or path)[:200]

    # ---------------------------------------------------------- cards fallback
    def _discover_paths(self, client, base: str, delay: float) -> list[str]:
        try:
            r = polite_get(client, base, delay)
        except BlockedError:
            raise
        except Exception:
            return []
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        found: list[str] = []
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.startswith(("#", "javascript", "tel:", "mailto:")):
                continue
            p = urlparse(href)
            if p.netloc and self.source.domain not in p.netloc:
                continue
            path = p.path + (f"?{p.query}" if p.query else "")
            if any(k in p.path.lower() for k in CATALOG_KEYS) and not any(h in path.lower() for h in NON_LISTING_HINTS[:8]):
                if path not in found:
                    found.append(path)
        return found[:8]

    def _items_from_cards(self, html: str, base: str, op: str, seen: set[str]) -> list[dict]:
        soup = BeautifulSoup(html, "html.parser")
        items: list[dict] = []
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            full = urljoin(base + "/", href)
            if not looks_like_listing_url(full) or full in seen:
                continue
            tokens = [s.strip() for s in a.stripped_strings if s.strip()]
            if not tokens:
                continue
            seen.add(full)
            price = area = bed = bath = park = None
            loc_text = None
            for tok in tokens:
                low = tok.lower()
                if "r$" in low and price is None:
                    price = parse_brl_price(tok)
                elif ("m²" in low or "m2" in low) and area is None:
                    area = parse_area_m2(tok)
                elif any(k in low for k in ("quarto", "dorm", "suíte")) and bed is None:
                    bed = parse_integer(tok)
                elif "banheiro" in low and bath is None:
                    bath = parse_integer(tok)
                elif any(k in low for k in ("vaga", "garagem")) and park is None:
                    park = parse_integer(tok)
                elif ("são paulo" in low or " sp" in low or "," in tok) and loc_text is None and len(tok) < 120:
                    loc_text = tok
            title_cands = [t for t in tokens if len(t) > 10 and "r$" not in t.lower()]
            title = title_cands[0] if title_cands else tokens[0]
            item = build_item(
                source_id=self.source.id,
                canonical_url=full,
                operation=op,
                title=title,
                external_id=self._ext_id(full),
                price=price,
                area_useful_m2=area,
                bedrooms=bed,
                bathrooms=bath,
                parking_spaces=park,
                neighborhood_text=loc_text,
            )
            items.append(item)
        return items

    # ----------------------------------------------------------------- main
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
        delay = self.source.default_delay_seconds
        detail_budget = max_pages or self.source.max_pages or settings.enrich_limit_per_run

        def _log(msg: str):
            logger.info("[%s] %s", self.source.name, msg)
            if log_callback:
                log_callback(msg)

        batch: list[dict] = []

        def _accept(item: dict):
            if is_acceptable(item):
                result.items_valid.append(item)
                batch.append(item)
                if on_batch and len(batch) >= settings.commit_batch_size:
                    on_batch(list(batch))
                    batch.clear()
            else:
                result.items_rejected.append({"url": item["canonical_url"], "reason": "sem preço e sem área"})

        with make_client() as client:
            base = self.base_candidates[0]
            for cand in self.base_candidates:
                try:
                    r = polite_get(client, cand, delay)
                    if r.status_code == 200:
                        base = f"{r.url.scheme}://{r.url.host}"
                        break
                except BlockedError:
                    raise
                except Exception:
                    result.http_errors += 1
            # 1) Sitemap + páginas de detalhe
            try:
                urls = self._sitemap_urls(client, base, delay, limit=detail_budget)
            except BlockedError:
                raise
            except Exception as e:
                logger.warning("Sitemap de %s falhou: %s", self.source.name, e)
                result.parse_errors += 1
                urls = []
            if urls:
                _log(f"Sitemap: {len(urls)} URLs de anúncio candidatas; lendo até {detail_budget} páginas de detalhe")
                seen: set[str] = set()
                for u in urls[:detail_budget]:
                    result.pages_visited += 1
                    result.items_found += 1
                    try:
                        item = self._item_from_detail(client, u, delay)
                    except BlockedError:
                        raise
                    except Exception as e:
                        result.http_errors += 1
                        logger.debug("Detalhe falhou %s: %s", u, e)
                        continue
                    if not item or item["canonical_url"] in seen:
                        continue
                    seen.add(item["canonical_url"])
                    _accept(item)
            # 2) Fallback por cards quando o sitemap não rendeu
            if not result.items_valid:
                paths = ["/"] + self._discover_paths(client, base, delay)
                paths += [p for p in self.default_paths if p not in paths]
                _log(f"Sem sitemap útil; testando {len(paths)} rotas de catálogo")
                seen_c: set[str] = set()
                for path in paths:
                    op = "rent" if any(k in path.lower() for k in ("alug", "locac")) else "sale"
                    url = path if path.startswith("http") else f"{base}{path}"
                    result.pages_visited += 1
                    try:
                        r = polite_get(client, url, delay)
                    except BlockedError:
                        raise
                    except Exception:
                        result.http_errors += 1
                        continue
                    if r.status_code != 200:
                        result.http_errors += 1 if r.status_code >= 500 else 0
                        continue
                    items = self._items_from_cards(r.text, base, op, seen_c)
                    result.items_found += len(items)
                    for it in items:
                        _accept(it)
                    if len(result.items_valid) >= 60:
                        break
        if on_batch and batch:
            on_batch(list(batch))
        result.summary = f"{self.source.name}: {len(result.items_valid)} válidos, {len(result.items_rejected)} rejeitados, {result.pages_visited} páginas."
        _log(result.summary)
        return result
