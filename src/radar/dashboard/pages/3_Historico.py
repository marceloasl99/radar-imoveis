import pandas as pd
import streamlit as st
from sqlalchemy import desc, select

from radar.db.engine import get_session
from radar.models import Listing, ListingSnapshot

st.set_page_config(page_title="Histórico de Preços — Radar Imobiliário", page_icon="📈", layout="wide")

st.title("📈 Histórico de Preços e Variações")
st.caption("Somente eventos de alteração de preço (quedas e aumentos) registrados entre coletas")

session = get_session()
stmt = (
    select(ListingSnapshot, Listing)
    .join(Listing, ListingSnapshot.listing_id == Listing.id)
    .where(ListingSnapshot.change_summary.like("Preço alterado%"))
    .order_by(desc(ListingSnapshot.observed_at))
    .limit(300)
)
results = session.execute(stmt).all()

if not results:
    st.info("Nenhum histórico de variação registrado até o momento.")
else:
    rows = []
    for snap, listing in results:
        price_str = f"R$ {snap.price / 100:,.2f}" if snap.price else "Sob consulta"
        rows.append({
            "Data/Hora": snap.observed_at.strftime("%d/%m/%Y %H:%M:%S"),
            "Imóvel": listing.title,
            "Bairro": listing.neighborhood,
            "Preço Observado": price_str,
            "Status": snap.status_observed,
            "Evento / Resumo": snap.change_summary or "-",
            "Link": listing.canonical_url,
        })

    df = pd.DataFrame(rows)
    st.dataframe(
        df,
        column_config={
            "Link": st.column_config.LinkColumn("Link Original", display_text="Ver anúncio ↗"),
        },
        use_container_width=True,
        hide_index=True,
    )
