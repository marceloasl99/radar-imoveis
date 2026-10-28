import streamlit as st

from radar.db.engine import get_session
from radar.db.repositories import CollectionRunRepository, ListingRepository, SourceRepository
from radar.models.source import SourceStatus

st.set_page_config(
    page_title="Radar Imobiliário",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("🏠 Radar Imobiliário — Monitor Local")
st.caption("Plataforma local de pesquisa, análise e histórico de anúncios imobiliários | São Paulo, SP")

session = get_session()
listing_repo = ListingRepository(session)
source_repo = SourceRepository(session)
run_repo = CollectionRunRepository(session)

total_listings = listing_repo.count_total()
sources = source_repo.list_all()
approved_sources = [s for s in sources if s.status == SourceStatus.APPROVED]
runs = run_repo.list_recent(limit=5)

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Total de Anúncios", total_listings)
with col2:
    st.metric("Fontes Cadastradas", len(sources))
with col3:
    st.metric("Fontes Aprovadas", len(approved_sources))
with col4:
    last_run_status = runs[0].status.value if runs else "Nenhuma"
    st.metric("Última Coleta", last_run_status)

st.divider()

st.subheader("📌 Visão Geral do Sistema")
st.markdown("""
Bem-vindo ao **Radar Imobiliário**! Esta aplicação opera de modo 100% local e seguro no seu servidor:

- **1_Pesquisa**: Consulte a base de anúncios de São Paulo com filtros de bairros, quartos, preço e área, com exportação para CSV.
- **2_Analise**: Gráficos estatísticos de distribuição de preços, valor médio do metro quadrado por bairro e métricas de mercado.
- **3_Historico**: Acompanhe o histórico de alterações de preços e novas oportunidades detectadas.
- **4_Fontes_e_Execucoes**: Painel de governança de fontes, status de aprovação de termos e disparo manual de coleta.
""")

if total_listings == 0:
    st.warning("⚠️ O banco está vazio. Vá até a página **Fontes e Execuções** para rodar a primeira coleta de teste.")
else:
    st.success(f"✓ Sistema operacional com {total_listings} imóveis monitorados em São Paulo, SP.")

st.info("🔒 **Conformidade Legal & Ética**: Portais com restrições de termos de uso permanecem com status *pending_review* até autorização explícita.")
