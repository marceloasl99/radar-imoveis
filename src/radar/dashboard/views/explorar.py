import json
from datetime import datetime

import streamlit as st

from radar.dashboard import common as c
from radar.services import user_service as us
from radar.services.export_service import export_listings_to_csv

ss = st.session_state
f = c.render_filters()
meta = c.load_meta()

sig = json.dumps(f, sort_keys=True, default=str)
if ss.get("_explorar_sig") != sig:
    ss["_explorar_sig"] = sig
    ss["page"] = 0
page = int(ss.get("page", 0))

query = c.build_query(f)
try:
    items, total = c.repo().search(**query, limit=c.PAGE_SIZE, offset=page * c.PAGE_SIZE)
except Exception as e:  # ex.: sintaxe FTS inválida
    st.warning(f"A busca livre não pôde ser interpretada ({e}). Mostrando resultados sem ela.")
    query["text_query"] = None
    items, total = c.repo().search(**query, limit=c.PAGE_SIZE, offset=page * c.PAGE_SIZE)
n_pages = max(1, (total + c.PAGE_SIZE - 1) // c.PAGE_SIZE)

# ------------------------------------------------------------------ cabeçalho
h1, h2, h3, h4 = st.columns([3, 2, 1.4, 1.6])
h1.markdown(f"### 🏠 {total:,} imóveis".replace(",", ".") + (f" <small style='color:#94a3b8'>de {meta['total']:,} ativos</small>".replace(",", ".")
            if total != meta["total"] else ""), unsafe_allow_html=True)
h2.caption(f"Atualizado em {c.local_dt(meta['last_upd'])} · {'⏳ coleta em andamento' if meta['running'] else 'coleta ociosa'}")
with h3.popover("💾 Salvar busca", use_container_width=True):
    name = st.text_input("Nome da busca", key="save_search_name", placeholder="Ex.: 2 quartos em Pinheiros até 900 mil")
    alert = st.checkbox("Avisar quando surgirem novos imóveis", value=True, key="save_search_alert")
    if st.button("Salvar", key="save_search_btn", type="primary", use_container_width=True):
        try:
            us.save_search(c.db(), name, f, alert)
            st.success("Busca salva. Veja em Buscas e Alertas.")
        except ValueError as e:
            st.error(str(e))
with h4.popover("🗂️ Colunas", use_container_width=True):
    cols = st.multiselect("Colunas visíveis", c.TABLE_COLUMNS, default=ss.get("_cols", c.DEFAULT_COLUMNS), key="cols_sel")
    ss["_cols"] = cols or c.DEFAULT_COLUMNS

c.filter_chips(f)

# ------------------------------------------------------------------ tabela
if not items:
    st.info("Nenhum imóvel corresponde aos filtros. Remova algum filtro ou use **🧹 Limpar filtros** na barra lateral.")
    if meta["total"] == 0:
        st.warning("A base está vazia. Rode `radar demo` para dados fictícios ou colete em **Administração**.")
else:
    selected = c.listings_table(items, key="tbl_explorar", columns=ss.get("_cols"))
    c.selection_actions(selected, "ex")

# ------------------------------------------------------------------ rodapé
prices = sorted(i.effective_price for i in items if i.effective_price)
m2s = sorted(i.price_per_m2 for i in items if i.price_per_m2)
f1, f2, f3, f4, f5 = st.columns([4, 0.8, 0.8, 1.2, 1.6])
f1.caption(f"Página {page + 1}/{n_pages} · mediana de preço: **{c.brl(prices[len(prices) // 2] if prices else 0)}** · "
           f"mediana de m²: **{c.brl(m2s[len(m2s) // 2] if m2s else 0)}** · ordenado por **{f['ord']}**")
if f2.button("◀", key="prev", disabled=page <= 0, use_container_width=True):
    ss["page"] = page - 1
    st.rerun()
if f3.button("▶", key="next", disabled=page >= n_pages - 1, use_container_width=True):
    ss["page"] = page + 1
    st.rerun()
with f4:
    if st.button("🚀 Coletar", key="collect", disabled=bool(meta["running"]), use_container_width=True,
                 help="Dispara a coleta em segundo plano (fonte selecionada ou todas as aprovadas)"):
        if f["fonte"]:
            c.start_cli("collect", "--source", str(meta["name_to_id"][f["fonte"]]))
        else:
            c.start_cli("collect", "--all", "--skip-empty", "3")
        st.toast("Coleta iniciada. Acompanhe em Administração › Execuções.")
        st.rerun()
with f5:
    if st.button(f"📥 CSV ({min(total, 20000):,})".replace(",", "."), key="csv_prep", use_container_width=True):
        exp, _ = c.repo().search(**{**query, "limit": 20000, "offset": 0})
        ss["csv_bytes"] = export_listings_to_csv(exp).encode("utf-8")
    if ss.get("csv_bytes"):
        st.download_button("⬇️ Baixar CSV", ss["csv_bytes"], file_name=f"radar_sp_{datetime.now():%Y%m%d_%H%M}.csv",
                           mime="text/csv", key="csv_dl", use_container_width=True)
