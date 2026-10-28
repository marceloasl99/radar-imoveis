from datetime import datetime

import pandas as pd
import streamlit as st
from sqlalchemy import func, select

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository, SourceRepository
from radar.models.listing import Listing
from radar.models.source import SourceStatus
from radar.services.collection_service import CollectionService
from radar.services.export_service import export_listings_to_csv

# ==============================================================================
# 1. CONFIGURAÇÃO DA PÁGINA (WIDE MODE PARA TELA INTEIRA E SIDEBAR EXPANDIDA)
# ==============================================================================
st.set_page_config(
    page_title="Radar Imobiliário SP",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ==============================================================================
# 2. CSS ULTRA COMPACTO: TEMA ESCURO COERENTE, ALTA DENSIDADE E FONTES NÍTIDAS
# ==============================================================================
st.markdown("""
<style>
    /* 1. Variáveis e bordas coerentes */
    :root {
        --app-border: rgba(128, 128, 128, 0.25);
    }

    /* Container principal ocupando 100% da largura útil sem margens mortas */
    .block-container {
        padding-top: 0.25rem !important;
        padding-bottom: 4.5rem !important; /* Espaço para o rodapé fixo não cobrir os dados */
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
        max-width: 100% !important;
    }

    /* Header superior: altura zero para economizar espaço vertical */
    header[data-testid="stHeader"] {
        background: transparent !important;
        height: 0px !important;
        min-height: 0px !important;
    }
    header[data-testid="stHeader"] div[data-testid="stToolbar"] {
        display: none !important;
    }

    /* Botão de abrir/fechar a barra lateral: 100% visível e integrado ao tema */
    div[data-testid="stSidebarCollapsedControl"] {
        display: flex !important;
        visibility: visible !important;
        opacity: 1 !important;
        position: fixed !important;
        top: 6px !important;
        left: 6px !important;
        z-index: 999999 !important;
        background-color: var(--secondary-background-color, #1e293b) !important;
        color: var(--text-color, #f8fafc) !important;
        border: 1px solid var(--app-border) !important;
        border-radius: 4px !important;
        box-shadow: 0 1px 4px rgba(0, 0, 0, 0.25) !important;
        padding: 2px !important;
    }
    div[data-testid="stSidebarCollapsedControl"] button {
        color: var(--text-color, #f8fafc) !important;
    }

    /* Reduz espaçamentos de títulos e textos */
    h1, h2, h3, h4, p {
        margin-top: 0 !important;
        margin-bottom: 0.2rem !important;
    }

    /* Barra lateral estilizada com a mesma paleta elegante */
    section[data-testid="stSidebar"] {
        background-color: var(--secondary-background-color, #1e293b) !important;
        border-right: 1px solid var(--app-border) !important;
        padding-top: 0.5rem !important;
    }
    section[data-testid="stSidebar"][aria-expanded="true"] {
        width: 260px !important;
        min-width: 260px !important;
        max-width: 260px !important;
    }

    /* Labels e textos da sidebar legíveis e com alto contraste */
    section[data-testid="stSidebar"] label {
        font-size: 11px !important;
        font-weight: 600 !important;
        margin-bottom: 2px !important;
        color: var(--text-color, #f8fafc) !important;
        opacity: 0.9 !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] > div {
        margin-bottom: -10px !important;
    }
    section[data-testid="stSidebar"] .stSelectbox,
    section[data-testid="stSidebar"] .stNumberInput,
    section[data-testid="stSidebar"] .stTextInput {
        margin-bottom: 2px !important;
    }
    section[data-testid="stSidebar"] input,
    section[data-testid="stSidebar"] select,
    section[data-testid="stSidebar"] div[data-baseweb="select"] {
        font-size: 12px !important;
        min-height: 30px !important;
    }

    /* Pílulas de filtro de tipo de imóvel integradas */
    div[data-testid="stPills"] {
        margin-top: 2px !important;
        margin-bottom: 6px !important;
        gap: 6px !important;
    }
    div[data-testid="stPills"] button {
        padding: 2px 10px !important;
        font-size: 11.5px !important;
        min-height: 26px !important;
        height: 26px !important;
        line-height: 1 !important;
        border-radius: 14px !important;
    }

    /* Tabela ocupando 100% da tela */
    div[data-testid="stDataFrame"] {
        width: 100% !important;
    }
    div[data-testid="stDataFrame"] > div {
        max-height: calc(100vh - 140px) !important;
    }

    /* Botões compactos de alta densidade */
    button[kind="secondary"], button[kind="primary"], .stDownloadButton button {
        padding: 0.2rem 0.5rem !important;
        font-size: 11px !important;
        min-height: 28px !important;
        height: 28px !important;
        line-height: 1 !important;
        border-radius: 4px !important;
    }

    /* Rodapé fixo na cor e estilo do tema */
    div[data-testid="stBottom"] {
        background-color: var(--secondary-background-color, #1e293b) !important;
        border-top: 1px solid var(--app-border) !important;
        padding: 6px 14px 6px 14px !important;
        z-index: 9999 !important;
        box-shadow: 0 -2px 8px rgba(0, 0, 0, 0.2) !important;
    }
    div[data-testid="stBottom"] > div {
        max-width: 100% !important;
        padding: 0 !important;
    }
    div[data-testid="stBottom"] div[data-testid="stHorizontalBlock"] {
        align-items: center !important;
    }
    .footer-status-text {
        font-size: 11.5px !important;
        color: var(--text-color, #f8fafc) !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
        line-height: 28px !important;
    }
</style>
""", unsafe_allow_html=True)

# ==============================================================================
# CARREGAMENTO DOS DADOS E METADADOS DO BANCO
# ==============================================================================
session = get_session()
listing_repo = ListingRepository(session)
source_repo = SourceRepository(session)
sources = source_repo.list_all()
source_map = {s.id: s.name for s in sources}
approved_sources = [s for s in sources if s.status == SourceStatus.APPROVED]

# Opções dinâmicas de bairros e tipos
bairros_db = sorted({
    b[0]
    for b in session.execute(select(Listing.neighborhood)).all()
    if b[0] and b[0] != "Desconhecido"
})

TIPOS_DISPONIVEIS = ["Todos", "Apartamento", "Casa", "Comercial", "Terreno", "Cobertura"]

last_updated_dt = session.scalar(
    select(func.max(Listing.updated_at)).where(Listing.status == "active")
)
dt_str = (
    last_updated_dt.strftime("%d/%m/%Y %H:%M")
    if last_updated_dt
    else datetime.now().strftime("%d/%m/%Y %H:%M")
)

# ==============================================================================
# BARRA LATERAL (SIDEBAR): COMPACTA (260PX) COM FILTROS DE ALTA DENSIDADE
# ==============================================================================
with st.sidebar:
    st.markdown(
        "<div style='font-size: 12px; font-weight: 700; color: var(--text-color, #f8fafc); "
        "text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 6px;'>⚙️ Filtros &amp; Ordenação</div>",
        unsafe_allow_html=True,
    )

    f_bairro = st.selectbox(
        "Bairro de São Paulo",
        options=["Todos os Bairros"] + bairros_db,
        index=0,
        key="sb_bairro",
    )

    col_p1, col_p2 = st.columns(2)
    with col_p1:
        f_pmin = st.number_input(
            "Preço Mín (k)", min_value=0, value=0, step=50, key="sb_pmin"
        )
    with col_p2:
        f_pmax = st.number_input(
            "Preço Máx (k)", min_value=0, value=15000, step=100, key="sb_pmax"
        )

    col_op1, col_op2 = st.columns(2)
    with col_op1:
        f_op = st.selectbox(
            "Operação",
            options=["Todas", "Venda", "Aluguel"],
            index=0,
            key="sb_op",
        )
    with col_op2:
        f_tipo_sidebar = st.selectbox(
            "Tipo",
            options=TIPOS_DISPONIVEIS,
            index=0,
            key="sb_tipo",
        )

    col_q, col_v = st.columns(2)
    with col_q:
        f_qto = st.selectbox(
            "Quartos",
            options=[None, 1, 2, 3, 4],
            format_func=lambda x: "Todos" if x is None else f"{x}+ Qto",
            key="sb_qto",
        )
    with col_v:
        f_vg = st.selectbox(
            "Vagas",
            options=[None, 1, 2, 3],
            format_func=lambda x: "Todas" if x is None else f"{x}+ Vg",
            key="sb_vg",
        )

    col_ord1, col_ord2 = st.columns(2)
    with col_ord1:
        f_ord_col = st.selectbox(
            "Ordenar por",
            options=["Preço/m²", "Preço", "Área", "Bairro", "Quartos"],
            index=0,
            key="sb_ord_col",
            help="Também é possível clicar diretamente no título da coluna na tabela",
        )
    with col_ord2:
        f_ord_dir = st.selectbox(
            "Ordem",
            options=["Crescente (▲)", "Decrescente (▼)"],
            index=0,
            key="sb_ord_dir",
        )

    f_busca = st.text_input(
        "🔍 Busca Livre",
        placeholder="Rua, condomínio, código...",
        key="sb_busca",
    )

    f_fonte = st.selectbox(
        "Fonte / Imobiliária",
        options=["Todas as Fontes"] + [s.name for s in approved_sources],
        index=0,
        key="sb_fonte",
    )

    if st.button("🧹 Limpar Filtros", use_container_width=True, key="sb_btn_clear"):
        for k in [
            "sb_bairro",
            "sb_pmin",
            "sb_pmax",
            "sb_op",
            "sb_tipo",
            "pill_tipo",
            "sb_qto",
            "sb_vg",
            "sb_ord_col",
            "sb_ord_dir",
            "sb_busca",
            "sb_fonte",
        ]:
            if k in st.session_state:
                del st.session_state[k]
        st.rerun()

# ==============================================================================
# CABEÇALHO ULTRA COMPACTO E PÍLULAS DE FILTRO POR TIPO DE IMÓVEL
# ==============================================================================
st.markdown(
    "<div style='display: flex; justify-content: space-between; align-items: center; "
    "padding: 2px 4px 4px 4px; border-bottom: 1px solid var(--app-border, rgba(128,128,128,0.25)); margin-bottom: 4px;'>"
    "  <div style='display: flex; align-items: center; gap: 8px;'>"
    "    <span style='font-size: 13px; font-weight: 700; color: var(--text-color, #f8fafc); letter-spacing: 0.3px;'>🏠 RADAR IMOBILIÁRIO SP</span>"
    "    <span style='font-size: 11px; color: var(--text-color, #cbd5e1); background: rgba(128,128,128,0.15); "
    "          padding: 1px 6px; border-radius: 3px; border: 1px solid var(--app-border, rgba(128,128,128,0.25));'>Painel Operacional</span>"
    "    <span style='font-size: 10.5px; color: #38bdf8; background: rgba(56,189,248,0.12); "
    "          border: 1px solid rgba(56,189,248,0.25); padding: 1px 6px; border-radius: 3px;'>💡 Clique no título de qualquer coluna para alternar ordem crescente/decrescente</span>"
    "  </div>"
    "  <div style='font-size: 11.5px; color: var(--text-color, #94a3b8);'>"
    "    São Paulo (Capital)"
    "  </div>"
    "</div>",
    unsafe_allow_html=True,
)

# Filtro rápido de tipo de imóvel em pílulas logo acima da tabela (sempre visível)
tipo_pills = st.pills(
    "Tipo de Imóvel",
    options=TIPOS_DISPONIVEIS,
    default=st.session_state.get("pill_tipo", "Todos"),
    key="pill_tipo",
    label_visibility="collapsed",
)

# Sincronização entre as pílulas rápidas do topo e a sidebar
effective_tipo = tipo_pills if (tipo_pills and tipo_pills != "Todos") else f_tipo_sidebar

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

if effective_tipo and effective_tipo != "Todos":
    stmt = stmt.where(Listing.property_type == effective_tipo.lower())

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
# ÁREA PRINCIPAL: TABELA DENSA E OTIMIZADA (ST.DATAFRAME)
# ==============================================================================
table_data = []
for it in items:
    val_preco = (
        (it.price / 100)
        if it.price
        else ((it.rent_price / 100) if it.rent_price else None)
    )
    val_m2 = (it.price_per_m2 / 100) if it.price_per_m2 else None

    # Fallback de cálculo caso não esteja gravado em banco mas haja preço e área
    if val_m2 is None and val_preco and it.area_useful_m2 and it.area_useful_m2 > 0:
        val_m2 = round(val_preco / it.area_useful_m2, 2)

    comp_pct = int(it.data_completeness * 100) if it.data_completeness else 0

    table_data.append({
        "Op.": "Venda" if it.operation == "sale" else "Aluguel",
        "Tipo": (it.property_type or "imóvel").capitalize(),
        "Título": it.title or "",
        "Bairro": it.neighborhood or "",
        "Preço": float(val_preco) if val_preco is not None else None,
        "Preço/m²": float(val_m2) if val_m2 is not None else None,
        "Área": float(it.area_useful_m2) if it.area_useful_m2 is not None else None,
        "Quartos": it.bedrooms if it.bedrooms is not None else None,
        "Vagas": it.parking_spaces if it.parking_spaces is not None else None,
        "Fonte": source_map.get(it.source_id, f"#{it.source_id}"),
        "Completude": f"{comp_pct}%",
        "Link Original": it.canonical_url or "",
    })

df = pd.DataFrame(
    table_data,
    columns=[
        "Op.",
        "Tipo",
        "Título",
        "Bairro",
        "Preço",
        "Preço/m²",
        "Área",
        "Quartos",
        "Vagas",
        "Fonte",
        "Completude",
        "Link Original",
    ],
)

if not df.empty:
    df["Quartos"] = pd.to_numeric(df["Quartos"]).astype("Int64")
    df["Vagas"] = pd.to_numeric(df["Vagas"]).astype("Int64")

    # Ordenação configurada com valores nulos sempre no final
    if f_ord_col in df.columns:
        is_asc = f_ord_dir.startswith("Crescente")
        df = df.sort_values(by=f_ord_col, ascending=is_asc, na_position="last")

st.dataframe(
    df,
    column_config={
        "Op.": st.column_config.TextColumn(
            "Op.",
            width="small",
            help="Operação: Venda ou Aluguel",
        ),
        "Tipo": st.column_config.TextColumn(
            "Tipo",
            width="small",
            help="Tipo do imóvel (Apartamento, Casa, Comercial, Terreno, etc.)",
        ),
        "Título": st.column_config.TextColumn(
            "Título",
            width="large",
            help="Descrição do anúncio",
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
        "Completude": st.column_config.TextColumn(
            "Completude",
            width="small",
            help="Percentual compacto de dados preenchidos",
        ),
        "Link Original": st.column_config.LinkColumn(
            "Link Original",
            display_text="Abrir anúncio ↗",
            width="small",
            help="Abre o anúncio oficial no site de origem",
        ),
    },
    use_container_width=True,
    hide_index=True,
    height=740,
    row_height=30,
    placeholder="—",
)

# ==============================================================================
# 4. FOOTER / RODAPÉ FIXO NA PARTE INFERIOR (MÉTRICAS E BOTÕES DE AÇÃO)
# ==============================================================================
precos_validos = [it.price / 100 for it in items if it.price]
m2_validos = [it.price_per_m2 / 100 for it in items if it.price_per_m2]
p_med = (sum(precos_validos) / len(precos_validos)) if precos_validos else 0
m2_med = (sum(m2_validos) / len(m2_validos)) if m2_validos else 0

footer_container = st.bottom if hasattr(st, "bottom") else st.container()

with footer_container:
    f_col_info, f_col_clear, f_col_refresh, f_col_collect, f_col_export = st.columns(
        [4.2, 1.1, 1.2, 1.1, 1.4]
    )

    with f_col_info:
        st.markdown(
            f"<div class='footer-status-text'>"
            f"Exibindo <b>{total_itens}</b> anúncios &nbsp;|&nbsp; "
            f"Preço méd: <b>R$ {p_med:,.0f}</b> &nbsp;|&nbsp; "
            f"m²: <b>R$ {m2_med:,.0f}</b> &nbsp;|&nbsp; "
            f"Última atualização: <b>{dt_str}</b>"
            f"</div>",
            unsafe_allow_html=True,
        )

    with f_col_clear:
        if st.button("🧹 Limpar", key="f_btn_clear", use_container_width=True):
            for k in [
                "sb_bairro",
                "sb_pmin",
                "sb_pmax",
                "sb_op",
                "sb_tipo",
                "pill_tipo",
                "sb_qto",
                "sb_vg",
                "sb_ord_col",
                "sb_ord_dir",
                "sb_busca",
                "sb_fonte",
            ]:
                if k in st.session_state:
                    del st.session_state[k]
            st.rerun()

    with f_col_refresh:
        if st.button("🔄 Atualizar", key="f_btn_refresh", use_container_width=True):
            st.rerun()

    with f_col_collect:
        if st.button(
            "🚀 Coletar",
            key="f_btn_collect",
            use_container_width=True,
            help="Executa varredura nas fontes aprovadas",
        ):
            with st.spinner("Coletando..."):
                svc = CollectionService(session)
                if approved_sources:
                    res = svc.execute_collection(
                        approved_sources[0].id, triggered_by="footer_btn"
                    )
                    st.toast(
                        f"Coleta concluída! {res.get('found', 0)} encontrados, {res.get('created', 0)} novos."
                    )
                    st.rerun()

    with f_col_export:
        csv_bytes = export_listings_to_csv(items).encode("utf-8")
        st.download_button(
            label=f"📥 Exportar CSV ({total_itens})",
            data=csv_bytes,
            file_name="imoveis_sp_radar.csv",
            mime="text/csv",
            key="f_btn_export",
            use_container_width=True,
        )
