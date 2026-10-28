import csv
import io

from ..models.listing import Listing


def export_listings_to_csv(listings: list[Listing]) -> str:
    """
    Exporta uma lista de anúncios para CSV seguro (RFC 4180).
    Neutraliza fórmulas de planilhas prefixando células iniciadas em =, +, -, @ com apóstrofo.
    """
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)

    headers = [
        "ID",
        "Título",
        "Operação",
        "Tipo",
        "Preço (R$)",
        "Preço/m² (R$)",
        "Área Útil (m²)",
        "Quartos",
        "Banheiros",
        "Vagas",
        "Bairro",
        "Cidade",
        "Estado",
        "Completude",
        "Status",
        "Última Coleta",
        "URL Original",
    ]
    writer.writerow(headers)

    for item in listings:
        eff_p = item.price if item.price else item.rent_price
        price_brl = f"{eff_p / 100:,.2f}" if eff_p else ""
        price_m2_brl = f"{item.price_per_m2 / 100:,.2f}" if item.price_per_m2 else ""

        def sanitize_cell(val):
            s = str(val) if val is not None else ""
            if s.startswith(("=", "+", "-", "@")):
                return "'" + s
            return s

        row = [
            item.id,
            sanitize_cell(item.title),
            sanitize_cell(item.operation),
            sanitize_cell(item.property_type),
            price_brl,
            price_m2_brl,
            item.area_useful_m2 or "",
            item.bedrooms if item.bedrooms is not None else "",
            item.bathrooms if item.bathrooms is not None else "",
            item.parking_spaces if item.parking_spaces is not None else "",
            sanitize_cell(item.neighborhood),
            sanitize_cell(item.city),
            sanitize_cell(item.state),
            f"{int(item.data_completeness * 100)}%",
            sanitize_cell(item.status),
            item.last_seen_at.strftime("%d/%m/%Y %H:%M") if item.last_seen_at else "",
            sanitize_cell(item.canonical_url),
        ]
        writer.writerow(row)

    return output.getvalue()
