import pandas as pd
import streamlit as st
from sqlalchemy import desc, select
from sqlalchemy.orm import aliased

from radar.db.engine import get_session
from radar.models import DuplicateCandidate, Listing, Source

st.set_page_config(page_title="Duplicatas entre fontes — Radar Imobiliário", page_icon="🔁", layout="wide")
st.title("🔁 Mesmo imóvel em fontes diferentes")
st.caption("Pares com confiança ≥ 0,70. Nada é fundido automaticamente: use para comparar preço entre anunciantes.")

session = get_session()
A, B, SA, SB = aliased(Listing), aliased(Listing), aliased(Source), aliased(Source)
min_score = st.slider("Confiança mínima", 0.7, 1.0, 0.8, 0.05)
rows = session.execute(
    select(DuplicateCandidate, A, B, SA.name, SB.name)
    .join(A, A.id == DuplicateCandidate.listing_a_id).join(B, B.id == DuplicateCandidate.listing_b_id)
    .join(SA, SA.id == A.source_id).join(SB, SB.id == B.source_id)
    .where(DuplicateCandidate.score >= min_score).order_by(desc(DuplicateCandidate.score)).limit(500)
).all()
if not rows:
    st.info("Nenhum par registrado ainda. Rode `radar maintain --dedup` ou aguarde a próxima coleta.")
else:
    st.dataframe(pd.DataFrame([{
        "Conf.": d.score, "Motivo": d.reason, "Bairro": a.neighborhood, "Área": a.area_useful_m2, "Qtos": a.bedrooms,
        "Fonte A": sa, "Preço A": (a.effective_price or 0) / 100, "Link A": a.canonical_url,
        "Fonte B": sb, "Preço B": (b.effective_price or 0) / 100, "Link B": b.canonical_url,
        "Dif. %": round(((b.effective_price or 0) - (a.effective_price or 0)) / (a.effective_price or 1) * 100, 1),
    } for d, a, b, sa, sb in rows]), use_container_width=True, hide_index=True, column_config={
        "Link A": st.column_config.LinkColumn(display_text="abrir"), "Link B": st.column_config.LinkColumn(display_text="abrir"),
        "Preço A": st.column_config.NumberColumn(format="R$ %d"), "Preço B": st.column_config.NumberColumn(format="R$ %d"),
    })
