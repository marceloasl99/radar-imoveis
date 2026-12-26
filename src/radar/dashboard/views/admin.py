"""Administração: fontes, execuções ao vivo, qualidade, duplicatas, importação CSV/Excel e manutenção."""

import io

import pandas as pd
import streamlit as st
from sqlalchemy import desc, func, select
from sqlalchemy.orm import aliased

from radar.dashboard import common as c
from radar.db.repositories import ListingRepository, SourceRepository
from radar.models import CollectionRun, DuplicateCandidate, Listing, RunStatus, Source, SourceStatus
from radar.services.import_service import (
    IMPORT_SOURCE,
    get_or_create_source,
    guess_mapping,
    import_items,
    rows_to_items,
)

HEALTH_ICON = {"ok": "🟢", "low": "🟡", "empty": "⚪", "error": "🔴", "unknown": "⚫"}
STATUS_BADGE = {
    SourceStatus.APPROVED: "🟢 aprovada",
    SourceStatus.PENDING_REVIEW: "🟡 revisão pendente",
    SourceStatus.PAUSED: "⚪ pausada",
    SourceStatus.BLOCKED_BY_POLICY: "🔴 bloqueada",
    SourceStatus.BROKEN: "🔴 quebrada",
}

st.markdown("### ⚙️ Administração")

session = c.db()
source_repo = SourceRepository(session)
listing_repo = ListingRepository(session)

tab_src, tab_runs, tab_qual, tab_dup, tab_imp, tab_mnt = st.tabs([
    "🌐 Fontes", "▶️ Execuções e Saúde", "🩺 Qualidade", "🔁 Duplicatas", "📥 Importar CSV/Excel", "🛠️ Manutenção",
])

# ------------------------------------------------------------------ 1. Fontes
with tab_src:
    counts = dict(
        session.execute(
            select(Listing.source_id, func.count(Listing.id)).where(Listing.status == "active").group_by(Listing.source_id)
        ).all()
    )
    sources = source_repo.list_all()
    if sources:
        st.dataframe(
            pd.DataFrame([
                {
                    "ID": s.id,
                    "Nome": s.name,
                    "Domínio": s.domain,
                    "Conector": s.connector_type,
                    "Status": STATUS_BADGE.get(s.status, s.status.value),
                    "Saúde": f"{HEALTH_ICON.get(s.health, '⚫')} {s.health}",
                    "Ativos": counts.get(s.id, 0),
                    "Últ. rend.": s.last_yield,
                    "Vazias seg.": s.consecutive_empty_runs,
                    "Última coleta": c.local_dt(s.last_success_at),
                    "Último erro": (s.last_error_message or "")[:80],
                }
                for s in sources
            ]).sort_values(["Ativos", "Últ. rend."], ascending=False),
            use_container_width=True, hide_index=True,
        )

        st.markdown("#### Ações em fonte existente")
        src_by_id = {s.id: s for s in sources}
        a1, a2, a3, a4 = st.columns([3, 1.3, 1.3, 1.5])
        sel_id = a1.selectbox("Fonte", list(src_by_id), format_func=lambda i: f"#{i} · {src_by_id[i].name} ({src_by_id[i].status.value})", key="adm_src_sel")
        sel = src_by_id[sel_id]
        if a2.button("✅ Aprovar", use_container_width=True, disabled=sel.status == SourceStatus.APPROVED,
                     help="Aprova a fonte após revisão de termos de uso"):
            source_repo.update_status(sel.id, SourceStatus.APPROVED, "Aprovada via painel")
            c.load_meta.clear()
            st.toast(f"Fonte “{sel.name}” aprovada.")
            st.rerun()
        if a3.button("⏸️ Pausar", use_container_width=True, disabled=sel.status == SourceStatus.PAUSED):
            source_repo.update_status(sel.id, SourceStatus.PAUSED, "Pausada via painel")
            c.load_meta.clear()
            st.toast(f"Fonte “{sel.name}” pausada.")
            st.rerun()
        if a4.button("🚀 Coletar agora", use_container_width=True, disabled=sel.status != SourceStatus.APPROVED):
            c.start_cli("collect", "--source", str(sel.id))
            st.toast(f"Coleta de “{sel.name}” iniciada em segundo plano.")
    else:
        st.info("Nenhuma fonte cadastrada ainda.")

    with st.expander("➕ Cadastrar nova fonte (entra em revisão pendente)"), st.form("add_source_form", clear_on_submit=True):
        f1, f2, f3 = st.columns([2, 2, 1.2])
        name = f1.text_input("Nome", placeholder="Ex.: Imobiliária Exemplo")
        domain = f2.text_input("Domínio", placeholder="exemplo.com.br")
        ctype = f3.selectbox("Conector", ["http_html", "lopes", "chavesnamao", "browser", "fixture"])
        terms = st.text_input("URL dos termos de uso (opcional)")
        notes = st.text_area("Notas de conformidade (opcional)")
        if st.form_submit_button("Cadastrar fonte", type="primary"):
            if not name.strip() or not domain.strip():
                st.error("Informe nome e domínio.")
            elif source_repo.get_by_name(name.strip()):
                st.error("Já existe uma fonte com este nome.")
            else:
                source_repo.create(
                    name=name.strip(), domain=domain.strip().lower(), connector_type=ctype,
                    status=SourceStatus.PENDING_REVIEW, terms_url=terms.strip() or None,
                    permission_notes=notes.strip() or None,
                )
                c.load_meta.clear()
                st.success(f"Fonte “{name.strip()}” cadastrada como pendente de revisão.")
                st.rerun()

# ------------------------------------------------------------------ 2. Execuções (auto-refresh)
with tab_runs:
    @st.fragment(run_every=5)
    def _runs_panel():
        s = c.db()
        c.refresh_db()
        running = s.scalar(select(func.count(CollectionRun.id)).where(CollectionRun.status == RunStatus.RUNNING)) or 0
        if running:
            st.warning(f"⏳ {running} execução(ões) em andamento — atualizando automaticamente a cada 5s.")
        else:
            st.caption("Nenhuma coleta rodando agora. Atualização automática ativa.")
        runs = s.execute(
            select(CollectionRun, Source.name)
            .join(Source, Source.id == CollectionRun.source_id)
            .order_by(desc(CollectionRun.started_at))
            .limit(60)
        ).all()
        if not runs:
            st.info("Nenhuma execução registrada.")
            return
        st.dataframe(
            pd.DataFrame([
                {
                    "ID": r.id, "Fonte": sname, "Status": r.status.value,
                    "Início": c.local_dt(r.started_at, "%d/%m %H:%M:%S"),
                    "Duração (min)": round((r.finished_at - r.started_at).total_seconds() / 60, 1) if r.finished_at else None,
                    "Páginas": r.pages_visited, "Achados": r.items_found, "Novos": r.items_created,
                    "Atual.": r.items_updated, "Rejeit.": r.items_rejected, "Inat.": r.items_inactivated,
                    "HTTP err": r.http_errors, "Origem": r.triggered_by,
                    "Resumo": (r.error_message or r.summary or "")[:120],
                }
                for r, sname in runs
            ]),
            use_container_width=True, hide_index=True,
        )

    _runs_panel()

# ------------------------------------------------------------------ 3. Qualidade
with tab_qual:
    total_active = listing_repo.count_total("active")
    flags = listing_repo.quality_flag_counts()
    if not flags:
        st.info("Sem alertas de qualidade registrados.")
    else:
        st.dataframe(
            pd.DataFrame([
                {
                    "Alerta": k,
                    "Significado": c.FLAG_HELP.get(k, ""),
                    "Anúncios": v,
                    "% da base": round(100 * v / max(total_active, 1), 1),
                }
                for k, v in flags.items()
            ]),
            use_container_width=True, hide_index=True,
            column_config={"% da base": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f%%")},
        )

# ------------------------------------------------------------------ 4. Duplicatas
with tab_dup:
    st.caption("Pares do mesmo imóvel em fontes diferentes. Nada é fundido automaticamente.")
    A, B, SA, SB = aliased(Listing), aliased(Listing), aliased(Source), aliased(Source)
    min_score = st.slider("Confiança mínima", 0.7, 1.0, 0.8, 0.05, key="adm_dup_score")
    pairs = session.execute(
        select(DuplicateCandidate, A, B, SA.name, SB.name)
        .join(A, A.id == DuplicateCandidate.listing_a_id)
        .join(B, B.id == DuplicateCandidate.listing_b_id)
        .join(SA, SA.id == A.source_id)
        .join(SB, SB.id == B.source_id)
        .where(DuplicateCandidate.score >= min_score)
        .order_by(desc(DuplicateCandidate.score))
        .limit(500)
    ).all()
    if not pairs:
        st.info("Nenhum par encontrado. Use a aba **Manutenção** para procurar duplicatas.")
    else:
        st.dataframe(
            pd.DataFrame([
                {
                    "Conf.": d.score, "Motivo": d.reason, "Bairro": a.neighborhood, "Área": a.area_useful_m2,
                    "Qtos": a.bedrooms, "Fonte A": sa, "Preço A": (a.effective_price or 0) / 100,
                    "Link A": a.canonical_url, "Fonte B": sb, "Preço B": (b.effective_price or 0) / 100,
                    "Link B": b.canonical_url,
                    "Dif. %": round(((b.effective_price or 0) - (a.effective_price or 0)) / (a.effective_price or 1) * 100, 1),
                }
                for d, a, b, sa, sb in pairs
            ]),
            use_container_width=True, hide_index=True,
            column_config={
                "Link A": st.column_config.LinkColumn(display_text="abrir"),
                "Link B": st.column_config.LinkColumn(display_text="abrir"),
                "Preço A": st.column_config.NumberColumn(format="R$ %d"),
                "Preço B": st.column_config.NumberColumn(format="R$ %d"),
            },
        )

# ------------------------------------------------------------------ 5. Importar CSV/Excel
with tab_imp:
    st.caption("Importe uma planilha própria (CSV ou Excel). Os itens passam pela mesma normalização e validação da coleta.")
    upload = st.file_uploader("Arquivo CSV ou XLSX", type=["csv", "xlsx", "xls"], key="adm_imp_file")
    if upload is not None:
        raw = upload.getvalue()
        try:
            if upload.name.lower().endswith(".csv"):
                try:
                    df_up = pd.read_csv(io.BytesIO(raw))
                except Exception:
                    df_up = pd.read_csv(io.BytesIO(raw), sep=";")
            else:
                df_up = pd.read_excel(io.BytesIO(raw))
        except Exception as e:
            st.error(f"Não foi possível ler o arquivo: {e}")
            df_up = None

        if df_up is not None and not df_up.empty:
            st.caption(f"{len(df_up)} linha(s) lida(s). Confirme o mapeamento das colunas:")
            cols = list(df_up.columns)
            guessed = guess_mapping(cols)
            fields = [
                ("title", "Título"), ("price", "Preço"), ("area", "Área (m²)"), ("neighborhood", "Bairro"),
                ("bedrooms", "Quartos"), ("bathrooms", "Banheiros"), ("parking", "Vagas"), ("condo", "Condomínio"),
                ("type", "Tipo"), ("operation", "Operação"), ("url", "URL"), ("external_id", "Código"),
                ("lat", "Latitude"), ("lon", "Longitude"),
            ]
            mapping: dict[str, str | None] = {}
            grid = st.columns(4)
            for idx, (fkey, flabel) in enumerate(fields):
                options = [None] + cols
                default_val = guessed.get(fkey)
                mapping[fkey] = grid[idx % 4].selectbox(
                    flabel, options, index=options.index(default_val) if default_val in options else 0,
                    format_func=lambda x: "— ignorar —" if x is None else x, key=f"imp_map_{fkey}",
                )
            def_op = st.radio("Operação padrão (quando não mapeada)", ["sale", "rent"],
                              format_func=lambda x: "Venda" if x == "sale" else "Aluguel", horizontal=True, key="imp_def_op")
            src_imp = get_or_create_source(session, IMPORT_SOURCE, "Anúncios importados manualmente via CSV/Excel.")
            items, rejected = rows_to_items(df_up.to_dict(orient="records"), mapping, src_imp.id, def_op)
            st.info(f"Prévia: **{len(items)}** anúncio(s) válido(s), **{rejected}** rejeitado(s) pela validação.")
            if items:
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Título": it["title"], "Bairro": it["neighborhood"],
                            "Preço": (it["price"] or it["rent_price"] or 0) / 100,
                            "Área": it["area_useful_m2"], "Qualidade": it["quality_score"],
                        }
                        for it in items[:20]
                    ]),
                    use_container_width=True, hide_index=True,
                )
                if st.button(f"📥 Gravar {len(items)} anúncio(s) no banco", type="primary", key="imp_commit"):
                    created, updated = import_items(session, items)
                    c.load_meta.clear()
                    st.success(f"Importação concluída: {created} novo(s), {updated} atualizado(s).")

# ------------------------------------------------------------------ 6. Manutenção
with tab_mnt:
    st.caption("As rotinas rodam em segundo plano e não travam o painel.")
    m1, m2, m3, m4 = st.columns(4)
    if m1.button("🔄 Renormalizar base", use_container_width=True, help="Reaplica bairro, tipo, título e qualidade"):
        c.start_cli("maintain", "--renormalize")
        st.toast("Renormalização iniciada em segundo plano.")
    if m2.button("🔁 Procurar duplicatas", use_container_width=True, help="Cruza anúncios de fontes diferentes"):
        c.start_cli("maintain", "--dedup")
        st.toast("Busca de duplicatas iniciada em segundo plano.")
    if m3.button("📊 Recalcular score", use_container_width=True, help="Recalcula oportunidade e mediana por bairro"):
        c.start_cli("maintain", "--score")
        st.toast("Cálculo de score iniciado em segundo plano.")
    if m4.button("🚀 Coletar todas aprovadas", use_container_width=True):
        c.start_cli("collect", "--all", "--skip-empty", "3")
        st.toast("Coleta de todas as fontes aprovadas iniciada.")

    st.divider()
    st.markdown("#### Executar tudo (manutenção completa)")
    if st.button("🧰 Executar renormalização + duplicatas + score", use_container_width=False):
        c.start_cli("maintain", "--all")
        st.toast("Manutenção completa iniciada em segundo plano.")
