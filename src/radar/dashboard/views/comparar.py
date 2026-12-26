import pandas as pd
import streamlit as st

from radar.dashboard import common as c

ss = st.session_state
st.markdown("### ⚖️ Comparar imóveis")

ids = list(ss.get("_compare", []))
if not ids:
    st.info("Nenhum imóvel no comparador. No **Explorar**, **Mapa** ou **Minha Lista**, selecione de 2 a 4 imóveis e clique em **⚖️ Comparar**.")
    st.stop()

lr = c.repo()
items = [x for x in (lr.get(i) for i in ids) if x]
src = c.load_meta()["source_map"]

top = st.columns(len(items) + 1)
for col, it in zip(top, items, strict=False):
    with col:
        if st.button("✕ Remover", key=f"cmp_rm_{it.id}", use_container_width=True):
            ss["_compare"] = [i for i in ids if i != it.id]
            st.rerun()
if top[-1].button("🧹 Limpar tudo", use_container_width=True):
    ss["_compare"] = []
    st.rerun()

# (rótulo, extrator numérico, formatador, menor_é_melhor | None = sem destaque)
ROWS = [
    ("Título", lambda i: i.title, lambda v: v, None),
    ("Operação", lambda i: "Venda" if i.operation == "sale" else "Aluguel", lambda v: v, None),
    ("Tipo", lambda i: (i.property_type or "").capitalize(), lambda v: v, None),
    ("Bairro", lambda i: i.neighborhood, lambda v: v, None),
    ("Preço", lambda i: i.effective_price, lambda v: c.brl(v), True),
    ("Preço/m²", lambda i: i.price_per_m2, lambda v: c.brl(v), True),
    ("vs. mediana do bairro", lambda i: i.price_vs_median_pct, lambda v: f"{v:+.0f}%", True),
    ("Condomínio", lambda i: i.condo_fee, lambda v: c.brl(v), True),
    ("IPTU", lambda i: i.property_tax, lambda v: c.brl(v), True),
    ("Área útil", lambda i: i.area_useful_m2, lambda v: c.num(v, " m²"), False),
    ("Quartos", lambda i: i.bedrooms, lambda v: str(v), False),
    ("Suítes", lambda i: i.suites, lambda v: str(v), False),
    ("Banheiros", lambda i: i.bathrooms, lambda v: str(v), False),
    ("Vagas", lambda i: i.parking_spaces, lambda v: str(v), False),
    ("Score de oportunidade", lambda i: i.opportunity_score, lambda v: f"{v:.0f}", False),
    ("Qualidade do dado", lambda i: i.quality_score, lambda v: f"{v:.2f}", False),
    ("Fonte", lambda i: src.get(i.source_id, "—"), lambda v: v, None),
    ("Link", lambda i: i.canonical_url, lambda v: v, None),
]

cols = [f"Imóvel {n + 1}" for n in range(len(items))]
table, best = [], set()
for label, getter, fmt, lower_better in ROWS:
    vals = [getter(i) for i in items]
    table.append([("—" if v in (None, "") else fmt(v)) for v in vals])
    if lower_better is not None and len(items) > 1:
        nums = [(v, k) for k, v in enumerate(vals) if isinstance(v, int | float)]
        if len({v for v, _ in nums}) > 1:
            target = min(v for v, _ in nums) if lower_better else max(v for v, _ in nums)
            best.update((len(table) - 1, k) for v, k in nums if v == target)

df = pd.DataFrame(table, index=[r[0] for r in ROWS], columns=cols)


def _hl(data: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame("", index=data.index, columns=data.columns)
    for r, k in best:
        out.iat[r, k] = "background-color: rgba(34,197,94,.28); font-weight: 700"
    return out


st.dataframe(df.style.apply(_hl, axis=None), use_container_width=True, height=40 + 35 * len(ROWS))
st.caption("Em verde, o melhor valor de cada linha (menor preço, custo e desvio da mediana; maior área, vagas e score).")
