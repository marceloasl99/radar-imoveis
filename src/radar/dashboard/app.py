import pandas as pd
import streamlit as st
from sqlalchemy import select

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository, SourceRepository
from radar.models.listing import Listing
from radar.models.source import SourceStatus
from radar.services.collection_service import CollectionService
from radar.services.export_service import export_listings_to_csv

# Configuração Full HD 100% tela inteira
st.set_page_config(
    page_title="Radar Imobiliário SP",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Estilização CSS otimizada para Full HD (1920x1080) e uso sem scroll externo
st.markdown("""
<style>
    /* Ocupar 100% da tela sem margens desnecessárias */
    .block-container {
        padding-top: 0.4rem !important;
        padding-bottom: 0.2rem !important;
        padding-left: 0.6rem !important;
        padding-right: 0.6rem !important;
        max-width: 100% !important;
    }
    header[data-testid="stHeader"] {
        display: none !important;
    }
    footer {
        display: none !important;
    }
    /* Estilo compacto para o menu superior */
    div[data-testid="stVerticalBlock"] > div {
        margin-bottom: 0.2rem !important;
    }
    .stTextInput input, .stSelectbox select, .stNumberInput input, .stMultiSelect {
        font-size: 13px !important;
    }
    .stButton button {
        font-size: 12px !important;
        padding: 3px 12px !important;
        height: 32px !important;
        min-height: 32px !important;
    }
    /* Menu superior barra cinza suave */
    .top-menu-bar {
        background-color: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 6px;
        padding: 8px 12px;
        margin-bottom: 6px;
    }
    /* Rodapé compacto */
    .footer-bar {
        background-color: #f8fafc;
        border-top: 1px solid #e2e8f0;
        padding: 6px 12px;
        margin-top: 4px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        font-size: 12px;
        color: #475569;
    }
    /* Tabela sem bordas soltas */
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

# Carrega lista dinâmica de bairros e tipos do banco
all_neighborhoods = sorted([
    b[0] for b in session.execute(select(Listing.neighborhood).distinct()).all() if b[0] and b[0] != "Desconhecido"
])
all_types = sorted([
    t[0] for t in session.execute(select(Listing.property_type).distinct()).all() if t[0]
])

# ==============================================================================
# 1. MENU SUPERIOR OCUPANDO TODO O ESPAÇO DA TELA (FILTROS DETALHADOS)
# ==============================================================================
st.markdown("<div class='top-menu-bar'>", unsafe_allow_html=True)

# Linha 1 do Menu Superior: Bairros, Busca de Texto, Tipo, Operação e Fonte
top_col1, top_col2, top_col3, top_col4, top_col5 = st.columns([3.0, 2.5, 1.5, 1.4, 1.6])

with top_col1:
    sel_bairros = st.multiselect(
        "Bairros",
        options=all_neighborhoods,
        default=[],
        placeholder="Todos os bairros (selecione um ou vários: Pinheiros, Moema...)",
        label_visibility="collapsed",
    )

with top_col2:
    busca_texto = st.text_input(
        "Busca",
        value="",
        placeholder="🔍 Buscar palavras no título, rua ou condomínio...",
        label_visibility="collapsed",
    )

with top_col3:
    sel_tipo = st.selectbox(
        "Tipo",
        options=["Todos os Tipos"] + all_types,
        index=0,
        label_visibility="collapsed",
    )

with top_col4:
    sel_operacao = st.selectbox(
        "Operação",
        options=["Todas Operações", "Venda", "Aluguel"],
        index=0,
        label_visibility="collapsed",
    )

with top_col5:
    sel_fonte = st.selectbox(
        "Fonte",
        options=["Todas as Fontes"] + [s.name for s in approved_sources],
        index=0,
        label_visibility="collapsed",
    )

# Linha 2 do Menu Superior: Faixas numéricas (Intervalo de Preço, Área, Quartos e Vagas)
num_col1, num_col2, num_col3, num_col4, num_col5, num_col6 = st.columns([1.5, 1.5, 1.3, 1.3, 1.2, 1.2])

with num_col1:
    preco_min_k = st.number_input("Preço Mín (mil R$)", min_value=0, value=0, step=50)

with num_col2:
    preco_max_k = st.number_input("Preço Máx (mil R$)", min_value=0, value=15000, step=250)

with num_col3:
    area_min = st.number_input("Área Mín (m²)", min_value=0, value=0, step=10)

with num_col4:
    area_max = st.number_input("Área Máx (m²)", min_value=0, value=2000, step=50)

with num_col5:
    min_quartos = st.selectbox("Dormitórios", options=[None, 1, 2, 3, 4, 5], format_func=lambda x: "Quartos: Todos" if x is None else f"{x}+ quartos")

with num_col6:
    min_vagas = st.selectbox("Vagas Garagem", options=[None, 1, 2, 3, 4], format_func=lambda x: "Vagas: Todas" if x is None else f"{x}+ vagas")

st.markdown("</div>", unsafe_allow_html=True)

# ==============================================================================
# 2. FILTRAGEM DOS DADOS (QUERY DINÂMICA)
# ==============================================================================
p_min_cents = preco_min_k * 1000 * 100 if preco_min_k > 0 else None
p_max_cents = preco_max_k * 1000 * 100 if preco_max_k > 0 and preco_max_k < 15000 else None

op_filter = None
if sel_operacao == "Venda":
    op_filter = "sale"
elif sel_operacao == "Aluguel":
    op_filter = "rent"

prop_filter = None if sel_tipo == "Todos os Tipos" else sel_tipo.lower()

source_id_filter = None
if sel_fonte != "Todas as Fontes":
    for s in approved_sources:
        if s.name == sel_fonte:
            source_id_filter = s.id
            break

# Busca no banco
stmt = select(Listing).where(Listing.status == "active")
if op_filter:
    stmt = stmt.where(Listing.operation == op_filter)
if prop_filter:
    stmt = stmt.where(Listing.property_type == prop_filter)
if source_id_filter:
    stmt = stmt.where(Listing.source_id == source_id_filter)
if p_min_cents is not None:
    stmt = stmt.where(Listing.price >= p_min_cents)
if p_max_cents is not None:
    stmt = stmt.where(Listing.price <= p_max_cents)
if area_min > 0:
    stmt = stmt.where(Listing.area_useful_m2 >= area_min)
if area_max > 0 and area_max < 2000:
    stmt = stmt.where(Listing.area_useful_m2 <= area_max)
if min_quartos is not None:
    stmt = stmt.where(Listing.bedrooms >= min_quartos)
if min_vagas is not None:
    stmt = stmt.where(Listing.parking_spaces >= min_vagas)
if sel_bairros:
    stmt = stmt.where(Listing.neighborhood.in_(sel_bairros))

# Ordenação padrão
stmt = stmt.order_by(Listing.price.asc().nullslast())
raw_listings = list(session.scalars(stmt).all())

# Filtro em memória para texto livre (título e endereço)
if busca_texto.strip():
    t_low = busca_texto.strip().lower()
    raw_listings = [
        it for it in raw_listings
        if t_low in (it.title or "").lower()
        or t_low in (it.address_public or "").lower()
        or t_low in (it.neighborhood or "").lower()
    ]

total_encontrados = len(raw_listings)

# ==============================================================================
# 3. TABELA DE DADOS EM TELA INTEIRA (ORDENAÇÃO TIPO EXCEL POR COLUNA)
# ==============================================================================
if total_encontrados == 0:
    st.info("Nenhum imóvel encontrado para os critérios selecionados no menu superior.")
else:
    table_rows = []
    for it in raw_listings:
        # Valores numéricos puros para ordenação exata de Excel (NumberColumn)
        preco_val = (it.price / 100) if it.price else ((it.rent_price / 100) if it.rent_price else None)
        m2_val = (it.price_per_m2 / 100) if it.price_per_m2 else None
        condo_val = (it.condo_fee / 100) if it.condo_fee else None

        table_rows.append({
            "Preço": preco_val,
            "R$/m²": m2_val,
            "Bairro": it.neighborhood,
            "Área m²": it.area_useful_m2,
            "Quartos": it.bedrooms,
            "Vagas": it.parking_spaces,
            "Banheiros": it.bathrooms,
            "Tipo": it.property_type.capitalize(),
            "Operação": "Venda" if it.operation == "sale" else "Aluguel",
            "Condomínio": condo_val,
            "Título do Imóvel": it.title,
            "Endereço": it.address_public or it.neighborhood,
            "Fonte": source_map.get(it.source_id, f"#{it.source_id}"),
            "Link Original": it.canonical_url,
        })

    df = pd.DataFrame(table_rows)

    # Configuração das Colunas: Tipos numéricos com ordenação direta estilo Excel!
    st.dataframe(
        df,
        column_config={
            "Link Original": st.column_config.LinkColumn(
                "Link",
                help="Clique para abrir o anúncio oficial",
                display_text="Abrir ↗",
                width="small",
            ),
            "Preço": st.column_config.NumberColumn(
                "Preço (R$)",
                help="Clique no título da coluna para ordenar crescente ou decrescente",
                format="R$ %d",
                width="small",
            ),
            "R$/m²": st.column_config.NumberColumn(
                "R$/m²",
                help="Valor por metro quadrado útil",
                format="R$ %d",
                width="small",
            ),
            "Bairro": st.column_config.TextColumn("Bairro", width="medium"),
            "Área m²": st.column_config.NumberColumn(
                "Área (m²)",
                format="%d m²",
                width="small",
            ),
            "Quartos": st.column_config.NumberColumn("Qto", format="%d", width="small"),
            "Vagas": st.column_config.NumberColumn("Vg", format="%d", width="small"),
            "Banheiros": st.column_config.NumberColumn("Banh", format="%d", width="small"),
            "Tipo": st.column_config.TextColumn("Tipo", width="small"),
            "Operação": st.column_config.TextColumn("Op.", width="small"),
            "Condomínio": st.column_config.NumberColumn("Condo (R$)", format="R$ %d", width="small"),
            "Título do Imóvel": st.column_config.TextColumn("Título / Descrição", width="large"),
            "Endereço": st.column_config.TextColumn("Localização", width="medium"),
            "Fonte": st.column_config.TextColumn("Fonte", width="small"),
        },
        use_container_width=True,
        hide_index=True,
        height=680,
    )

# ==============================================================================
# 4. FOOTER: EXPORTAÇÃO E BOTÕES DE AÇÃO
# ==============================================================================
foot_col1, foot_col2, foot_col3, foot_col4, foot_col5 = st.columns([4.0, 1.3, 1.3, 1.3, 1.5])

with foot_col1:
    precos_lista = [it.price / 100 for it in raw_listings if it.price]
    m2_lista = [it.price_per_m2 / 100 for it in raw_listings if it.price_per_m2]
    p_med = (sum(precos_lista) / len(precos_lista)) if precos_lista else 0
    m2_med = (sum(m2_lista) / len(m2_lista)) if m2_lista else 0
    st.markdown(
        f"<div style='font-size: 13px; color: #334155; padding-top: 6px;'>"
        f"<b>{total_encontrados}</b> imóveis listados | "
        f"Preço médio: <b>R$ {p_med:,.0f}</b> | "
        f"Valor médio/m²: <b>R$ {m2_med:,.0f}</b> | "
        f"Base: <b>{len(sources)} fontes</b> em São Paulo"
        f"</div>",
        unsafe_allow_html=True,
    )

with foot_col2:
    if st.button("🧹 Limpar Filtros", use_container_width=True):
        st.rerun()

with foot_col3:
    if st.button("🔄 Recarregar", use_container_width=True):
        st.rerun()

with foot_col4:
    if st.button("🚀 Coletar", use_container_width=True, help="Dispara coleta rápida nas imobiliárias"):
        with st.spinner("Atualizando anúncios..."):
            svc = CollectionService(session)
            if approved_sources:
                res = svc.execute_collection(approved_sources[0].id, triggered_by="footer_action")
                st.toast(f"Coleta concluída: {res.get('found', 0)} encontrados, {res.get('created', 0)} novos.")
                st.rerun()

with foot_col5:
    csv_bytes = export_listings_to_csv(raw_listings).encode("utf-8")
    st.download_button(
        label=f"📥 Exportar ({total_encontrados})",
        data=csv_bytes,
        file_name="radar_imoveis_sp.csv",
        mime="text/csv",
        use_container_width=True,
    )
