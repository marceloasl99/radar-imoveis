import pandas as pd
import streamlit as st

from radar.db.engine import get_session
from radar.db.repositories import CollectionRunRepository, SourceRepository
from radar.models.source import SourceStatus
from radar.services.collection_service import CollectionService

st.set_page_config(page_title="Fontes e Execuções — Radar Imobiliário", page_icon="⚙️", layout="wide")

st.title("⚙️ Fontes e Execuções de Coleta")
st.caption("Governança de conformidade, termos de uso e monitoramento de execuções")

session = get_session()
source_repo = SourceRepository(session)
run_repo = CollectionRunRepository(session)
collection_service = CollectionService(session)

st.subheader("1. Fontes Cadastradas")
sources = source_repo.list_all()

source_rows = []
for s in sources:
    source_rows.append({
        "ID": s.id,
        "Nome": s.name,
        "Domínio": s.domain,
        "Tipo": s.connector_type,
        "Status": s.status.value,
        "Última Coleta": s.last_success_at.strftime("%d/%m/%Y %H:%M") if s.last_success_at else "Nunca",
        "Notas": s.permission_notes or "-",
        "Termos": s.terms_url or "-",
    })

st.dataframe(pd.DataFrame(source_rows), use_container_width=True, hide_index=True)

st.divider()

st.subheader("2. Disparo Manual de Coleta")
approved_sources = [s for s in sources if s.status == SourceStatus.APPROVED]

if not approved_sources:
    st.warning("Nenhuma fonte possui status 'approved'. Aprove uma fonte para habilitar a coleta.")
else:
    selected_source = st.selectbox(
        "Selecione uma fonte autorizada para executar",
        approved_sources,
        format_func=lambda x: f"{x.name} ({x.connector_type})",
    )

    dry_run = st.checkbox("Modo Dry-Run (apenas simula a extração sem salvar no banco)", value=False)

    if st.button("🚀 Iniciar Coleta Agora", type="primary"):
        with st.spinner(f"Executando coleta para {selected_source.name}..."):
            res = collection_service.execute_collection(
                selected_source.id,
                dry_run=dry_run,
                triggered_by="dashboard_manual",
            )
            if res.get("status") == "success":
                st.success(f"Coleta concluída! Encontrados: {res.get('found')}, Novos: {res.get('created')}, Atualizados: {res.get('updated')}")
            else:
                st.error(f"Coleta interrompida: {res.get('error')}")

st.divider()

st.subheader("3. Histórico de Execuções Recentes")
runs = run_repo.list_recent(limit=30)
if not runs:
    st.info("Nenhuma execução realizada ainda.")
else:
    run_rows = []
    for r in runs:
        run_rows.append({
            "ID": r.id,
            "Fonte ID": r.source_id,
            "Status": r.status.value,
            "Início": r.started_at.strftime("%d/%m/%Y %H:%M:%S"),
            "Páginas": r.pages_visited,
            "Encontrados": r.items_found,
            "Criados": r.items_created,
            "Atualizados": r.items_updated,
            "Erros HTTP": r.http_errors,
            "Erros Parse": r.parse_errors,
            "Origem": r.triggered_by,
        })
    st.dataframe(pd.DataFrame(run_rows), use_container_width=True, hide_index=True)
