import pandas as pd
import streamlit as st

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository, SourceRepository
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

# CSS para densidade máxima de informação no notebook (sem espaços vazios, botões compactos, margem mínima)
st.markdown("""
<style>
    /* Remove margens e cabeçalhos vazios do Streamlit */
    .block-container {
        padding-top: 0.6rem !important;
        padding-bottom: 0.2rem !important;
        padding-left: 0.8rem !important;
        padding-right: 0.8rem !important;
        max-width: 100% !important;
    }
    header[data-testid="stHeader"] {
        display: none !important;
    }
    footer {
        display: none !important;
    }
    /* Reduz padding entre elementos */
    div[data-testid="stVerticalBlock"] > div {
        margin-bottom: 0.2rem !important;
    }
    /* Estilo compacto para inputs e botões */
    .stTextInput input, .stSelectbox select, .stNumberInput input {
        font-size: 13px !important;
        padding: 4px 8px !important;
        height: 32px !important;
    }
    .stButton button {
        font-size: 12px !important;
        padding: 2px 10px !important;
        height: 32px !important;
        min-height: 32px !important;
    }
    /* Tabela densa */
    div[data-testid="stDataFrame"] {
        width: 100% !important;
        font-size: 13px !important;
    }
    .metric-badge {
        font-size: 12px;
        font-weight: 600;
        background-color: #f0f2f6;
        color: #1f2937;
        padding: 3px 8px;
        border-radius: 4px;
        margin-right: 8px;
        display: inline-block;
        border: 1px solid #e5e7eb;
    }
</style>
""", unsafe_allow_html=True)

session = get_session()
listing_repo = ListingRepository(session)
source_repo = SourceRepository(session)
sources = source_repo.list_all()
source_map = {s.id: s.name for s in sources}
approved_sources = [s for s in sources if s.status == SourceStatus.APPROVED]

# 1. LINHA DE CONTROLE E AÇÕES RÁPIDAS
ctrl_col1, ctrl_col2, ctrl_col3, ctrl_col4 = st.columns([4, 1.2, 1.2, 1.6])

with ctrl_col1:
    total_db = listing_repo.count_total()
    st.markdown(
        f"<div style='padding-top: 4px;'>"
        f"<span style='font-size: 16px; font-weight: bold; margin-right: 12px;'>🏠 RADAR IMOBILIÁRIO</span>"
        f"<span class='metric-badge'>Total: <b>{total_db}</b></span>"
        f"<span class='metric-badge'>Fontes: <b>{len(sources)}</b></span>"
        f"<span class='metric-badge'>Cidade: <b>São Paulo, SP</b></span>"
        f"</div>",
        unsafe_allow_html=True,
    )

with ctrl_col2:
    if st.button("🔄 Atualizar", use_container_width=True):
        st.rerun()

with ctrl_col3:
    # Coleta rápida
    if st.button("🚀 Coletar", use_container_width=True, help="Dispara coleta rápida na primeira fonte ativa"):
        with st.spinner("Coletando..."):
            svc = CollectionService(session)
            if approved_sources:
                res = svc.execute_collection(approved_sources[0].id, triggered_by="quick_dash")
                st.toast(f"Coleta concluída: {res.get('found', 0)} encontrados, {res.get('created', 0)} novos.")
                st.rerun()

# 2. FILTROS EM LINHA ÚNICA (ULTRA COMPACTOS)
f_col1, f_col2, f_col3, f_col4, f_col5, f_col6, f_col7, f_col8 = st.columns([1.1, 1.8, 1.1, 1.1, 0.9, 0.8, 1.2, 1.0])

with f_col1:
    f_operacao = st.selectbox(
        "Operação",
        options=["todas", "sale", "rent"],
        format_func=lambda x: "Todas" if x == "todas" else ("Venda" if x == "sale" else "Aluguel"),
        label_visibility="collapsed",
    )

with f_col2:
    f_bairro = st.text_input("Bairro", placeholder="Filtrar bairro (ex: Pinheiros, Moema)...", label_visibility="collapsed")

with f_col3:
    f_pmin = st.number_input("Preço Mín", min_value=0, value=0, step=100, label_visibility="collapsed")

with f_col4:
    f_pmax = st.number_input("Preço Máx", min_value=0, value=15000, step=250, label_visibility="collapsed")

with f_col5:
    f_quartos = st.selectbox(
        "Quartos",
        options=[None, 1, 2, 3, 4],
        format_func=lambda x: "Quartos: Todos" if x is None else f"{x}+ Qto",
        label_visibility="collapsed",
    )

with f_col6:
    f_vagas = st.selectbox(
        "Vagas",
        options=[None, 1, 2, 3],
        format_func=lambda x: "Vagas: Todas" if x is None else f"{x}+ Vg",
        label_visibility="collapsed",
    )

with f_col7:
    f_ordem = st.selectbox(
        "Ordem",
        options=[
            ("price_asc", "Menor Preço"),
            ("price_desc", "Maior Preço"),
            ("m2_asc", "Menor R$/m²"),
            ("m2_desc", "Maior R$/m²"),
            ("recent", "Mais Recentes"),
        ],
        format_func=lambda x: x[1],
        label_visibility="collapsed",
    )[0]

with f_col8:
    f_fonte = st.selectbox(
        "Fonte",
        options=[None] + [s.id for s in approved_sources],
        format_func=lambda x: "Todas Fontes" if x is None else source_map.get(x, f"#{x}")[:12],
        label_visibility="collapsed",
    )

# Conversão para centavos
price_min_cents = f_pmin * 1000 * 100 if f_pmin > 0 else None
price_max_cents = f_pmax * 1000 * 100 if f_pmax > 0 and f_pmax < 15000 else None
op_param = None if f_operacao == "todas" else f_operacao

# 3. CONSULTA DOS DADOS
listings, total_filtered = listing_repo.search(
    city="São Paulo",
    operation=op_param,
    neighborhood=f_bairro.strip() if f_bairro else None,
    price_min=price_min_cents,
    price_max=price_max_cents,
    bedrooms_min=f_quartos,
    parking_min=f_vagas,
    source_id=f_fonte,
    order_by=f_ordem,
    limit=500,
)

with ctrl_col4:
    csv_bytes = export_listings_to_csv(listings).encode("utf-8")
    st.download_button(
        label=f"📥 Baixar CSV ({total_filtered})",
        data=csv_bytes,
        file_name="imoveis_sp_radar.csv",
        mime="text/csv",
        use_container_width=True,
    )

# 4. TABELA DENSA DE TELA INTEIRA (TODOS OS DETALHES VISÍVEIS)
if not listings:
    st.info("Nenhum imóvel corresponde aos filtros informados. Tente limpar ou expandir os campos.")
else:
    # Cálculo de métricas da listagem filtrada
    precos_validos = [it.price / 100 for it in listings if it.price]
    m2_validos = [it.price_per_m2 / 100 for it in listings if it.price_per_m2]
    preco_medio = sum(precos_validos) / len(precos_validos) if precos_validos else 0
    m2_medio = sum(m2_validos) / len(m2_validos) if m2_validos else 0

    st.markdown(
        f"<div style='font-size: 11px; color: #4b5563; margin-bottom: 2px;'>"
        f"Exibindo <b>{len(listings)}</b> de <b>{total_filtered}</b> imóveis filtrados | "
        f"Preço médio: <b>R$ {preco_medio:,.0f}</b> | "
        f"Média/m²: <b>R$ {m2_medio:,.0f}</b>"
        f"</div>",
        unsafe_allow_html=True,
    )

    rows = []
    for it in listings:
        # Preço formatado limpo
        if it.price:
            p_str = f"R$ {it.price / 100:,.0f}"
        elif it.rent_price:
            p_str = f"R$ {it.rent_price / 100:,.0f}/m"
        else:
            p_str = "Consulte"

        m2_str = f"R$ {it.price_per_m2 / 100:,.0f}" if it.price_per_m2 else "-"
        area_str = f"{int(it.area_useful_m2)} m²" if it.area_useful_m2 else "-"
        condo_str = f"R$ {it.condo_fee / 100:,.0f}" if it.condo_fee else "-"
        q_str = str(it.bedrooms) if it.bedrooms is not None else "-"
        v_str = str(it.parking_spaces) if it.parking_spaces is not None else "-"
        b_str = str(it.bathrooms) if it.bathrooms is not None else "-"
        op_tag = "Venda" if it.operation == "sale" else "Aluguel"
        fonte_nome = source_map.get(it.source_id, f"#{it.source_id}")

        rows.append({
            "Preço": p_str,
            "R$/m²": m2_str,
            "Bairro": it.neighborhood,
            "Área": area_str,
            "Quartos": q_str,
            "Vagas": v_str,
            "Banh": b_str,
            "Tipo": it.property_type.capitalize(),
            "Operação": op_tag,
            "Condomínio": condo_str,
            "Título / Descrição": it.title,
            "Endereço": it.address_public or "-",
            "Fonte": fonte_nome,
            "Link": it.canonical_url,
        })

    df = pd.DataFrame(rows)

    # Configuração de colunas: largura automática, link clicável, cabeçalhos compactos
    st.dataframe(
        df,
        column_config={
            "Link": st.column_config.LinkColumn(
                "Link",
                help="Abre o anúncio original em nova aba",
                display_text="Abrir ↗",
                width="small",
            ),
            "Preço": st.column_config.TextColumn("Preço", width="small"),
            "R$/m²": st.column_config.TextColumn("R$/m²", width="small"),
            "Bairro": st.column_config.TextColumn("Bairro", width="medium"),
            "Área": st.column_config.TextColumn("Área", width="small"),
            "Quartos": st.column_config.TextColumn("Qto", width="small"),
            "Vagas": st.column_config.TextColumn("Vg", width="small"),
            "Banh": st.column_config.TextColumn("Banh", width="small"),
            "Tipo": st.column_config.TextColumn("Tipo", width="small"),
            "Operação": st.column_config.TextColumn("Op.", width="small"),
            "Condomínio": st.column_config.TextColumn("Condo", width="small"),
            "Título / Descrição": st.column_config.TextColumn("Título do Anúncio", width="large"),
            "Endereço": st.column_config.TextColumn("Endereço", width="medium"),
            "Fonte": st.column_config.TextColumn("Fonte", width="small"),
        },
        use_container_width=True,
        hide_index=True,
        height=660,
    )
