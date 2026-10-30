import logging
import os
import subprocess
import sys
from datetime import datetime

import pandas as pd
import streamlit as st
from sqlalchemy import func, select

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository, SourceRepository
from radar.domain.validation import flags_from_json
from radar.models import CollectionRun, Listing, RunStatus
from radar.models.source import SourceStatus
from radar.services.export_service import export_listings_to_csv

logger = logging.getLogger(__name__)

st.set_page_config(page_title="Radar Imobiliário SP", page_icon="🏠", layout="wide", initial_sidebar_state="collapsed")

st.markdown("""
<style>
    section[data-testid="stSidebar"], div[data-testid="stSidebarCollapsedControl"],
    button[data-testid="stSidebarCollapseButton"] { display: none !important; width: 0 !important; }
    header[data-testid="stHeader"] { display: none !important; }
    .block-container { padding: 52px 1rem 2rem 1rem !important; max-width: 100% !important; }
    .st-key-top_fixed_bar { position: fixed !important; top: 0; left: 0; right: 0; height: 48px !important; z-index: 99999;
        background-color: var(--secondary-background-color, #1e293b) !important; border-bottom: 1px solid rgba(128,128,128,.25);
        padding: 4px 16px !important; box-shadow: 0 2px 8px rgba(0,0,0,.25); display: flex; align-items: center; }
    .st-key-top_fixed_bar div[data-testid="stHorizontalBlock"] { align-items: center; gap: 8px; }
    div[data-testid="stPills"] button { padding: 2px 10px !important; font-size: 11px !important; min-height: 26px !important; height: 26px !important; border-radius: 13px !important; }
    button[kind="secondary"], button[kind="primary"], .stDownloadButton button { padding: .2rem .5rem !important; font-size: 11px !important; min-height: 28px !important; height: 28px !important; }
    .st-key-bottom_flow_bar { margin-top: 12px; padding: 10px 16px; background-color: var(--secondary-background-color, #1e293b); border: 1px solid rgba(128,128,128,.25); border-radius: 6px; }
    .footer-status-text { font-size: 11.5px; color: var(--text-color, #f8fafc); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height: 28px; }
</style>
""", unsafe_allow_html=True)

PAGE_SIZE = 200
TIPOS = {"Todos": None, "Apartamento": "apartamento", "Casa": "casa", "Cobertura": "cobertura", "Studio/Kitnet": "studio",
         "Comercial": "comercial", "Terreno": "terreno"}
ORDERS = {"Oportunidade": "opportunity", "Preço/m² ↑": "m2_asc", "Preço/m² ↓": "m2_desc", "Preço ↑": "price_asc",
          "Preço ↓": "price_desc", "Mais recentes": "recent", "Área ↓": "area_desc", "Qualidade": "quality", "Bairro": "neighborhood"}
FILTER_KEYS = ["f_bairro", "f_pmin", "f_pmax", "f_op", "f_tipo_modal", "pill_tipo", "f_qto", "f_vg", "f_ord", "f_busca",
               "f_fonte", "f_qual", "f_opp", "f_amin", "f_amax", "page"]


@st.cache_resource
def _session():
    return get_session()


session = _session()
listing_repo = ListingRepository(session)
source_repo = SourceRepository(session)


@st.cache_data(ttl=120)
def load_meta():
    srcs = source_repo.list_all()
    bairros = listing_repo.neighborhoods()
    total_active = listing_repo.count_total("active")
    last_upd = session.scalar(select(func.max(Listing.last_seen_at)).where(Listing.status == "active"))
    running = session.scalar(select(func.count(CollectionRun.id)).where(CollectionRun.status == RunStatus.RUNNING)) or 0
    return (
        {s.id: s.name for s in srcs},
        [s.name for s in srcs if s.status == SourceStatus.APPROVED],
        {s.name: s.id for s in srcs},
        bairros, total_active, last_upd, running,
    )


source_map, approved_names, name_to_id, bairros_db, total_cadastrados, last_updated_dt, runs_running = load_meta()
ss = st.session_state

# ------------------------------------------------------------------ filtros -> consulta
op_val = ss.get("f_op", "Todas")
operation = {"Venda": "sale", "Aluguel": "rent"}.get(op_val)
pill = ss.get("pill_tipo", "Todos")
tipo_label = pill if pill and pill != "Todos" else ss.get("f_tipo_modal", "Todos")
property_type = TIPOS.get(tipo_label)
if property_type == "studio":
    property_type = None  # tratado abaixo por lista
bairro = ss.get("f_bairro", "Todos os Bairros")
pmin = ss.get("f_pmin", 0)
pmax = ss.get("f_pmax", 0)
fonte = ss.get("f_fonte", "Todas as Fontes")
page = int(ss.get("page", 0))

query = dict(
    operation=operation,
    property_type=property_type,
    neighborhood=None if bairro == "Todos os Bairros" else bairro,
    price_min=pmin * 1000 * 100 if pmin else None,
    price_max=pmax * 1000 * 100 if pmax else None,
    area_min=ss.get("f_amin") or None,
    area_max=ss.get("f_amax") or None,
    bedrooms_min=ss.get("f_qto"),
    parking_min=ss.get("f_vg"),
    source_id=name_to_id.get(fonte) if fonte != "Todas as Fontes" else None,
    text_query=ss.get("f_busca", "").strip() or None,
    min_quality=ss.get("f_qual", 0.0) or None,
    min_opportunity=ss.get("f_opp", 0.0) or None,
    order_by=ORDERS.get(ss.get("f_ord", "Oportunidade"), "opportunity"),
    limit=PAGE_SIZE,
    offset=page * PAGE_SIZE,
)
try:
    items, total_itens = listing_repo.search(**query)
except Exception as e:  # ex.: sintaxe FTS
    logger.warning("Busca falhou: %s", e)
    query["text_query"] = None
    items, total_itens = listing_repo.search(**query)
if tipo_label == "Studio/Kitnet":
    items = [i for i in items if i.property_type in ("studio", "kitnet", "flat")]
n_pages = max(1, (total_itens + PAGE_SIZE - 1) // PAGE_SIZE)


def _clear():
    for k in FILTER_KEYS:
        ss.pop(k, None)


# ------------------------------------------------------------------ barra superior
with st.container(key="top_fixed_bar"):
    col_brand, col_pills, col_actions = st.columns([2.3, 4.7, 3.0])
    with col_brand:
        badge = f"{total_itens:,} de {total_cadastrados:,}".replace(",", ".") if total_itens != total_cadastrados else f"{total_cadastrados:,}".replace(",", ".") + " imóveis"
        st.markdown(f"<div style='display:flex;align-items:center;gap:8px;height:32px;'><span style='font-size:13px;font-weight:700;'>🏠 RADAR SP</span>"
                    f"<span style='font-size:11px;font-weight:700;color:#38bdf8;background:rgba(56,189,248,.14);border:1px solid rgba(56,189,248,.3);padding:1px 7px;border-radius:12px;'>📊 {badge}</span></div>",
                    unsafe_allow_html=True)
    with col_pills:
        st.pills("Tipo", options=list(TIPOS.keys()), default=ss.get("pill_tipo", "Todos"), key="pill_tipo", label_visibility="collapsed")
    with col_actions:
        c1, c2 = st.columns([1.3, 1.7])
        with c1, st.popover("⚙️ Filtros", use_container_width=True):
            st.selectbox("Bairro", options=["Todos os Bairros"] + bairros_db, key="f_bairro")
            a, b = st.columns(2)
            a.number_input("Preço mín (mil R$)", min_value=0, value=0, step=50, key="f_pmin")
            b.number_input("Preço máx (mil R$, 0 = sem limite)", min_value=0, value=0, step=100, key="f_pmax")
            a, b = st.columns(2)
            a.selectbox("Operação", options=["Todas", "Venda", "Aluguel"], key="f_op")
            b.selectbox("Tipo", options=list(TIPOS.keys()), key="f_tipo_modal")
            a, b = st.columns(2)
            a.number_input("Área mín (m²)", min_value=0, value=0, step=10, key="f_amin")
            b.number_input("Área máx (m²)", min_value=0, value=0, step=20, key="f_amax")
            a, b = st.columns(2)
            a.selectbox("Quartos", options=[None, 1, 2, 3, 4], format_func=lambda x: "Todos" if x is None else f"{x}+", key="f_qto")
            b.selectbox("Vagas", options=[None, 1, 2, 3], format_func=lambda x: "Todas" if x is None else f"{x}+", key="f_vg")
            st.slider("Qualidade mínima do dado", 0.0, 1.0, 0.0, 0.05, key="f_qual")
            st.slider("Score de oportunidade mínimo", 0.0, 100.0, 0.0, 5.0, key="f_opp")
            st.selectbox("Ordenar por", options=list(ORDERS.keys()), key="f_ord")
            st.text_input("🔍 Busca livre", placeholder="Rua, condomínio, código...", key="f_busca")
            st.selectbox("Fonte", options=["Todas as Fontes"] + approved_names, key="f_fonte")
            if st.button("🧹 Limpar filtros", use_container_width=True, key="popover_btn_clear"):
                _clear()
                st.rerun()
        with c2:
            st.markdown(f"<div style='line-height:28px;font-size:11px;text-align:right;color:#94a3b8;'>"
                        f"<b style='color:#38bdf8;'>{total_itens:,}</b> anúncios | pág. {page + 1}/{n_pages} | "
                        f"Atual.: <b style='color:#f8fafc;'>{last_updated_dt.strftime('%d/%m %H:%M') if last_updated_dt else '—'}</b></div>".replace(",", "."),
                        unsafe_allow_html=True)

# ------------------------------------------------------------------ tabela
rows = []
for it in items:
    preco = it.effective_price / 100 if it.effective_price else None
    m2 = it.price_per_m2 / 100 if it.price_per_m2 else None
    flags = flags_from_json(it.quality_flags)
    rows.append({
        "Score": it.opportunity_score,
        "vs. mediana": it.price_vs_median_pct,
        "Op.": "Venda" if it.operation == "sale" else "Aluguel",
        "Tipo": (it.property_type or "imóvel").capitalize(),
        "Título": it.title or "",
        "Bairro": it.neighborhood if it.neighborhood != "Desconhecido" else "",
        "Rua": it.street or "",
        "Preço": preco,
        "Preço/m²": m2,
        "Área": it.area_useful_m2,
        "Qtos": it.bedrooms,
        "Ban.": it.bathrooms,
        "Vagas": it.parking_spaces,
        "Cond.": it.condo_fee / 100 if it.condo_fee else None,
        "Fontes": it.seen_in_sources or 1,
        "Fonte": source_map.get(it.source_id, f"#{it.source_id}"),
        "Qualid.": it.quality_score,
        "Alertas": ", ".join(flags),
        "Visto em": it.first_seen_at.date() if it.first_seen_at else None,
        "Link": it.canonical_url or "",
    })
df = pd.DataFrame(rows, columns=["Score", "vs. mediana", "Op.", "Tipo", "Título", "Bairro", "Rua", "Preço", "Preço/m²", "Área",
                                 "Qtos", "Ban.", "Vagas", "Cond.", "Fontes", "Fonte", "Qualid.", "Alertas", "Visto em", "Link"])
if not df.empty:
    for c in ("Qtos", "Ban.", "Vagas", "Fontes"):
        df[c] = pd.to_numeric(df[c]).astype("Int64")

st.dataframe(
    df,
    column_config={
        "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f", width="small", help="Oportunidade 0-100: desconto vs. mediana do bairro, qualidade, frescor e quedas de preço"),
        "vs. mediana": st.column_config.NumberColumn("vs. mediana", format="%+.0f%%", width="small", help="Preço/m² em relação à mediana do bairro (negativo = mais barato)"),
        "Op.": st.column_config.TextColumn(width="small"), "Tipo": st.column_config.TextColumn(width="small"),
        "Título": st.column_config.TextColumn(width="large"), "Bairro": st.column_config.TextColumn(width="medium"),
        "Rua": st.column_config.TextColumn(width="medium"),
        "Preço": st.column_config.NumberColumn(format="R$ %d", width="small"),
        "Preço/m²": st.column_config.NumberColumn(format="R$ %d", width="small"),
        "Área": st.column_config.NumberColumn(format="%d m²", width="small"),
        "Cond.": st.column_config.NumberColumn(format="R$ %d", width="small"),
        "Qualid.": st.column_config.ProgressColumn("Qualid.", min_value=0, max_value=1, format="%.2f", width="small"),
        "Alertas": st.column_config.TextColumn(width="medium"),
        "Visto em": st.column_config.DateColumn(format="DD/MM/YYYY", width="small"),
        "Link": st.column_config.LinkColumn("Link", display_text="Abrir ↗", width="small"),
    },
    use_container_width=True, hide_index=True, height=min(760, 40 + 30 * max(len(df), 3)), row_height=30, placeholder="—",
)

# ------------------------------------------------------------------ rodapé
with st.container(key="bottom_flow_bar"):
    c_info, c_prev, c_next, c_clear, c_collect, c_export = st.columns([3.6, 0.8, 0.8, 1.0, 1.1, 1.5])
    precos = [r["Preço"] for r in rows if r["Preço"]]
    m2s = [r["Preço/m²"] for r in rows if r["Preço/m²"]]
    med_p = sorted(precos)[len(precos) // 2] if precos else 0
    med_m2 = sorted(m2s)[len(m2s) // 2] if m2s else 0
    with c_info:
        st.markdown(f"<div class='footer-status-text'>Página com <b>{len(rows)}</b> de <b>{total_itens:,}</b> | Preço mediano: <b>R$ {med_p:,.0f}</b> | "
                    f"m² mediano: <b>R$ {med_m2:,.0f}</b> | {'⏳ coleta em andamento' if runs_running else 'Coleta ociosa'}</div>".replace(",", "."),
                    unsafe_allow_html=True)
    with c_prev:
        if st.button("◀", key="btn_prev", disabled=page <= 0, use_container_width=True):
            ss["page"] = page - 1
            st.rerun()
    with c_next:
        if st.button("▶", key="btn_next", disabled=page >= n_pages - 1, use_container_width=True):
            ss["page"] = page + 1
            st.rerun()
    with c_clear:
        if st.button("🧹 Limpar", key="f_btn_clear", use_container_width=True):
            _clear()
            st.rerun()
    with c_collect:
        if st.button("🚀 Coletar", key="f_btn_collect", use_container_width=True, disabled=bool(runs_running),
                     help="Dispara a varredura em segundo plano (não trava a interface)"):
            cmd = [sys.executable, "-m", "radar.cli", "collect", "--all", "--skip-empty", "3"]
            if fonte != "Todas as Fontes":
                cmd = [sys.executable, "-m", "radar.cli", "collect", "--source", str(name_to_id[fonte])]
            env = dict(os.environ)
            env.setdefault("PYTHONPATH", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
            subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            load_meta.clear()
            st.toast("Coleta iniciada em segundo plano. Acompanhe em 'Fontes e Execuções'.")
            st.rerun()
    with c_export:
        if st.button(f"📥 CSV ({min(total_itens, 20000):,})".replace(",", "."), key="f_btn_export_prep", use_container_width=True):
            exp_items, _ = listing_repo.search(**{**query, "limit": 20000, "offset": 0})
            ss["csv_bytes"] = export_listings_to_csv(exp_items).encode("utf-8")
        if ss.get("csv_bytes"):
            st.download_button("⬇️ Baixar CSV", data=ss["csv_bytes"], file_name=f"radar_sp_{datetime.now():%Y%m%d_%H%M}.csv",
                               mime="text/csv", key="f_btn_export", use_container_width=True)
