import pandas as pd
import plotly.express as px
import streamlit as st

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository

st.set_page_config(page_title="Análise de Mercado — Radar Imobiliário", page_icon="📊", layout="wide")

st.title("📊 Análise de Mercado Imobiliário")
st.caption("Estatísticas visuais de preços e valor por metro quadrado em São Paulo, SP")

session = get_session()
repo = ListingRepository(session)
items, total = repo.search(city="São Paulo", limit=500)

if not items:
    st.warning("Ainda não há dados suficientes para gerar análises estatísticas.")
else:
    records = []
    for it in items:
        if it.price and it.area_useful_m2:
            records.append({
                "id": it.id,
                "titulo": it.title,
                "bairro": it.neighborhood,
                "preco": it.price / 100,
                "area_m2": it.area_useful_m2,
                "preco_m2": (it.price_per_m2 or 0) / 100,
                "quartos": str(it.bedrooms) if it.bedrooms is not None else "N/I",
            })

    df = pd.DataFrame(records)

    if df.empty:
        st.info("Imóveis cadastrados ainda não possuem dados completos de preço e metragem.")
    else:
        st.write(f"Tamanho da amostra analisada: **{len(df)} anúncios**")

        tab1, tab2, tab3 = st.tabs(["Distribuição de Preços", "Preço por m² por Bairro", "Preço vs Metragem"])

        with tab1:
            fig_hist = px.histogram(
                df,
                x="preco",
                nbins=20,
                title="Distribuição de Preço dos Imóveis (R$)",
                labels={"preco": "Preço (R$)"},
                color_discrete_sequence=["#1f77b4"],
            )
            st.plotly_chart(fig_hist, use_container_width=True)

        with tab2:
            df_bairro = df.groupby("bairro")["preco_m2"].mean().reset_index()
            fig_bar = px.bar(
                df_bairro,
                x="bairro",
                y="preco_m2",
                title="Valor Médio do m² por Bairro (R$/m²)",
                labels={"bairro": "Bairro", "preco_m2": "Preço Médio / m² (R$)"},
                color="preco_m2",
                color_continuous_scale="Blues",
            )
            st.plotly_chart(fig_bar, use_container_width=True)

        with tab3:
            fig_scatter = px.scatter(
                df,
                x="area_m2",
                y="preco",
                color="bairro",
                size="preco_m2",
                hover_data=["titulo", "quartos"],
                title="Relação Preço x Metragem Útil",
                labels={"area_m2": "Área Útil (m²)", "preco": "Preço (R$)"},
            )
            st.plotly_chart(fig_scatter, use_container_width=True)
