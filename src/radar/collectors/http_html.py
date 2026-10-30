import logging
import time

import httpx

from ..domain.policies import BlockedError
from ..settings import settings
from .base import BaseCollector, CollectionResult

logger = logging.getLogger(__name__)


def default_headers() -> dict:
    return {
        "User-Agent": settings.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9",
    }


def make_client(timeout: float | None = None) -> httpx.Client:
    return httpx.Client(
        timeout=timeout or settings.http_timeout_seconds,
        follow_redirects=True,
        headers=default_headers(),
    )


def polite_get(client: httpx.Client, url: str, delay: float) -> httpx.Response:
    """GET com atraso entre requisições; 403/429 levantam BlockedError (nunca contornar)."""
    time.sleep(max(0.0, delay))
    resp = client.get(url)
    if resp.status_code in (403, 429):
        raise BlockedError(f"HTTP {resp.status_code} em {url}")
    return resp


class HttpHtmlCollector(BaseCollector):
    """Coletor base HTTP para fontes autorizadas (delays conservadores, sem evasão)."""

    def fetch_url(self, url: str) -> str:
        with make_client() as client:
            resp = polite_get(client, url, self.source.default_delay_seconds)
            resp.raise_for_status()
            return resp.text

    def collect(self, profile=None, dry_run: bool = False) -> CollectionResult:
        self.check_permissions()
        return CollectionResult()
