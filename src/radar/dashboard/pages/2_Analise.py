import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import func, select

from radar.db.engine import get_session
from radar.models import Listing

st.set_page_config(page_title="Análise de Mercado — Radar Imobiliário", page_icon="📊", layout="wide")
st.title("📊 Análise de Mercado Imobiliário")
st.caption("Agregações calculadas no banco (todos os anúncios ativos com dado de qualidade ≥ 0,5)")

session = get_session()
op = st.radio("Operação", ["sale", "rent"], format_func=lambda x: "Venda" if x == "sale" else "Aluguel", horizontal=True)
tipo = st.selectbox("Tipo", ["apartamento", "casa", "cobertura", "comercial", "studio", "terreno"])

base = select(Listing).where(Listing.status == "active", Listing.operation == op, Listing.property_type == tipo,
                             Listing.quality_score >= 0.5, Listing.price_per_m2.isnot(None), Listing.neighborhood != "Desconhecido")
agg = session.execute(
    select(Listing.neighborhood, func.count(Listing.id), func.avg(Listing.price_per_m2), func.min(Listing.price_per_m2), func.max(Listing.price_per_m2))
    .where(*base.whereclause.clauses)
    .group_by(Listing.neighborhood).having(func.count(Listing.id) >= 5)
).all()

if not agg:
    st.info("Ainda não há amostra suficiente para este recorte.")
else:
    df = pd.DataFrame(agg, columns=["bairro", "anuncios", "ppm2_medio", "ppm2_min", "ppm2_max"])
    for c in ("ppm2_medio", "ppm2_min", "ppm2_max"):
        df[c] = df[c] / 100
    df = df.sort_values("ppm2_medio", ascending=False)
    st.write(f"**{int(df['anuncios'].sum())} anúncios** em **{len(df)} bairros** com 5+ anúncios")
    tab1, tab2 = st.tabs(["Preço/m² por bairro", "Tabela"])
    with tab1:
        fig = px.bar(df.head(40), x="bairro", y="ppm2_medio", color="anuncios", title="Preço médio por m² (R$) — 40 bairros mais caros",
                     labels={"bairro": "Bairro", "ppm2_medio": "R$/m²", "anuncios": "Anúncios"}, color_continuous_scale="Blues")
        st.plotly_chart(fig, use_container_width=True)
    with tab2:
        st.dataframe(df, use_container_width=True, hide_index=True,
                     column_config={c: st.column_config.NumberColumn(format="R$ %d") for c in ("ppm2_medio", "ppm2_min", "ppm2_max")})

    st.subheader("Distribuição de preços")
    prices = session.scalars(select(Listing.price if op == "sale" else Listing.rent_price).where(*base.whereclause.clauses).limit(20000)).all()
    if prices:
        s = pd.Series([p / 100 for p in prices if p])
        s = s[s <= s.quantile(0.98)]
        st.plotly_chart(px.histogram(s, nbins=40, labels={"value": "Preço (R$)"}, title="Histograma de preços (até o percentil 98)"), use_container_width=True)
