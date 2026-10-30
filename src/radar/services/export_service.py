import csv
import io

from ..domain.validation import flags_from_json
from ..models.listing import Listing

HEADERS = [
    "ID", "Score", "vs. mediana (%)", "Operação", "Tipo", "Título", "Bairro", "Rua", "Preço (R$)", "Preço/m² (R$)",
    "Condomínio (R$)", "IPTU (R$)", "Área Útil (m²)", "Quartos", "Suítes", "Banheiros", "Vagas", "Cidade", "Estado",
    "Qualidade", "Alertas", "Fontes", "Status", "Primeira Vez", "Última Coleta", "URL Original",
]


def _sanitize(val) -> str:
    s = str(val) if val is not None else ""
    return "'" + s if s.startswith(("=", "+", "-", "@")) else s


def _brl(cents: int | None) -> str:
    return f"{cents / 100:.2f}" if cents else ""


def export_listings_to_csv(listings: list[Listing]) -> str:
    """CSV seguro (RFC 4180): neutraliza fórmulas de planilha em células de texto."""
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)
    writer.writerow(HEADERS)
    for it in listings:
        writer.writerow([
            it.id,
            f"{it.opportunity_score:.0f}" if it.opportunity_score is not None else "",
            f"{it.price_vs_median_pct:+.1f}" if it.price_vs_median_pct is not None else "",
            _sanitize(it.operation), _sanitize(it.property_type), _sanitize(it.title),
            _sanitize(it.neighborhood if it.neighborhood != "Desconhecido" else ""), _sanitize(it.street),
            _brl(it.effective_price), _brl(it.price_per_m2), _brl(it.condo_fee), _brl(it.property_tax),
            it.area_useful_m2 or "",
            it.bedrooms if it.bedrooms is not None else "", it.suites if it.suites is not None else "",
            it.bathrooms if it.bathrooms is not None else "", it.parking_spaces if it.parking_spaces is not None else "",
            _sanitize(it.city), _sanitize(it.state),
            f"{it.quality_score:.2f}" if it.quality_score is not None else "",
            _sanitize(", ".join(flags_from_json(it.quality_flags))),
            it.seen_in_sources or 1, _sanitize(it.status),
            it.first_seen_at.strftime("%d/%m/%Y") if it.first_seen_at else "",
            it.last_seen_at.strftime("%d/%m/%Y %H:%M") if it.last_seen_at else "",
            _sanitize(it.canonical_url),
        ])
    return output.getvalue()
