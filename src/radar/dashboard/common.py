"""Componentes compartilhados do dashboard: sessão, filtros, tabela, ficha do imóvel e utilidades."""

import os
import subprocess
import sys
from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import func, select

from radar.db.engine import get_session
from radar.db.repositories import ListingRepository, SourceRepository
from radar.domain.geo_regions import approx_point
from radar.domain.validation import flags_from_json
from radar.models import STAGES, CollectionRun, DuplicateCandidate, Listing, RunStatus, SourceStatus
from radar.services import user_service as us
from radar.services.filters import (
    ATALHOS,
    DEFAULT_FILTERS,
    ORDERS,
    TIPOS,
    active_filter_labels,
    clear_filter,
    filters_to_query,
    normalize_filters,
)

ss = st.session_state
PAGE_SIZE = 200

FLAG_HELP = {
    "sem_preco": "Nenhum preço informado.", "preco_fora_faixa": "Preço de venda fora da faixa plausível.",
    "aluguel_fora_faixa": "Aluguel fora da faixa plausível.", "preco_m2_implausivel": "Preço/m² implausível para São Paulo.",
    "sem_area": "Área não informada.", "area_fora_faixa": "Área fora da faixa plausível.",
    "sem_bairro": "Bairro desconhecido.", "sem_quartos": "Quartos não informados.",
    "quartos_implausivel": "Quantidade de quartos implausível.", "fora_de_sao_paulo": "Anúncio fora da capital.",
    "tipo_desconhecido": "Tipo de imóvel não reconhecido.", "titulo_fraco": "Título genérico ou muito curto.",
}


# ------------------------------------------------------------------ banco
def db():
    """Uma sessão por sessão do navegador; `refresh_db` descarta a leitura antiga a cada execução."""
    if "_db" not in ss:
        ss["_db"] = get_session()
    return ss["_db"]


def refresh_db():
    s = db()
    try:
        s.rollback()
    except Exception:
        ss.pop("_db", None)


def repo() -> ListingRepository:
    return ListingRepository(db())


@st.cache_data(ttl=60, show_spinner=False)
def load_meta() -> dict:
    s = get_session()
    try:
        srcs = SourceRepository(s).list_all()
        r = ListingRepository(s)
        running = s.scalar(select(func.count(CollectionRun.id)).where(CollectionRun.status == RunStatus.RUNNING)) or 0
        return {
            "source_map": {x.id: x.name for x in srcs},
            "name_to_id": {x.name: x.id for x in srcs},
            "approved": [x.name for x in srcs if x.status == SourceStatus.APPROVED],
            "all_names": [x.name for x in srcs],
            "bairros": r.neighborhoods(),
            "total": r.count_total("active"),
            "last_upd": s.scalar(select(func.max(Listing.last_seen_at)).where(Listing.status == "active")),
            "running": running,
        }
    finally:
        s.close()


def start_cli(*args: str) -> None:
    """Executa `radar <args>` em processo separado, sem travar a interface."""
    env = dict(os.environ)
    src = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    kwargs = {"start_new_session": True} if os.name == "posix" else {"creationflags": 0x00000008 | 0x00000200}
    subprocess.Popen([sys.executable, "-m", "radar.cli", *args], env=env, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, **kwargs)
    load_meta.clear()


# ------------------------------------------------------------------ formatação
def brl(cents, decimals: int = 0) -> str:
    if not cents:
        return "—"
    return f"R$ {cents / 100:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def num(v, suffix: str = "") -> str:
    return "—" if v is None else f"{v:,.0f}{suffix}".replace(",", ".")


def local_dt(dt: datetime | None, fmt: str = "%d/%m/%Y %H:%M") -> str:
    return dt.strftime(fmt) if dt else "—"


# ------------------------------------------------------------------ filtros
def get_filters() -> dict:
    return normalize_filters(ss.get("_filters"))


def set_filters(f: dict) -> None:
    """Define os filtros (inclusive os widgets). Pode ser chamado em callbacks ou antes de mudar de página."""
    ss["_filters"] = normalize_filters(f)
    for name in DEFAULT_FILTERS:
        ss.pop(f"f_{name}", None)


def _seed(name: str, valid=None):
    key = f"f_{name}"
    if key not in ss:
        val = get_filters()[name]
        if valid is not None:
            val = [v for v in val if v in valid] if isinstance(val, list) else (val if val in valid else None)
        ss[key] = val


def render_filters(show_region: bool = True, show_order: bool = True) -> dict:
    """Barra lateral de filtros. Persiste entre páginas e devolve o dicionário de filtros atual."""
    meta = load_meta()
    regions = us.list_regions(db())
    region_names = {r.id: r.name for r in regions}
    with st.sidebar:
        st.markdown("### 🔎 Filtros")
        for n in ("op", "ord", "pmin", "pmax", "amin", "amax", "qual", "opp", "busca", "approx", "hide_discarded"):
            _seed(n)
        _seed("tipos", list(TIPOS))
        _seed("bairros", meta["bairros"])
        _seed("atalhos", ATALHOS)
        _seed("qto", [None, 1, 2, 3, 4])
        _seed("vg", [None, 1, 2, 3])
        _seed("fonte", [None] + meta["all_names"])
        _seed("region_id", [None] + list(region_names))

        st.pills("Atalhos", ATALHOS, selection_mode="multi", key="f_atalhos")
        st.segmented_control("Operação", ["Todas", "Venda", "Aluguel"], key="f_op", selection_mode="single")
        st.multiselect("Tipo", list(TIPOS), key="f_tipos", placeholder="Todos os tipos")
        st.multiselect("Bairros", meta["bairros"], key="f_bairros", placeholder="Todos os bairros")
        a, b = st.columns(2)
        a.number_input("Preço mín (mil R$)", min_value=0, step=50, key="f_pmin")
        b.number_input("Preço máx (mil R$)", min_value=0, step=100, key="f_pmax", help="0 = sem limite")
        a, b = st.columns(2)
        a.number_input("Área mín (m²)", min_value=0, step=10, key="f_amin")
        b.number_input("Área máx (m²)", min_value=0, step=20, key="f_amax", help="0 = sem limite")
        a, b = st.columns(2)
        a.selectbox("Quartos", [None, 1, 2, 3, 4], key="f_qto", format_func=lambda x: "Todos" if x is None else f"{x}+")
        b.selectbox("Vagas", [None, 1, 2, 3], key="f_vg", format_func=lambda x: "Todas" if x is None else f"{x}+")
        st.text_input("Busca livre", placeholder="Rua, condomínio, código…", key="f_busca")
        with st.expander("Mais filtros"):
            st.slider("Qualidade mínima do dado", 0.0, 1.0, step=0.05, key="f_qual")
            st.slider("Score mínimo", 0.0, 100.0, step=5.0, key="f_opp")
            st.selectbox("Fonte", [None] + meta["all_names"], key="f_fonte", format_func=lambda x: "Todas" if x is None else x)
            st.checkbox("Ocultar descartados da minha lista", key="f_hide_discarded")
            if show_region:
                st.selectbox("Região salva", [None] + list(region_names), key="f_region_id",
                             format_func=lambda x: "Nenhuma" if x is None else region_names.get(x, x))
                st.checkbox("Incluir imóveis com localização aproximada (centro do bairro)", key="f_approx")
        if show_order:
            st.selectbox("Ordenar por", list(ORDERS), key="f_ord")
        st.button("🧹 Limpar filtros", use_container_width=True, on_click=lambda: set_filters(DEFAULT_FILTERS))

    f = {n: ss.get(f"f_{n}", DEFAULT_FILTERS[n]) for n in DEFAULT_FILTERS}
    f["op"] = f["op"] or "Todas"
    for k in ("pmin", "pmax", "amin", "amax"):
        f[k] = int(f[k] or 0)
    if not show_region:
        f["region_id"] = get_filters()["region_id"]
    ss["_filters"] = normalize_filters(f)
    return ss["_filters"]


def build_query(f: dict, region_geojson: str | None = None) -> dict:
    meta = load_meta()
    if region_geojson is None and f.get("region_id"):
        reg = next((r for r in us.list_regions(db()) if r.id == f["region_id"]), None)
        region_geojson = reg.geojson if reg else None
    return filters_to_query(f, meta["name_to_id"], region_geojson)


def filter_chips(f: dict) -> None:
    """Filtros ativos como botões que removem o filtro com um clique."""
    names = {r.id: r.name for r in us.list_regions(db())}
    labels = active_filter_labels(f, names)
    # "Ocultar descartados" é padrão; não vira chip
    if not labels:
        return
    cols = st.columns(min(len(labels), 6) or 1)
    for i, (key, text) in enumerate(labels.items()):
        cols[i % len(cols)].button(f"✕ {text}", key=f"chip_{key}", use_container_width=True,
                                   on_click=lambda k=key: set_filters(clear_filter(get_filters(), k)))


# ------------------------------------------------------------------ tabela
TABLE_COLUMNS = ["Lista", "Score", "vs. mediana", "Op.", "Tipo", "Título", "Bairro", "Rua", "Preço", "Preço/m²", "Área",
                 "Qtos", "Ban.", "Vagas", "Cond.", "Fontes", "Fonte", "Qualid.", "Alertas", "Visto em", "Link"]
DEFAULT_COLUMNS = ["Lista", "Score", "vs. mediana", "Op.", "Tipo", "Título", "Bairro", "Preço", "Preço/m²", "Área", "Qtos",
                   "Vagas", "Fontes", "Fonte", "Visto em", "Link"]


def listings_df(items: list[Listing]) -> pd.DataFrame:
    marks = us.marked_ids(db())
    source_map = load_meta()["source_map"]
    rows = []
    for it in items:
        stage = marks.get(it.id)
        rows.append({
            "Lista": STAGES[stage].split(" ")[0] if stage else "",
            "Score": it.opportunity_score, "vs. mediana": it.price_vs_median_pct,
            "Op.": "Venda" if it.operation == "sale" else "Aluguel",
            "Tipo": (it.property_type or "imóvel").capitalize(), "Título": it.title or "",
            "Bairro": it.neighborhood if it.neighborhood != "Desconhecido" else "", "Rua": it.street or "",
            "Preço": it.effective_price / 100 if it.effective_price else None,
            "Preço/m²": it.price_per_m2 / 100 if it.price_per_m2 else None, "Área": it.area_useful_m2,
            "Qtos": it.bedrooms, "Ban.": it.bathrooms, "Vagas": it.parking_spaces,
            "Cond.": it.condo_fee / 100 if it.condo_fee else None, "Fontes": it.seen_in_sources or 1,
            "Fonte": source_map.get(it.source_id, f"#{it.source_id}"), "Qualid.": it.quality_score,
            "Alertas": ", ".join(flags_from_json(it.quality_flags)),
            "Visto em": it.first_seen_at.date() if it.first_seen_at else None, "Link": it.canonical_url or "",
        })
    df = pd.DataFrame(rows, columns=TABLE_COLUMNS)
    for c in ("Qtos", "Ban.", "Vagas", "Fontes"):
        df[c] = pd.to_numeric(df[c]).astype("Int64")
    return df


def listings_table(items: list[Listing], key: str, columns: list[str] | None = None, height: int | None = None,
                   extra: dict[str, list] | None = None) -> list[Listing]:
    """Tabela com seleção de várias linhas. Devolve os imóveis selecionados."""
    df = listings_df(items)
    for name, values in (extra or {}).items():
        df[name] = values
    event = st.dataframe(
        df, key=key, on_select="rerun", selection_mode="multi-row", hide_index=True, use_container_width=True,
        height=height or min(720, 40 + 35 * max(len(df), 3)), column_order=columns or DEFAULT_COLUMNS, placeholder="—",
        column_config={
            "Lista": st.column_config.TextColumn("★", width="small", help="Etapa na Minha Lista"),
            "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f", width="small",
                                                     help="Oportunidade 0-100: desconto vs. mediana, qualidade, frescor e quedas de preço"),
            "vs. mediana": st.column_config.NumberColumn(format="%+.0f%%", width="small",
                                                         help="Preço/m² vs. mediana do bairro (negativo = mais barato)"),
            "Op.": st.column_config.TextColumn(width="small"), "Tipo": st.column_config.TextColumn(width="small"),
            "Título": st.column_config.TextColumn(width="large"),
            "Preço": st.column_config.NumberColumn(format="R$ %d", width="small"),
            "Preço/m²": st.column_config.NumberColumn(format="R$ %d", width="small"),
            "Área": st.column_config.NumberColumn(format="%d m²", width="small"),
            "Cond.": st.column_config.NumberColumn(format="R$ %d", width="small"),
            "Qualid.": st.column_config.ProgressColumn("Qualid.", min_value=0, max_value=1, format="%.2f", width="small"),
            "Visto em": st.column_config.DateColumn(format="DD/MM/YYYY", width="small"),
            "Link": st.column_config.LinkColumn("Link", display_text="Abrir ↗", width="small"),
        },
    )
    return [items[i] for i in event.selection.rows if i < len(items)]


def selection_actions(selected: list[Listing], key: str) -> None:
    """Ações sobre os imóveis selecionados: ficha, lista e comparador."""
    c1, c2, c3, c4 = st.columns([1.2, 1.4, 1.4, 4])
    n = len(selected)
    if c1.button("🔎 Ficha", key=f"{key}_ficha", disabled=n == 0, use_container_width=True,
                 help="Abre a ficha do primeiro imóvel selecionado"):
        ficha(selected[0].id)
    if c2.button(f"⭐ À lista ({n})" if n else "⭐ À lista", key=f"{key}_list", disabled=n == 0, use_container_width=True):
        for it in selected:
            if us.get_mark(db(), it.id) is None:
                us.set_mark(db(), it.id, "interested")
        st.toast(f"{n} imóvel(is) adicionado(s) à Minha Lista.")
        st.rerun()
    if c3.button(f"⚖️ Comparar ({n})" if n else "⚖️ Comparar", key=f"{key}_cmp", disabled=n == 0, use_container_width=True):
        add_to_compare([it.id for it in selected])
        st.toast("Adicionado ao comparador (máx. 4).")
    if not n:
        c4.caption("Selecione linhas na tabela (caixa à esquerda) para abrir a ficha, salvar na lista ou comparar.")


def add_to_compare(ids: list[int]) -> None:
    cur = list(ss.get("_compare", []))
    for i in ids:
        if i not in cur:
            cur.append(i)
    ss["_compare"] = cur[-4:]


# ------------------------------------------------------------------ ficha
def _price_history_chart(lst: Listing, snaps) -> None:
    pts = [(s.observed_at, (s.price if lst.operation == "sale" else s.rent_price)) for s in snaps]
    pts = [(d, p / 100) for d, p in pts if p]
    if len(pts) < 2:
        st.caption("Sem alterações de preço registradas desde a primeira vez que o anúncio foi visto.")
        return
    df = pd.DataFrame(pts, columns=["Data", "Preço (R$)"])
    fig = px.line(df, x="Data", y="Preço (R$)", markers=True)
    fig.update_traces(line_shape="hv")
    fig.update_layout(height=240, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, use_container_width=True)


@st.dialog("Ficha do imóvel", width="large")
def ficha(listing_id: int) -> None:
    session = db()
    lr = ListingRepository(session)
    lst = lr.get(listing_id)
    if lst is None:
        st.error("Imóvel não encontrado.")
        return
    src = load_meta()["source_map"].get(lst.source_id, "—")
    st.subheader(lst.title)
    st.caption(f"{(lst.property_type or '').capitalize()} · {'Venda' if lst.operation == 'sale' else 'Aluguel'} · "
               f"{lst.neighborhood if lst.neighborhood != 'Desconhecido' else 'Bairro desconhecido'}"
               f"{' · ' + lst.street if lst.street else ''} · Fonte: {src} · Status: {lst.status}")
    m = st.columns(5)
    m[0].metric("Preço", brl(lst.effective_price))
    m[1].metric("Preço/m²", brl(lst.price_per_m2), delta=None if lst.price_vs_median_pct is None else f"{lst.price_vs_median_pct:+.0f}% vs. mediana",
                delta_color="inverse")
    m[2].metric("Área", num(lst.area_useful_m2, " m²"))
    m[3].metric("Score", "—" if lst.opportunity_score is None else f"{lst.opportunity_score:.0f}/100")
    m[4].metric("Qualidade", f"{lst.quality_score:.2f}")
    d = st.columns(6)
    for col, (label, val) in zip(d, [("Quartos", lst.bedrooms), ("Suítes", lst.suites), ("Banheiros", lst.bathrooms),
                                     ("Vagas", lst.parking_spaces), ("Condomínio", brl(lst.condo_fee)), ("IPTU", brl(lst.property_tax))], strict=True):
        col.metric(label, "—" if val is None else val)
    st.link_button("Abrir anúncio original ↗", lst.canonical_url)

    tab_hist, tab_loc, tab_oth, tab_mark = st.tabs(["📈 Histórico de preço", "📍 Localização", "🔁 Outras fontes e semelhantes", "⭐ Minha lista"])
    with tab_hist:
        snaps = lr.snapshots(lst.id)
        _price_history_chart(lst, snaps)
        for s in reversed(snaps[-8:]):
            st.caption(f"{local_dt(s.observed_at)} — {s.change_summary or 'Observação'}")
        flags = flags_from_json(lst.quality_flags)
        if flags:
            st.markdown("**Alertas de qualidade**")
            for fl in flags:
                st.caption(f"• `{fl}`: {FLAG_HELP.get(fl, '')}")
        st.caption(f"Visto pela 1ª vez em {local_dt(lst.first_seen_at)} · última vez em {local_dt(lst.last_seen_at)}")
    with tab_loc:
        if lst.latitude is not None and lst.longitude is not None:
            st.map(pd.DataFrame({"lat": [lst.latitude], "lon": [lst.longitude]}), zoom=15, height=260)
        else:
            p = approx_point(lst.id, lst.neighborhood)
            if p:
                st.map(pd.DataFrame({"lat": [p[0]], "lon": [p[1]]}), zoom=13, height=260)
                st.caption("Localização aproximada (centro do bairro); a fonte não informou coordenadas.")
            else:
                st.info("Sem localização disponível.")
    with tab_oth:
        pairs = session.execute(select(DuplicateCandidate).where(
            (DuplicateCandidate.listing_a_id == lst.id) | (DuplicateCandidate.listing_b_id == lst.id))).scalars().all()
        other_ids = [p.listing_b_id if p.listing_a_id == lst.id else p.listing_a_id for p in pairs]
        others = [lr.get(i) for i in other_ids]
        st.markdown("**Mesmo imóvel em outras fontes**")
        if others:
            for o in [x for x in others if x]:
                diff = ((o.effective_price or 0) - (lst.effective_price or 0)) / (lst.effective_price or 1) * 100
                st.markdown(f"- [{load_meta()['source_map'].get(o.source_id, '—')}]({o.canonical_url}) — {brl(o.effective_price)} ({diff:+.1f}%)")
        else:
            st.caption("Nenhuma duplicata encontrada.")
        st.markdown("**Imóveis semelhantes** (mesmo bairro e tipo, área ±15%, mesmos quartos)")
        sim = lr.similar(lst)
        if sim:
            st.dataframe(pd.DataFrame([{
                "Título": s.title, "Preço": (s.effective_price or 0) / 100, "Preço/m²": (s.price_per_m2 or 0) / 100,
                "Área": s.area_useful_m2, "Link": s.canonical_url} for s in sim]), hide_index=True, use_container_width=True,
                column_config={"Preço": st.column_config.NumberColumn(format="R$ %d"),
                               "Preço/m²": st.column_config.NumberColumn(format="R$ %d"),
                               "Link": st.column_config.LinkColumn(display_text="Abrir ↗")})
        else:
            st.caption("Nenhum imóvel semelhante.")
    with tab_mark:
        mark = us.get_mark(session, lst.id)
        stages = list(STAGES)
        stage = st.selectbox("Etapa", stages, index=stages.index(mark.stage) if mark else 0, format_func=STAGES.get,
                             key=f"fs_{lst.id}")
        note = st.text_area("Nota", value=(mark.note if mark else "") or "", key=f"fn_{lst.id}")
        tags = st.text_input("Etiquetas (separadas por vírgula)", value=(mark.tags if mark else "") or "", key=f"ft_{lst.id}")
        a, b, c = st.columns(3)
        if a.button("💾 Salvar na lista", key=f"fsave_{lst.id}", type="primary", use_container_width=True):
            us.set_mark(session, lst.id, stage, note, tags)
            st.rerun()
        if b.button("🗑️ Remover da lista", key=f"frm_{lst.id}", disabled=mark is None, use_container_width=True):
            us.remove_mark(session, lst.id)
            st.rerun()
        if c.button("⚖️ Comparar", key=f"fcmp_{lst.id}", use_container_width=True):
            add_to_compare([lst.id])
            st.toast("Adicionado ao comparador.")
