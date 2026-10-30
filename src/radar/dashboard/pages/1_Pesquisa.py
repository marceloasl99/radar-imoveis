import pandas as pd
import streamlit as st

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository, SourceRepository
from radar.services.export_service import export_listings_to_csv

st.set_page_config(page_title="Pesquisa — Radar Imobiliário", page_icon="🔍", layout="wide")

st.title("🔍 Pesquisa e Filtros de Anúncios")
st.caption("Consulte anúncios filtrados por bairro, preço, área e características em São Paulo")

session = get_session()
listing_repo = ListingRepository(session)
source_repo = SourceRepository(session)
sources = source_repo.list_all()
source_map = {s.id: s.name for s in sources}

# Barra lateral com filtros
with st.sidebar:
    st.header("Filtros de Busca")
    op = st.selectbox("Operação", ["sale", "rent"], format_func=lambda x: "Venda" if x == "sale" else "Aluguel")
    bairro = st.selectbox("Bairro", ["Todos"] + listing_repo.neighborhoods())
    busca = st.text_input("Busca livre (rua, condomínio, código)", value="")
    qual = st.slider("Qualidade mínima", 0.0, 1.0, 0.5, 0.05)

    col_p1, col_p2 = st.columns(2)
    with col_p1:
        preco_min_k = st.number_input("Preço Mín (mil R$)", min_value=0, value=0, step=50)
    with col_p2:
        preco_max_k = st.number_input("Preço Máx (mil R$)", min_value=0, value=5000, step=100)

    col_a1, col_a2 = st.columns(2)
    with col_a1:
        area_min = st.number_input("Área Mín (m²)", min_value=0, value=0, step=10)
    with col_a2:
        area_max = st.number_input("Área Máx (m²)", min_value=0, value=1000, step=20)

    quartos_min = st.selectbox("Quartos Mínimos", [None, 1, 2, 3, 4], index=0)
    vagas_min = st.selectbox("Vagas Mínimas", [None, 1, 2, 3], index=0)

    ordenacao = st.selectbox(
        "Ordenar por",
        [
            ("price_asc", "Menor Preço"),
            ("price_desc", "Maior Preço"),
            ("m2_asc", "Menor Preço/m²"),
            ("m2_desc", "Maior Preço/m²"),
            ("recent", "Mais Recentes"),
            ("opportunity", "Melhor Oportunidade"),
        ],
        format_func=lambda x: x[1],
    )[0]

price_min_cents = preco_min_k * 1000 * 100 if preco_min_k > 0 else None
price_max_cents = preco_max_k * 1000 * 100 if preco_max_k > 0 else None

listings, total = listing_repo.search(
    city="São Paulo",
    operation=op,
    neighborhood=None if bairro == "Todos" else bairro,
    text_query=busca or None,
    min_quality=qual or None,
    price_min=price_min_cents,
    price_max=price_max_cents,
    area_min=area_min if area_min > 0 else None,
    area_max=area_max if area_max > 0 else None,
    bedrooms_min=quartos_min,
    parking_min=vagas_min,
    order_by=ordenacao,
    limit=200,
)

st.subheader(f"Resultados encontrados: {total}")

if not listings:
    st.info("Nenhum imóvel corresponde aos filtros informados. Tente ajustar os parâmetros.")
else:
    # Botão de exportação
    csv_data = export_listings_to_csv(listings)
    st.download_button(
        label="📥 Exportar Resultados (CSV Seguro)",
        data=csv_data,
        file_name="radar_imobiliario_resultados.csv",
        mime="text/csv",
    )

    data_rows = []
    for it in listings:
        price_fmt = f"R$ {it.price / 100:,.2f}" if it.price else "Sob consulta"
        m2_fmt = f"R$ {it.price_per_m2 / 100:,.2f}/m²" if it.price_per_m2 else "N/A"
        data_rows.append({
            "Título": it.title,
            "Bairro": it.neighborhood,
            "Preço": price_fmt,
            "Preço/m²": m2_fmt,
            "Área": f"{it.area_useful_m2 or '-'} m²",
            "Quartos": it.bedrooms if it.bedrooms is not None else "-",
            "Vagas": it.parking_spaces if it.parking_spaces is not None else "-",
            "Score": it.opportunity_score,
            "Rua": it.street or "-",
            "Fonte": source_map.get(it.source_id, f"Fonte #{it.source_id}"),
            "Completude": f"{int(it.data_completeness * 100)}%",
            "Link Original": it.canonical_url,
        })

    df = pd.DataFrame(data_rows)
    st.dataframe(
        df,
        column_config={
            "Link Original": st.column_config.LinkColumn("Link Original", display_text="Abrir anúncio ↗"),
            "Completude": st.column_config.ProgressColumn("Completude", min_value=0, max_value=100, format="%d%%"),
        },
        use_container_width=True,
        hide_index=True,
    )
