"""
Coletor baseado em Navegador Headless Linux (Playwright / Chromium).
Permite navegar em sites de imobiliárias executando JavaScript completo,
contornando SPAs (React, Vue, Angular), simulando rolagem e interação humana.
"""

import logging
from collections.abc import Callable

from bs4 import BeautifulSoup

from ..domain.normalization import (
    extract_publication_date,
    parse_area_m2,
    parse_brl_price,
    parse_integer,
)
from ..settings import settings
from .base import BaseCollector, CollectionResult
from .common import build_item, is_acceptable

logger = logging.getLogger(__name__)


class HeadlessBrowserCollector(BaseCollector):
    """
    Coleta dados usando uma instância oculta (headless) do Chromium no Linux.
    Executa scripts do site, rola a página suavemente e extrai os imóveis renderizados.
    """

    USER_AGENT = settings.user_agent

    def __init__(self, source):
        super().__init__(source)
        self.search_paths = [
            "/imoveis/para-vender/sao-paulo",
            "/imoveis/venda",
            "/venda/sp/sao-paulo",
            "/imoveis/sp/sao-paulo",
            "/comprar/sp/sao-paulo",
            "/imoveis/para-alugar/sao-paulo",
            "/alugar/sp/sao-paulo",
        ]

    def collect(
        self,
        profile=None,
        dry_run: bool = False,
        max_pages: int = 2,
        log_callback: Callable[[str], None] | None = None,
    ) -> CollectionResult:
        self.check_permissions()
        result = CollectionResult()

        def _log(msg: str):
            logger.info("[%s] %s", self.source.name, msg)
            if log_callback:
                log_callback(msg)

        _log(f"Iniciando navegador oculto Chromium para {self.source.name}...")

        base_url = f"https://www.{self.source.domain}"
        seen_urls = set()

        try:
            from playwright.sync_api import (
                sync_playwright,  # opcional: instalado só no modo navegador
            )

            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=[
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-dev-shm-usage",
                        "--disable-gpu",
                    ],
                )
                context = browser.new_context(
                    user_agent=self.USER_AGENT,
                    viewport={"width": 1366, "height": 768},
                    locale="pt-BR",
                )
                page = context.new_page()

                for path in self.search_paths:
                    op = "rent" if any(k in path for k in ["alug", "locacao"]) else "sale"
                    url_test = f"{base_url}{path}"
                    _log(f"Navegando: {url_test}")

                    try:
                        resp = page.goto(url_test, timeout=20000, wait_until="domcontentloaded")
                        if not resp or resp.status in (404, 502, 503):
                            # Tenta sem www
                            url_test = f"https://{self.source.domain}{path}"
                            resp = page.goto(url_test, timeout=15000, wait_until="domcontentloaded")

                        if not resp or resp.status != 200:
                            continue

                        result.pages_visited += 1

                        # Rola a página para disparar lazy loading de cartões
                        page.evaluate("window.scrollTo(0, 800)")
                        page.wait_for_timeout(1500)
                        page.evaluate("window.scrollTo(0, 1600)")
                        page.wait_for_timeout(1500)

                        html = page.content()
                    except Exception as e:
                        _log(f"Aviso ao carregar {url_test}: {e}")
                        result.http_errors += 1
                        continue

                    soup = BeautifulSoup(html, "html.parser")
                    cards = [
                        a for a in soup.find_all("a", href=True)
                        if any(k in a["href"].lower() for k in [
                            "/imovel/", "/imoveis/", "/apartamento/", "/casa/",
                            "/comprar/", "/alugar/", "/venda/", "/detalhe/", "/empreendimento/"
                        ])
                    ]

                    if not cards:
                        continue

                    _log(f"Encontrados {len(cards)} cards na rota {path}")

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

                            parts = href.strip("/").split("/")
                            ext_id = parts[-1] if parts else f"bws-{len(seen_urls)}"

                            candidates_title = [
                                t for t in tokens
                                if not (t.isdigit() and len(t) <= 3)
                                and t.lower() not in ("venda", "locação", "aluguel", "ver mais", "detalhes")
                            ]
                            title = candidates_title[0] if candidates_title else tokens[0]

                            price = area = quartos = vagas = banheiros = None
                            loc_text = None

                            for tok in tokens:
                                low = tok.lower()
                                if "r$" in low and price is None:
                                    price = parse_brl_price(tok)
                                elif ("m²" in low or "m2" in low) and area is None:
                                    area = parse_area_m2(tok)
                                elif ("quarto" in low or "dormitório" in low) and quartos is None:
                                    quartos = parse_integer(tok)
                                elif "banheiro" in low and banheiros is None:
                                    banheiros = parse_integer(tok)
                                elif "vaga" in low and vagas is None:
                                    vagas = parse_integer(tok)
                                elif ("são paulo" in low or " sp" in low) and loc_text is None:
                                    loc_text = tok

                            item = build_item(
                                source_id=self.source.id,
                                canonical_url=canonical_url,
                                operation=op,
                                title=title,
                                external_id=ext_id,
                                price=price,
                                area_useful_m2=area,
                                bedrooms=quartos,
                                bathrooms=banheiros,
                                parking_spaces=vagas,
                                neighborhood_text=loc_text,
                                published_at=extract_publication_date(card),
                            )
                            if is_acceptable(item):
                                result.items_valid.append(item)
                            else:
                                result.items_rejected.append({"url": canonical_url, "reason": "sem preço e sem área"})

                        except Exception as e:
                            logger.error("Erro processando card via browser em %s: %s", self.source.name, e)
                            result.parse_errors += 1

                    # Se achou anúncios nessa rota, não precisa testar as outras rotas idênticas
                    if result.items_valid:
                        break

                browser.close()

        except Exception as e:
            _log(f"Falha ao executar navegador headless: {e}")
            result.parse_errors += 1

        result.summary = (
            f"Navegador oculto para {self.source.name} finalizado: {len(result.items_valid)} anúncios válidos extraídos."
        )
        _log(result.summary)
        return result
