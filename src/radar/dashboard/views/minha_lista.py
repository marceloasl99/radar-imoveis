import streamlit as st

from radar.dashboard import common as c
from radar.models import STAGES
from radar.services import user_service as us
from radar.services.export_service import export_listings_to_csv

ss = st.session_state
st.markdown("### ⭐ Minha Lista")

rows = us.list_marks(c.db())
if not rows:
    st.info("Sua lista está vazia. No **Explorar** ou no **Mapa**, selecione imóveis na tabela e clique em **⭐ À lista**.")
    st.stop()

counts = {s: sum(1 for m, _ in rows if m.stage == s) for s in STAGES}
options = ["all"] + list(STAGES)
labels = {"all": f"Todos ({len(rows)})", **{s: f"{STAGES[s]} ({counts[s]})" for s in STAGES}}
stage_sel = st.segmented_control("Etapa", options, default="all", format_func=labels.get, key="lista_stage") or "all"
shown = [(m, lst) for m, lst in rows if stage_sel == "all" or m.stage == stage_sel]
if stage_sel == "all":
    shown = [(m, lst) for m, lst in shown if m.stage != "discarded"] or shown
    st.caption("Descartados ficam ocultos em “Todos”; abra a etapa 🗑️ Descartado para vê-los.")

items = [lst for _, lst in shown]
extra = {
    "Etapa": [STAGES[m.stage] for m, _ in shown],
    "Nota": [m.note or "" for m, _ in shown],
    "Etiquetas": [m.tags or "" for m, _ in shown],
    "Preço ao marcar": [(m.price_at_mark or 0) / 100 or None for m, _ in shown],
    "Δ desde que marquei": [
        round((lst.effective_price - m.price_at_mark) / m.price_at_mark * 100, 1)
        if m.price_at_mark and lst.effective_price else None for m, lst in shown],
    "Situação": [{"active": "🟢 ativo", "possibly_inactive": "🟡 possivelmente fora do ar", "inactive": "🔴 inativo"}.get(lst.status, lst.status)
                 for _, lst in shown],
}
cols = ["Etapa", "Situação", "Score", "Op.", "Tipo", "Título", "Bairro", "Preço", "Preço ao marcar", "Δ desde que marquei",
        "Preço/m²", "Área", "Qtos", "Vagas", "Etiquetas", "Nota", "Link"]
selected = c.listings_table(items, key=f"tbl_lista_{stage_sel}", columns=cols, extra=extra)

a, b, d, e, g = st.columns([1.2, 2, 1.2, 1.4, 1.6])
n = len(selected)
if a.button("🔎 Ficha", disabled=n == 0, use_container_width=True, key="li_ficha"):
    c.ficha(selected[0].id)
new_stage = b.selectbox("Mover para", list(STAGES), format_func=STAGES.get, key="li_new_stage", label_visibility="collapsed")
if d.button(f"➡️ Mover ({n})" if n else "➡️ Mover", disabled=n == 0, use_container_width=True, key="li_move"):
    for it in selected:
        us.set_mark(c.db(), it.id, new_stage)
    st.rerun()
if e.button("🗑️ Remover", disabled=n == 0, use_container_width=True, key="li_rm", help="Tira da lista (não apaga o anúncio)"):
    for it in selected:
        us.remove_mark(c.db(), it.id)
    st.rerun()
if g.button(f"⚖️ Comparar ({n})" if n else "⚖️ Comparar", disabled=n == 0, use_container_width=True, key="li_cmp"):
    c.add_to_compare([it.id for it in selected])
    st.toast("Adicionado ao comparador.")

st.download_button("📥 Exportar lista (CSV)", export_listings_to_csv(items).encode("utf-8"), file_name="minha_lista.csv",
                   mime="text/csv")
