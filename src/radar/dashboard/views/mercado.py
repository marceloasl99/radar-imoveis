"""Análise de mercado imobiliário com suporte a regiões salvas e evolução semanal."""

from datetime import timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import exists, func, select

from radar.dashboard import common as c
from radar.domain.geo_regions import listing_in_region
from radar.models import Listing, ListingSnapshot, utcnow
from radar.services import user_service as us
from radar.services.filters import TIPOS

st.markdown("### 📊 Análise de Mercado")
st.caption("Indicadores calculados sobre anúncios ativos com qualidade ≥ 0,50.")

session = c.db()
regions = us.list_regions(session)
region_by_id = {r.id: r for r in regions}

# ------------------------------------------------------------------ filtros de recorte
c1, c2, c3, c4, c5 = st.columns([1.4, 1.8, 1.2, 2.0, 1.4])
op_label = c1.radio("Operação", ["Venda", "Aluguel"], horizontal=True, key="mk_op")
op = "sale" if op_label == "Venda" else "rent"
tipo_label = c2.selectbox("Tipo", ["Todos"] + list(TIPOS), key="mk_tipo")
quartos = c3.selectbox("Quartos", [None, 1, 2, 3, 4], format_func=lambda x: "Todos" if x is None else f"{x}", key="mk_qto")
region_id = c4.selectbox(
    "Região salva (opcional)", [None] + list(region_by_id), key="mk_region",
    format_func=lambda x: "Toda a cidade" if x is None else region_by_id[x].name,
)
include_approx = c5.toggle("Incluir aprox.", value=True, key="mk_approx", disabled=region_id is None,
                           help="Incluir anúncios sem coordenadas exatas quando filtrar por região")

# ------------------------------------------------------------------ indicadores gerais
now = utcnow()
week_ago = now - timedelta(days=7)

total_active = session.scalar(select(func.count(Listing.id)).where(Listing.status == "active")) or 0
new_7d = session.scalar(select(func.count(Listing.id)).where(Listing.status == "active", Listing.first_seen_at >= week_ago)) or 0
drops_7d = session.scalar(
    select(func.count(Listing.id)).where(
        Listing.status == "active",
        exists().where(
            ListingSnapshot.listing_id == Listing.id,
            ListingSnapshot.change_summary.like("Preço alterado%"),
            ListingSnapshot.observed_at >= week_ago,
        ),
    )
) or 0

# ------------------------------------------------------------------ consulta base
stmt = select(
    Listing.id, Listing.neighborhood, Listing.price, Listing.rent_price, Listing.price_per_m2,
    Listing.latitude, Listing.longitude, Listing.operation, Listing.property_type, Listing.bedrooms,
).where(
    Listing.status == "active",
    Listing.quality_score >= 0.5,
    Listing.price_per_m2.isnot(None),
)
if tipo_label != "Todos":
    stmt = stmt.where(Listing.property_type.in_(TIPOS[tipo_label]))
if quartos is not None:
    stmt = stmt.where(Listing.bedrooms == quartos)

all_rows = session.execute(stmt).all()

region_geo = region_by_id[region_id].geojson if region_id else None
if region_geo:
    all_rows = [
        r for r in all_rows
        if listing_in_region(r.latitude, r.longitude, r.neighborhood, r.id, region_geo, include_approx)
    ]

sale_m2 = pd.Series([r.price_per_m2 / 100 for r in all_rows if r.operation == "sale"])
rent_m2 = pd.Series([r.price_per_m2 / 100 for r in all_rows if r.operation == "rent"])

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Anúncios ativos", f"{total_active:,}".replace(",", "."))
k2.metric("Novos (7 dias)", f"{new_7d:,}".replace(",", "."))
k3.metric("Alterações preço (7 dias)", f"{drops_7d:,}".replace(",", "."))
k4.metric("Mediana venda /m²", c.brl(sale_m2.median() * 100) if not sale_m2.empty else "—")
k5.metric("Mediana aluguel /m²", c.brl(rent_m2.median() * 100) if not rent_m2.empty else "—")

st.divider()

# ------------------------------------------------------------------ recorte da operação escolhida
rows = [r for r in all_rows if r.operation == op]
if not rows:
    st.info("Ainda não há amostra suficiente para este recorte.")
    st.stop()

df_raw = pd.DataFrame([
    {
        "bairro": r.neighborhood if r.neighborhood and r.neighborhood != "Desconhecido" else None,
        "ppm2": r.price_per_m2 / 100.0,
        "preco": ((r.price if op == "sale" else r.rent_price) or 0) / 100.0,
    }
    for r in rows
])

df_nb = df_raw.dropna(subset=["bairro"])
stats = None
if not df_nb.empty:
    grp = df_nb.groupby("bairro")["ppm2"]
    stats = pd.DataFrame({
        "anuncios": grp.count(),
        "mediana": grp.median(),
        "p25": grp.quantile(0.25),
        "p75": grp.quantile(0.75),
        "min": grp.min(),
        "max": grp.max(),
    }).reset_index()
    min_sample = 2 if region_geo else 5
    stats = stats[stats["anuncios"] >= min_sample].sort_values("mediana", ascending=False)

tab_nb, tab_rank, tab_dist, tab_evo = st.tabs([
    "📍 Preço/m² por bairro", "🏆 Ranking", "📊 Distribuição", "📈 Evolução semanal",
])

with tab_nb:
    if stats is None or stats.empty:
        st.info("Amostra insuficiente por bairro (tente remover o filtro de quartos ou região).")
    else:
        st.caption(f"**{int(stats['anuncios'].sum()):,} anúncios** em **{len(stats)} bairros** (mín. {2 if region_geo else 5} por bairro).".replace(",", "."))
        top = stats.head(35).copy()
        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=top["bairro"], y=top["mediana"], name="Mediana R$/m²",
            error_y=dict(
                type="data", symmetric=False,
                array=(top["p75"] - top["mediana"]).clip(lower=0),
                arrayminus=(top["mediana"] - top["p25"]).clip(lower=0),
                color="#94a3b8", thickness=1.5, width=4,
            ),
            marker_color="#38bdf8",
            customdata=top[["anuncios", "p25", "p75"]].values,
            hovertemplate="<b>%{x}</b><br>Mediana: R$ %{y:,.0f}/m²<br>P25–P75: R$ %{customdata[1]:,.0f} – %{customdata[2]:,.0f}<br>Anúncios: %{customdata[0]}<extra></extra>",
        ))
        fig.update_layout(
            title=f"Mediana de preço/m² ({op_label}) com intervalo P25–P75",
            yaxis_title="R$/m²", height=460, margin=dict(l=10, r=10, t=45, b=10),
        )
        st.plotly_chart(fig, use_container_width=True)

        st.dataframe(
            stats, use_container_width=True, hide_index=True,
            column_config={
                "bairro": "Bairro",
                "anuncios": st.column_config.NumberColumn("Anúncios"),
                "mediana": st.column_config.NumberColumn("Mediana/m²", format="R$ %d"),
                "p25": st.column_config.NumberColumn("P25/m²", format="R$ %d"),
                "p75": st.column_config.NumberColumn("P75/m²", format="R$ %d"),
                "min": st.column_config.NumberColumn("Mín/m²", format="R$ %d"),
                "max": st.column_config.NumberColumn("Máx/m²", format="R$ %d"),
            },
        )

with tab_rank:
    if stats is None or stats.empty:
        st.info("Amostra insuficiente para ranking.")
    else:
        col_cheap, col_exp = st.columns(2)
        with col_cheap:
            st.markdown("#### 💸 Mais baratos (mediana/m²)")
            st.dataframe(
                stats.sort_values("mediana", ascending=True).head(15)[["bairro", "mediana", "anuncios"]],
                use_container_width=True, hide_index=True,
                column_config={
                    "bairro": "Bairro",
                    "mediana": st.column_config.NumberColumn("R$/m²", format="R$ %d"),
                    "anuncios": "Anúncios",
                },
            )
        with col_exp:
            st.markdown("#### 💎 Mais caros (mediana/m²)")
            st.dataframe(
                stats.sort_values("mediana", ascending=False).head(15)[["bairro", "mediana", "anuncios"]],
                use_container_width=True, hide_index=True,
                column_config={
                    "bairro": "Bairro",
                    "mediana": st.column_config.NumberColumn("R$/m²", format="R$ %d"),
                    "anuncios": "Anúncios",
                },
            )

with tab_dist:
    prices = df_raw["preco"]
    prices = prices[prices > 0]
    if prices.empty:
        st.info("Sem preços válidos neste recorte.")
    else:
        cap = prices.quantile(0.98)
        col_p, col_m = st.columns(2)
        with col_p:
            st.plotly_chart(
                px.histogram(prices[prices <= cap], nbins=40, labels={"value": "Preço (R$)"},
                             title=f"Histograma de preços — {op_label} (até P98)", color_discrete_sequence=["#38bdf8"]),
                use_container_width=True,
            )
        with col_m:
            m2s = df_raw["ppm2"]
            m2_cap = m2s.quantile(0.98)
            st.plotly_chart(
                px.histogram(m2s[m2s <= m2_cap], nbins=40, labels={"value": "R$/m²"},
                             title=f"Histograma de preço/m² — {op_label} (até P98)", color_discrete_sequence=["#22c55e"]),
                use_container_width=True,
            )

with tab_evo:
    snap_stmt = (
        select(
            ListingSnapshot.observed_at,
            ListingSnapshot.price if op == "sale" else ListingSnapshot.rent_price,
            Listing.area_useful_m2,
        )
        .join(Listing, Listing.id == ListingSnapshot.listing_id)
        .where(
            Listing.operation == op,
            Listing.area_useful_m2.isnot(None),
            Listing.area_useful_m2 > 0,
            (ListingSnapshot.price if op == "sale" else ListingSnapshot.rent_price).isnot(None),
        )
    )
    if tipo_label != "Todos":
        snap_stmt = snap_stmt.where(Listing.property_type.in_(TIPOS[tipo_label]))
    if quartos is not None:
        snap_stmt = snap_stmt.where(Listing.bedrooms == quartos)
    snaps = session.execute(snap_stmt.limit(30000)).all()
    if len(snaps) < 2:
        st.info("Histórico insuficiente para evolução semanal.")
    else:
        df_ev = pd.DataFrame([
            {"semana": s.observed_at.strftime("%Y-S%W"), "ppm2": (s[1] / 100.0) / s.area_useful_m2}
            for s in snaps if s.observed_at and s[1]
        ])
        ev = df_ev.groupby("semana")["ppm2"].agg(mediana="median", registros="count").reset_index().sort_values("semana")
        if len(ev) < 2:
            st.caption(f"Apenas uma semana registrada até agora ({ev.iloc[0]['semana']}: mediana {c.brl(ev.iloc[0]['mediana'] * 100)}/m² em {int(ev.iloc[0]['registros'])} observações).")
        else:
            fig = px.line(ev, x="semana", y="mediana", markers=True, labels={"semana": "Semana", "mediana": "Mediana R$/m²"},
                          title=f"Evolução semanal da mediana de preço/m² — {op_label}")
            fig.update_layout(height=360, margin=dict(l=10, r=10, t=45, b=10))
            st.plotly_chart(fig, use_container_width=True)
