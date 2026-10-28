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
# 1. CONFIGURAÇÃO DA PÁGINA (WIDE MODE, SEM BARRA LATERAL)
# ==============================================================================
st.set_page_config(
    page_title="Radar Imobiliário SP",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ==============================================================================
# 2. CSS: MENU SUPERIOR FIXO, SEM MENU LATERAL, TABELA CENTRAL E SEM JANELA DUPLA
# ==============================================================================
st.markdown("""
<style>
    /* 1. Oculta completamente a barra lateral esquerda */
    section[data-testid="stSidebar"],
    div[data-testid="stSidebarCollapsedControl"],
    button[data-testid="stSidebarCollapseButton"] {
        display: none !important;
        visibility: hidden !important;
        width: 0px !important;
    }

    /* 2. Oculta cabeçalho nativo vazio do Streamlit */
    header[data-testid="stHeader"] {
        display: none !important;
    }

    /* 3. Margens da página principal para acomodar o menu superior fixo */
    .block-container {
        padding-top: 52px !important; /* Espaço para o menu superior fixo */
        padding-bottom: 2rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
        max-width: 100% !important;
    }

    /* 4. Menu Superior Pequeno e Fixo */
    .st-key-top_fixed_bar {
        position: fixed !important;
        top: 0 !important;
        left: 0 !important;
        right: 0 !important;
        height: 48px !important;
        z-index: 99999 !important;
        background-color: var(--secondary-background-color, #1e293b) !important;
        border-bottom: 1px solid rgba(128, 128, 128, 0.25) !important;
        padding: 4px 16px !important;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.25) !important;
        display: flex !important;
        align-items: center !important;
    }
    .st-key-top_fixed_bar div[data-testid="stHorizontalBlock"] {
        align-items: center !important;
        gap: 8px !important;
    }

    /* 5. Tabela na página central (sem janela dentro de janela / sem rolagem interna dupla) */
    div[data-testid="stDataFrame"] {
        width: 100% !important;
    }
    div[data-testid="stDataFrame"] > div {
        max-height: none !important; /* Remove limitação rígida de altura */
    }

    /* 6. Pílulas de filtro rápidas e compactas */
    div[data-testid="stPills"] {
        margin: 0 !important;
        gap: 4px !important;
    }
    div[data-testid="stPills"] button {
        padding: 2px 10px !important;
        font-size: 11px !important;
        min-height: 26px !important;
        height: 26px !important;
        line-height: 1 !important;
        border-radius: 13px !important;
    }

    /* 7. Botões compactos */
    button[kind="secondary"], button[kind="primary"], .stDownloadButton button {
        padding: 0.2rem 0.5rem !important;
        font-size: 11px !important;
        min-height: 28px !important;
        height: 28px !important;
        line-height: 1 !important;
        border-radius: 4px !important;
    }

    /* 8. Menu Inferior / Rodapé NÃO FIXO */
    .st-key-bottom_flow_bar {
        margin-top: 16px !important;
        padding: 12px 16px !important;
        background-color: var(--secondary-background-color, #1e293b) !important;
        border: 1px solid rgba(128, 128, 128, 0.25) !important;
        border-radius: 6px !important;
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
# 2. MENU SUPERIOR PEQUENO FIXO COM ACESSO AO POPUP DE FILTROS E PÍLULAS
# ==============================================================================
with st.container(key="top_fixed_bar"):
    col_brand, col_pills, col_actions = st.columns([2.0, 5.0, 3.0])

    with col_brand:
        st.markdown(
            "<div style='display: flex; align-items: center; gap: 8px; height: 32px;'>"
            "  <span style='font-size: 13px; font-weight: 700; color: var(--text-color, #f8fafc);'>🏠 RADAR SP</span>"
            "  <span style='font-size: 10px; color: #38bdf8; background: rgba(56,189,248,0.12); "
            "        border: 1px solid rgba(56,189,248,0.25); padding: 1px 5px; border-radius: 3px;'>São Paulo</span>"
            "</div>",
            unsafe_allow_html=True,
        )

    with col_pills:
        # Pílulas rápidas de tipo no menu superior fixo
        tipo_pills = st.pills(
            "Tipo",
            options=TIPOS_DISPONIVEIS,
            default=st.session_state.get("pill_tipo", "Todos"),
            key="pill_tipo",
            label_visibility="collapsed",
        )

    with col_actions:
        col_btn_filters, col_stats = st.columns([1.6, 1.4])

        # POPUP com todos os filtros (substitui a barra lateral esquerda)
        with col_btn_filters, st.popover("⚙️ Filtros", use_container_width=True, help="Abrir filtros de pesquisa"):
            st.markdown(
                "<div style='font-size: 12px; font-weight: 700; color: var(--text-color, #f8fafc); "
                "text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 8px;'>⚙️ Filtros Avançados</div>",
                unsafe_allow_html=True,
            )

            f_bairro = st.selectbox(
                "Bairro de São Paulo",
                options=["Todos os Bairros"] + bairros_db,
                index=0,
                key="f_bairro",
            )

            col_p1, col_p2 = st.columns(2)
            with col_p1:
                f_pmin = st.number_input("Preço Mín (mil R$)", min_value=0, value=0, step=50, key="f_pmin")
            with col_p2:
                f_pmax = st.number_input("Preço Máx (mil R$)", min_value=0, value=15000, step=100, key="f_pmax")

            col_op1, col_op2 = st.columns(2)
            with col_op1:
                f_op = st.selectbox("Operação", options=["Todas", "Venda", "Aluguel"], index=0, key="f_op")
            with col_op2:
                f_tipo_modal = st.selectbox("Tipo de Imóvel", options=TIPOS_DISPONIVEIS, index=0, key="f_tipo_modal")

            col_q, col_v = st.columns(2)
            with col_q:
                f_qto = st.selectbox(
                    "Quartos",
                    options=[None, 1, 2, 3, 4],
                    format_func=lambda x: "Todos" if x is None else f"{x}+ Qto",
                    key="f_qto",
                )
            with col_v:
                f_vg = st.selectbox(
                    "Vagas",
                    options=[None, 1, 2, 3],
                    format_func=lambda x: "Todas" if x is None else f"{x}+ Vg",
                    key="f_vg",
                )

            col_ord1, col_ord2 = st.columns(2)
            with col_ord1:
                f_ord_col = st.selectbox(
                    "Ordenar por",
                    options=["Preço/m²", "Preço", "Área", "Bairro", "Quartos"],
                    index=0,
                    key="f_ord_col",
                )
            with col_ord2:
                f_ord_dir = st.selectbox(
                    "Ordem",
                    options=["Crescente (▲)", "Decrescente (▼)"],
                    index=0,
                    key="f_ord_dir",
                )

            f_busca = st.text_input("🔍 Busca Livre", placeholder="Rua, condomínio, código...", key="f_busca")

            f_fonte = st.selectbox(
                "Fonte / Imobiliária",
                options=["Todas as Fontes"] + [s.name for s in approved_sources],
                index=0,
                key="f_fonte",
            )

            if st.button("🧹 Limpar Todos os Filtros", use_container_width=True, key="popover_btn_clear"):
                for k in [
                    "f_bairro", "f_pmin", "f_pmax", "f_op", "f_tipo_modal",
                    "pill_tipo", "f_qto", "f_vg", "f_ord_col", "f_ord_dir",
                    "f_busca", "f_fonte",
                ]:
                    if k in st.session_state:
                        del st.session_state[k]
                st.rerun()

        with col_stats:
            st.markdown(
                f"<div style='line-height: 28px; font-size: 11px; text-align: right; color: #94a3b8;'>"
                f"Atual: <b style='color:#f8fafc;'>{last_updated_dt.strftime('%H:%M') if last_updated_dt else '—'}</b>"
                f"</div>",
                unsafe_allow_html=True,
            )

# Tipo efetivo sincronizado
effective_tipo = tipo_pills if (tipo_pills and tipo_pills != "Todos") else st.session_state.get("f_tipo_modal", "Todos")

# ==============================================================================
# FILTRAGEM DOS DADOS NO BANCO
# ==============================================================================
stmt = select(Listing).where(Listing.status == "active")

f_op_val = st.session_state.get("f_op", "Todas")
if f_op_val == "Venda":
    stmt = stmt.where(Listing.operation == "sale")
elif f_op_val == "Aluguel":
    stmt = stmt.where(Listing.operation == "rent")

f_bairro_val = st.session_state.get("f_bairro", "Todos os Bairros")
if f_bairro_val != "Todos os Bairros":
    stmt = stmt.where(Listing.neighborhood == f_bairro_val)

if effective_tipo and effective_tipo != "Todos":
    stmt = stmt.where(Listing.property_type == effective_tipo.lower())

f_fonte_val = st.session_state.get("f_fonte", "Todas as Fontes")
if f_fonte_val != "Todas as Fontes":
    for s in approved_sources:
        if s.name == f_fonte_val:
            stmt = stmt.where(Listing.source_id == s.id)
            break

f_pmin_val = st.session_state.get("f_pmin", 0)
if f_pmin_val > 0:
    stmt = stmt.where(Listing.price >= (f_pmin_val * 1000 * 100))

f_pmax_val = st.session_state.get("f_pmax", 15000)
if f_pmax_val > 0 and f_pmax_val < 15000:
    stmt = stmt.where(Listing.price <= (f_pmax_val * 1000 * 100))

f_qto_val = st.session_state.get("f_qto", None)
if f_qto_val is not None:
    stmt = stmt.where(Listing.bedrooms >= f_qto_val)

f_vg_val = st.session_state.get("f_vg", None)
if f_vg_val is not None:
    stmt = stmt.where(Listing.parking_spaces >= f_vg_val)

stmt = stmt.order_by(Listing.price.asc().nullslast())
items = list(session.scalars(stmt).all())

# Filtro de busca livre
f_busca_val = st.session_state.get("f_busca", "").strip()
if f_busca_val:
    b_term = f_busca_val.lower()
    items = [
        it for it in items
        if b_term in (it.title or "").lower()
        or b_term in (it.address_public or "").lower()
        or b_term in (it.neighborhood or "").lower()
        or b_term in (it.external_id or "").lower()
    ]

total_itens = len(items)

# ==============================================================================
# 3. ÁREA PRINCIPAL: TABELA CENTRAL (SEM JANELA DENTRO DE JANELA)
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
    ord_col = st.session_state.get("f_ord_col", "Preço/m²")
    ord_dir = st.session_state.get("f_ord_dir", "Crescente (▲)")
    if ord_col in df.columns:
        is_asc = ord_dir.startswith("Crescente")
        df = df.sort_values(by=ord_col, ascending=is_asc, na_position="last")

# Renderização natural na página central: height='content' evita a "janela dentro de janela"
st.dataframe(
    df,
    column_config={
        "Op.": st.column_config.TextColumn("Op.", width="small", help="Venda ou Aluguel"),
        "Tipo": st.column_config.TextColumn("Tipo", width="small", help="Tipo do imóvel"),
        "Título": st.column_config.TextColumn("Título", width="large", help="Descrição do anúncio"),
        "Bairro": st.column_config.TextColumn("Bairro", width="medium"),
        "Preço": st.column_config.NumberColumn("Preço", format="R$ %d", width="small", help="Clique no título para ordenar ▲/▼"),
        "Preço/m²": st.column_config.NumberColumn("Preço/m²", format="R$ %d", width="small", help="Clique no título para ordenar ▲/▼"),
        "Área": st.column_config.NumberColumn("Área", format="%d m²", width="small", help="Clique no título para ordenar ▲/▼"),
        "Quartos": st.column_config.NumberColumn("Quartos", format="%d", width="small"),
        "Vagas": st.column_config.NumberColumn("Vagas", format="%d", width="small"),
        "Fonte": st.column_config.TextColumn("Fonte", width="small"),
        "Completude": st.column_config.TextColumn("Completude", width="small"),
        "Link Original": st.column_config.LinkColumn("Link Original", display_text="Abrir anúncio ↗", width="small"),
    },
    use_container_width=True,
    hide_index=True,
    height="content",
    row_height=30,
    placeholder="—",
)

# ==============================================================================
# 4. MENU INFERIOR / RODAPÉ (NÃO FIXO) COM AÇÕES E STATUS
# ==============================================================================
precos_validos = [it.price / 100 for it in items if it.price]
m2_validos = [it.price_per_m2 / 100 for it in items if it.price_per_m2]
p_med = (sum(precos_validos) / len(precos_validos)) if precos_validos else 0
m2_med = (sum(m2_validos) / len(m2_validos)) if m2_validos else 0

with st.container(key="bottom_flow_bar"):
    f_col_info, f_col_clear, f_col_refresh, f_col_collect, f_col_export = st.columns(
        [4.2, 1.1, 1.2, 1.1, 1.4]
    )

    with f_col_info:
        st.markdown(
            f"<div class='footer-status-text'>"
            f"Exibindo <b>{total_itens}</b> anúncios &nbsp;|&nbsp; "
            f"Preço méd: <b>R$ {p_med:,.0f}</b> &nbsp;|&nbsp; "
            f"m²: <b>R$ {m2_med:,.0f}</b> &nbsp;|&nbsp; "
            f"Atualização: <b>{dt_str}</b>"
            f"</div>",
            unsafe_allow_html=True,
        )

    with f_col_clear:
        if st.button("🧹 Limpar", key="f_btn_clear", use_container_width=True):
            for k in [
                "f_bairro", "f_pmin", "f_pmax", "f_op", "f_tipo_modal",
                "pill_tipo", "f_qto", "f_vg", "f_ord_col", "f_ord_dir",
                "f_busca", "f_fonte",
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
