import pandas as pd
import streamlit as st
from sqlalchemy import select

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository, SourceRepository
from radar.models.listing import Listing
from radar.models.source import SourceStatus
from radar.services.collection_service import CollectionService
from radar.services.export_service import export_listings_to_csv

# 1. Configuração inicial obrigatória no modo 'wide'
st.set_page_config(
    page_title="Radar Imobiliário SP",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 4. CSS customizado para remover margens mortas e forçar 100% de largura
st.markdown("""
<style>
    /* Força o container principal a usar 100% da largura útil sem margens laterais gigantes */
    .block-container {
        padding-top: 1rem !important;
        padding-bottom: 0.5rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
        max-width: 100% !important;
    }
    /* Oculta cabeçalho vazio padrão do Streamlit */
    header[data-testid="stHeader"] {
        display: none !important;
    }
    /* Ajusta largura e estilo da barra lateral */
    section[data-testid="stSidebar"] {
        width: 320px !important;
        background-color: #f8fafc !important;
        border-right: 1px solid #e2e8f0;
    }
    /* Estilo compacto para inputs da sidebar */
    section[data-testid="stSidebar"] .stSelectbox,
    section[data-testid="stSidebar"] .stNumberInput,
    section[data-testid="stSidebar"] .stTextInput {
        margin-bottom: 6px !important;
    }
    /* Tabela ocupando 100% */
    div[data-testid="stDataFrame"] {
        width: 100% !important;
    }
</style>
""", unsafe_allow_html=True)

session = get_session()
listing_repo = ListingRepository(session)
source_repo = SourceRepository(session)
sources = source_repo.list_all()
source_map = {s.id: s.name for s in sources}
approved_sources = [s for s in sources if s.status == SourceStatus.APPROVED]

# Extração dinâmica de opções
bairros_db = sorted({
    b[0] for b in session.execute(select(Listing.neighborhood)).all()
    if b[0] and b[0] != "Desconhecido"
})
tipos_db = sorted({
    t[0].capitalize() for t in session.execute(select(Listing.property_type)).all()
    if t[0]
})

# ==============================================================================
# BARRA LATERAL (SIDEBAR): FILTROS COMPLETOS E ORGANIZADOS
# ==============================================================================
with st.sidebar:
    st.markdown("### 🏠 Filtros de Imóveis")

    f_bairro = st.selectbox(
        "Bairro de São Paulo",
        options=["Todos os Bairros"] + bairros_db,
        index=0,
    )

    col_p1, col_p2 = st.columns(2)
    with col_p1:
        f_pmin = st.number_input("Preço Mín (mil R$)", min_value=0, value=0, step=50)
    with col_p2:
        f_pmax = st.number_input("Preço Máx (mil R$)", min_value=0, value=15000, step=100)

    col_op1, col_op2 = st.columns(2)
    with col_op1:
        f_op = st.selectbox("Operação", options=["Todas", "Venda", "Aluguel"], index=0)
    with col_op2:
        f_tipo = st.selectbox("Tipo de Imóvel", options=["Todos"] + tipos_db, index=0)

    col_q, col_v = st.columns(2)
    with col_q:
        f_qto = st.selectbox("Quartos", options=[None, 1, 2, 3, 4], format_func=lambda x: "Todos" if x is None else f"{x}+ Qto")
    with col_v:
        f_vg = st.selectbox("Vagas", options=[None, 1, 2, 3], format_func=lambda x: "Todas" if x is None else f"{x}+ Vg")

    f_busca = st.text_input("🔍 Palavra-chave / Rua", placeholder="Ex: Mourato Coelho, Moema...")

    f_fonte = st.selectbox(
        "Fonte / Imobiliária",
        options=["Todas as Fontes"] + [s.name for s in approved_sources],
        index=0,
    )

    st.markdown("---")
    if st.button("🧹 Resetar Filtros", use_container_width=True):
        st.rerun()

# ==============================================================================
# FILTRAGEM DOS DADOS NO BANCO
# ==============================================================================
stmt = select(Listing).where(Listing.status == "active")

if f_op == "Venda":
    stmt = stmt.where(Listing.operation == "sale")
elif f_op == "Aluguel":
    stmt = stmt.where(Listing.operation == "rent")

if f_bairro != "Todos os Bairros":
    stmt = stmt.where(Listing.neighborhood == f_bairro)

if f_tipo != "Todos":
    stmt = stmt.where(Listing.property_type == f_tipo.lower())

if f_fonte != "Todas as Fontes":
    for s in approved_sources:
        if s.name == f_fonte:
            stmt = stmt.where(Listing.source_id == s.id)
            break

if f_pmin > 0:
    stmt = stmt.where(Listing.price >= (f_pmin * 1000 * 100))

if f_pmax > 0 and f_pmax < 15000:
    stmt = stmt.where(Listing.price <= (f_pmax * 1000 * 100))

if f_qto is not None:
    stmt = stmt.where(Listing.bedrooms >= f_qto)

if f_vg is not None:
    stmt = stmt.where(Listing.parking_spaces >= f_vg)

stmt = stmt.order_by(Listing.price.asc().nullslast())
items = list(session.scalars(stmt).all())

# Filtro de texto livre
if f_busca.strip():
    b_term = f_busca.strip().lower()
    items = [
        it for it in items
        if b_term in (it.title or "").lower()
        or b_term in (it.address_public or "").lower()
        or b_term in (it.neighborhood or "").lower()
        or b_term in (it.external_id or "").lower()
    ]

total_itens = len(items)

# ==============================================================================
# ÁREA PRINCIPAL: TABELA MAXIMIZADA (LARGURA 100% E ALTURA AJUSTADA)
# ==============================================================================
if total_itens == 0:
    st.info("Nenhum imóvel corresponde aos filtros selecionados na barra lateral.")
else:
    table_data = []
    for it in items:
        val_preco = (it.price / 100) if it.price else ((it.rent_price / 100) if it.rent_price else None)
        val_m2 = (it.price_per_m2 / 100) if it.price_per_m2 else None
        comp_pct = int(it.data_completeness * 100) if it.data_completeness else 0

        table_data.append({
            "Título": it.title,
            "Bairro": it.neighborhood,
            "Preço": val_preco,
            "Preço/m²": val_m2,
            "Área": it.area_useful_m2,
            "Quartos": it.bedrooms,
            "Vagas": it.parking_spaces,
            "Fonte": source_map.get(it.source_id, f"#{it.source_id}"),
            "Completude": comp_pct,
            "Link Original": it.canonical_url,
        })

    df = pd.DataFrame(table_data)

    # 2 e 3. Renderização com use_container_width=True e column_config com larguras amplas
    st.dataframe(
        df,
        column_config={
            "Título": st.column_config.TextColumn(
                "Título",
                width="large",
                help="Descrição completa do anúncio",
            ),
            "Bairro": st.column_config.TextColumn(
                "Bairro",
                width="medium",
            ),
            "Preço": st.column_config.NumberColumn(
                "Preço",
                format="R$ %d",
                width="small",
                help="Clique para ordenar crescente ou decrescente",
            ),
            "Preço/m²": st.column_config.NumberColumn(
                "Preço/m²",
                format="R$ %d",
                width="small",
                help="Clique para ordenar crescente ou decrescente",
            ),
            "Área": st.column_config.NumberColumn(
                "Área",
                format="%d m²",
                width="small",
                help="Clique para ordenar crescente ou decrescente",
            ),
            "Quartos": st.column_config.NumberColumn(
                "Quartos",
                format="%d",
                width="small",
            ),
            "Vagas": st.column_config.NumberColumn(
                "Vagas",
                format="%d",
                width="small",
            ),
            "Fonte": st.column_config.TextColumn(
                "Fonte",
                width="small",
            ),
            "Completude": st.column_config.ProgressColumn(
                "Completude",
                min_value=0,
                max_value=100,
                format="%d%%",
                width="small",
            ),
            "Link Original": st.column_config.LinkColumn(
                "Link Original",
                display_text="Abrir anúncio ↗",
                width="medium",
                help="Abre o anúncio oficial no site de origem",
            ),
        },
        use_container_width=True,
        hide_index=True,
        height=720,
    )

# ==============================================================================
# FOOTER: MÉTRICAS E OPÇÕES DE EXPORTAÇÃO
# ==============================================================================
f_col1, f_col2, f_col3, f_col4 = st.columns([4.0, 1.3, 1.3, 1.6])

with f_col1:
    precos_validos = [it.price / 100 for it in items if it.price]
    m2_validos = [it.price_per_m2 / 100 for it in items if it.price_per_m2]
    p_med = (sum(precos_validos) / len(precos_validos)) if precos_validos else 0
    m2_med = (sum(m2_validos) / len(m2_validos)) if m2_validos else 0
    st.markdown(
        f"<div style='font-size: 13px; color: #334155; padding-top: 6px; font-weight: 500;'>"
        f"<b>{total_itens}</b> imóveis listados &nbsp;|&nbsp; "
        f"Preço médio: <b>R$ {p_med:,.0f}</b> &nbsp;|&nbsp; "
        f"Média/m²: <b>R$ {m2_med:,.0f}</b> &nbsp;|&nbsp; "
        f"Base: <b>{len(sources)}</b> fontes monitoradas"
        f"</div>",
        unsafe_allow_html=True,
    )

with f_col2:
    if st.button("🔄 Recarregar", use_container_width=True):
        st.rerun()

with f_col3:
    if st.button("🚀 Coletar", use_container_width=True, help="Executa nova varredura de anúncios"):
        with st.spinner("Buscando anúncios..."):
            svc = CollectionService(session)
            if approved_sources:
                res = svc.execute_collection(approved_sources[0].id, triggered_by="footer_btn")
                st.toast(f"Coleta concluída! {res.get('found', 0)} encontrados, {res.get('created', 0)} novos.")
                st.rerun()

with f_col4:
    csv_bytes = export_listings_to_csv(items).encode("utf-8")
    st.download_button(
        label=f"📥 Exportar CSV ({total_itens})",
        data=csv_bytes,
        file_name="imoveis_sp_radar.csv",
        mime="text/csv",
        use_container_width=True,
    )
