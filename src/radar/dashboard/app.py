import pandas as pd
import streamlit as st
from sqlalchemy import select

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository, SourceRepository
from radar.models.listing import Listing
from radar.models.source import SourceStatus
from radar.services.collection_service import CollectionService
from radar.services.export_service import export_listings_to_csv

# Configuração de tela inteira
st.set_page_config(
    page_title="Radar Imobiliário",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# CSS para interface operacional Full HD: sem sidebar, margem mínima, tabela de tela inteira
st.markdown("""
<style>
    /* Oculta completamente barra lateral e controles de menu */
    [data-testid="stSidebar"], [data-testid="collapsedControl"] {
        display: none !important;
    }
    header[data-testid="stHeader"] {
        display: none !important;
    }
    footer {
        display: none !important;
    }
    /* Área útil de 100% da tela */
    .block-container {
        padding-top: 6px !important;
        padding-bottom: 4px !important;
        padding-left: 10px !important;
        padding-right: 10px !important;
        max-width: 100% !important;
    }
    /* Menu superior barra contínua */
    .top-toolbar {
        background: #f1f5f9;
        border: 1px solid #cbd5e1;
        border-radius: 4px;
        padding: 4px 8px;
        margin-bottom: 4px;
    }
    .toolbar-label {
        font-size: 11px;
        font-weight: 600;
        color: #475569;
        margin-bottom: 2px;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }
    /* Estilo super compacto dos inputs do Streamlit */
    div[data-testid="stTextInput"] input,
    div[data-testid="stSelectbox"] select,
    div[data-testid="stNumberInput"] input {
        height: 30px !important;
        min-height: 30px !important;
        font-size: 12px !important;
        padding: 2px 6px !important;
        border-radius: 3px !important;
    }
    /* Remove espaçamentos extras verticais do Streamlit */
    div[data-testid="stVerticalBlock"] > div {
        margin-bottom: 0px !important;
        gap: 0px !important;
    }
    /* Botões compactos */
    .stButton button {
        height: 32px !important;
        min-height: 32px !important;
        font-size: 12px !important;
        padding: 2px 10px !important;
        border-radius: 4px !important;
        font-weight: 500 !important;
    }
    /* Tabela ocupando a largura total */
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

# Extração dinâmica de opções para os filtros
bairros_db = sorted({
    b[0] for b in session.execute(select(Listing.neighborhood)).all()
    if b[0] and b[0] != "Desconhecido"
})
tipos_db = sorted({
    t[0].capitalize() for t in session.execute(select(Listing.property_type)).all()
    if t[0]
})

# ==============================================================================
# MENU SUPERIOR (TOOLBAR HORIZONTAL OCUPANDO 100% DA LARGURA DA TELA)
# ==============================================================================
col_op, col_bairro, col_tipo, col_pmin, col_pmax, col_qto, col_vg, col_busca = st.columns(
    [1.1, 2.2, 1.2, 1.1, 1.1, 1.0, 1.0, 2.3]
)

with col_op:
    st.markdown("<div class='toolbar-label'>Operação</div>", unsafe_allow_html=True)
    f_op = st.selectbox(
        "Op",
        options=["Todas", "Venda", "Aluguel"],
        index=0,
        label_visibility="collapsed",
    )

with col_bairro:
    st.markdown("<div class='toolbar-label'>Bairro de São Paulo</div>", unsafe_allow_html=True)
    f_bairro = st.selectbox(
        "Bairro",
        options=["Todos os Bairros"] + bairros_db,
        index=0,
        label_visibility="collapsed",
    )

with col_tipo:
    st.markdown("<div class='toolbar-label'>Tipo do Imóvel</div>", unsafe_allow_html=True)
    f_tipo = st.selectbox(
        "Tipo",
        options=["Todos os Tipos"] + tipos_db,
        index=0,
        label_visibility="collapsed",
    )

with col_pmin:
    st.markdown("<div class='toolbar-label'>Preço De (mil R$)</div>", unsafe_allow_html=True)
    f_pmin = st.number_input(
        "PrecoMin",
        min_value=0,
        value=0,
        step=50,
        label_visibility="collapsed",
    )

with col_pmax:
    st.markdown("<div class='toolbar-label'>Preço Até (mil R$)</div>", unsafe_allow_html=True)
    f_pmax = st.number_input(
        "PrecoMax",
        min_value=0,
        value=15000,
        step=100,
        label_visibility="collapsed",
    )

with col_qto:
    st.markdown("<div class='toolbar-label'>Quartos</div>", unsafe_allow_html=True)
    f_qto = st.selectbox(
        "Qto",
        options=[None, 1, 2, 3, 4],
        format_func=lambda x: "Todos" if x is None else f"{x}+ Qto",
        label_visibility="collapsed",
    )

with col_vg:
    st.markdown("<div class='toolbar-label'>Vagas</div>", unsafe_allow_html=True)
    f_vg = st.selectbox(
        "Vg",
        options=[None, 1, 2, 3],
        format_func=lambda x: "Todas" if x is None else f"{x}+ Vg",
        label_visibility="collapsed",
    )

with col_busca:
    st.markdown("<div class='toolbar-label'>Pesquisa Livre (Rua, Título, etc.)</div>", unsafe_allow_html=True)
    f_busca = st.text_input(
        "Busca",
        value="",
        placeholder="Digite rua, condomínio, código...",
        label_visibility="collapsed",
    )

# ==============================================================================
# FILTRAGEM DOS DADOS
# ==============================================================================
stmt = select(Listing).where(Listing.status == "active")

if f_op == "Venda":
    stmt = stmt.where(Listing.operation == "sale")
elif f_op == "Aluguel":
    stmt = stmt.where(Listing.operation == "rent")

if f_bairro != "Todos os Bairros":
    stmt = stmt.where(Listing.neighborhood == f_bairro)

if f_tipo != "Todos os Tipos":
    stmt = stmt.where(Listing.property_type == f_tipo.lower())

if f_pmin > 0:
    stmt = stmt.where(Listing.price >= (f_pmin * 1000 * 100))

if f_pmax > 0 and f_pmax < 15000:
    stmt = stmt.where(Listing.price <= (f_pmax * 1000 * 100))

if f_qto is not None:
    stmt = stmt.where(Listing.bedrooms >= f_qto)

if f_vg is not None:
    stmt = stmt.where(Listing.parking_spaces >= f_vg)

# Consulta banco ordenada por preço padrão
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
# TABELA DE IMÓVEIS (TELA INTEIRA FULL HD - ORDENAÇÃO EXCEL EM CADA COLUNA)
# ==============================================================================
if total_itens == 0:
    st.info("Nenhum imóvel corresponde aos filtros selecionados acima.")
else:
    table_data = []
    for it in items:
        # Preço e m² numéricos puros para ordenação precisa de Excel ao clicar no cabeçalho
        val_preco = (it.price / 100) if it.price else ((it.rent_price / 100) if it.rent_price else None)
        val_m2 = (it.price_per_m2 / 100) if it.price_per_m2 else None
        val_condo = (it.condo_fee / 100) if it.condo_fee else None

        table_data.append({
            "Preço": val_preco,
            "R$/m²": val_m2,
            "Bairro": it.neighborhood,
            "Área": it.area_useful_m2,
            "Qto": it.bedrooms,
            "Vg": it.parking_spaces,
            "Banh": it.bathrooms,
            "Tipo": it.property_type.capitalize(),
            "Op": "Venda" if it.operation == "sale" else "Aluguel",
            "Condo": val_condo,
            "Título": it.title,
            "Endereço": it.address_public or it.neighborhood,
            "Fonte": source_map.get(it.source_id, f"#{it.source_id}"),
            "Link": it.canonical_url,
        })

    df = pd.DataFrame(table_data)

    # st.dataframe com tipos nativos e máscaras: ao clicar em qualquer cabeçalho,
    # ordena crescente ou decrescente de imediato como no Excel
    st.dataframe(
        df,
        column_config={
            "Link": st.column_config.LinkColumn(
                "Link",
                help="Abre o anúncio original em nova aba",
                display_text="Abrir ↗",
                width="small",
            ),
            "Preço": st.column_config.NumberColumn(
                "Preço (R$)",
                help="Clique para ordenar crescente / decrescente",
                format="R$ %d",
                width="small",
            ),
            "R$/m²": st.column_config.NumberColumn(
                "R$/m²",
                help="Clique para ordenar crescente / decrescente",
                format="R$ %d",
                width="small",
            ),
            "Bairro": st.column_config.TextColumn("Bairro", width="medium"),
            "Área": st.column_config.NumberColumn(
                "Área útil",
                help="Área útil em m²",
                format="%d m²",
                width="small",
            ),
            "Qto": st.column_config.NumberColumn("Qto", format="%d", width="small"),
            "Vg": st.column_config.NumberColumn("Vg", format="%d", width="small"),
            "Banh": st.column_config.NumberColumn("Banh", format="%d", width="small"),
            "Tipo": st.column_config.TextColumn("Tipo", width="small"),
            "Op": st.column_config.TextColumn("Op", width="small"),
            "Condo": st.column_config.NumberColumn("Condomínio", format="R$ %d", width="small"),
            "Título": st.column_config.TextColumn("Título / Descrição do Imóvel", width="large"),
            "Endereço": st.column_config.TextColumn("Localização / Endereço", width="medium"),
            "Fonte": st.column_config.TextColumn("Imobiliária / Fonte", width="small"),
        },
        use_container_width=True,
        hide_index=True,
        height=750,  # Ocupa toda a tela Full HD (1080p)
    )

# ==============================================================================
# FOOTER: RESUMO E BOTÕES DE AÇÕES
# ==============================================================================
f_c1, f_c2, f_c3, f_c4, f_c5 = st.columns([4.0, 1.4, 1.4, 1.4, 1.6])

with f_c1:
    precos_validos = [it.price / 100 for it in items if it.price]
    m2_validos = [it.price_per_m2 / 100 for it in items if it.price_per_m2]
    p_med = (sum(precos_validos) / len(precos_validos)) if precos_validos else 0
    m2_med = (sum(m2_validos) / len(m2_validos)) if m2_validos else 0
    st.markdown(
        f"<div style='font-size: 13px; color: #1e293b; padding-top: 6px; font-weight: 500;'>"
        f"<b>{total_itens}</b> imóveis exibidos &nbsp;|&nbsp; "
        f"Preço Médio: <b>R$ {p_med:,.0f}</b> &nbsp;|&nbsp; "
        f"Valor Médio do m²: <b>R$ {m2_med:,.0f}</b> &nbsp;|&nbsp; "
        f"<b>{len(sources)}</b> fontes monitoradas em São Paulo"
        f"</div>",
        unsafe_allow_html=True,
    )

with f_c2:
    if st.button("🧹 Resetar Filtros", use_container_width=True):
        st.rerun()

with f_c3:
    if st.button("🔄 Recarregar", use_container_width=True):
        st.rerun()

with f_c4:
    if st.button("🚀 Coletar Imóveis", use_container_width=True):
        with st.spinner("Buscando anúncios..."):
            svc = CollectionService(session)
            if approved_sources:
                res = svc.execute_collection(approved_sources[0].id, triggered_by="footer_btn")
                st.toast(f"Coleta concluída! {res.get('found', 0)} encontrados, {res.get('created', 0)} novos.")
                st.rerun()

with f_c5:
    csv_str = export_listings_to_csv(items).encode("utf-8")
    st.download_button(
        label=f"📥 Exportar CSV ({total_itens})",
        data=csv_str,
        file_name="imoveis_sp_radar.csv",
        mime="text/csv",
        use_container_width=True,
    )
