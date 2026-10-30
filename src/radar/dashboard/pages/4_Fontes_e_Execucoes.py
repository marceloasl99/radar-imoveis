import pandas as pd
import streamlit as st
from sqlalchemy import desc, func, select

from radar.db.engine import get_session
from radar.db.repositories import CollectionRunRepository, ListingRepository, SourceRepository
from radar.models import CollectionRun, Listing, Source

st.set_page_config(page_title="Fontes e Execuções — Radar Imobiliário", page_icon="⚙️", layout="wide")
st.title("⚙️ Fontes, Saúde da Coleta e Execuções")

session = get_session()
source_repo = SourceRepository(session)
run_repo = CollectionRunRepository(session)
listing_repo = ListingRepository(session)

counts = dict(session.execute(select(Listing.source_id, func.count(Listing.id)).where(Listing.status == "active").group_by(Listing.source_id)).all())
HEALTH_ICON = {"ok": "🟢", "low": "🟡", "empty": "⚪", "error": "🔴", "unknown": "⚫"}

st.subheader("1. Fontes")
rows = []
for s in source_repo.list_all():
    rows.append({
        "ID": s.id, "Nome": s.name, "Domínio": s.domain, "Conector": s.connector_type, "Status": s.status.value,
        "Saúde": f"{HEALTH_ICON.get(s.health, '⚫')} {s.health}", "Ativos": counts.get(s.id, 0), "Últ. rendimento": s.last_yield,
        "Vazias seguidas": s.consecutive_empty_runs,
        "Última coleta": s.last_success_at.strftime("%d/%m/%Y %H:%M") if s.last_success_at else "Nunca",
        "Último erro": (s.last_error_message or "")[:80],
    })
df_s = pd.DataFrame(rows).sort_values(["Ativos", "Últ. rendimento"], ascending=False)
st.dataframe(df_s, use_container_width=True, hide_index=True)
st.caption("Saúde: 🟢 ok · 🟡 rendimento caiu >50% · ⚪ roda mas não extrai nada (parser/rota) · 🔴 última execução falhou")

st.subheader("2. Qualidade dos dados")
flags = listing_repo.quality_flag_counts()
total_active = listing_repo.count_total("active")
if flags:
    df_f = pd.DataFrame([{"Alerta": k, "Anúncios": v, "% da base": round(100 * v / max(total_active, 1), 1)} for k, v in flags.items()])
    st.dataframe(df_f, use_container_width=True, hide_index=True)
else:
    st.info("Sem alertas de qualidade registrados.")

st.subheader("3. Execuções recentes")
runs = session.execute(select(CollectionRun, Source.name).join(Source, Source.id == CollectionRun.source_id).order_by(desc(CollectionRun.started_at)).limit(60)).all()
if runs:
    st.dataframe(pd.DataFrame([{
        "ID": r.id, "Fonte": name, "Status": r.status.value, "Início": r.started_at.strftime("%d/%m %H:%M"),
        "Duração (min)": round(((r.finished_at - r.started_at).total_seconds() / 60), 1) if r.finished_at else None,
        "Páginas": r.pages_visited, "Achados": r.items_found, "Novos": r.items_created, "Atualizados": r.items_updated,
        "Rejeitados": r.items_rejected, "Inativados": r.items_inactivated, "HTTP err": r.http_errors, "Origem": r.triggered_by,
        "Resumo": (r.error_message or r.summary or "")[:100],
    } for r, name in runs]), use_container_width=True, hide_index=True)
else:
    st.info("Nenhuma execução registrada.")

st.caption("Para disparar coletas use o botão 🚀 na página principal ou `radar collect --all` no servidor. "
           "Coletas rodam em processo separado e não travam a interface.")
