import streamlit as st

from radar.dashboard import common as c
from radar.models import Region, SavedSearch
from radar.services import user_service as us
from radar.services.alert_service import run_alerts
from radar.services.filters import active_filter_labels, filters_to_query

ss = st.session_state
st.markdown("### 🔔 Buscas salvas e alertas")
st.caption("Os alertas aparecem aqui dentro do app. São gerados ao fim de cada coleta, ou quando você clicar em “Verificar agora”.")

tab_n, tab_s, tab_r = st.tabs(["🔔 Notificações", "💾 Buscas salvas", "🗺️ Regiões salvas"])

with tab_n:
    a, b, _ = st.columns([1.4, 1.6, 4])
    if a.button("🔄 Verificar agora", use_container_width=True):
        res = run_alerts(c.db())
        st.toast(f"{res['searches']} alerta(s) de buscas e {res['marked']} de imóveis marcados.")
        st.rerun()
    if b.button("✅ Marcar todas como lidas", use_container_width=True):
        us.mark_all_read(c.db())
        st.rerun()
    notes = us.list_notifications(c.db(), limit=60)
    if not notes:
        st.info("Nenhuma notificação ainda. Salve uma busca no **Explorar** (💾) ou marque imóveis na sua lista.")
    icons = {"new_in_search": "🆕", "price_drop": "📉", "inactive": "⚠️"}
    for n in notes:
        unread = n.read_at is None
        with st.container(border=True):
            h, x1, x2, x3 = st.columns([6, 1.2, 1.2, 1.2])
            h.markdown(f"{'🔵 ' if unread else ''}{icons.get(n.kind, '•')} **{n.title}**  \n"
                       f"<small>{n.body or ''} · {c.local_dt(n.created_at)}</small>", unsafe_allow_html=True)
            if n.listing_id and x1.button("🔎 Ver", key=f"nv_{n.id}", use_container_width=True):
                us.mark_read(c.db(), n.id)
                c.ficha(n.listing_id)
            if n.saved_search_id:
                s = c.db().get(SavedSearch, n.saved_search_id)
                if s and x2.button("📂 Busca", key=f"ns_{n.id}", use_container_width=True):
                    us.mark_read(c.db(), n.id)
                    c.set_filters(us.search_filters(s))
                    us.touch_search_viewed(c.db(), s.id)
                    st.switch_page("views/explorar.py")
            if unread and x3.button("Lida", key=f"nr_{n.id}", use_container_width=True):
                us.mark_read(c.db(), n.id)
                st.rerun()

with tab_s:
    searches = us.list_searches(c.db())
    if not searches:
        st.info("Nenhuma busca salva. No **Explorar**, ajuste os filtros e clique em **💾 Salvar busca**.")
    meta = c.load_meta()
    names = {r.id: r.name for r in us.list_regions(c.db())}
    for s in searches:
        f = us.search_filters(s)
        region = c.db().get(Region, f["region_id"]) if f.get("region_id") else None
        q = filters_to_query(f, meta["name_to_id"], region.geojson if region else None)
        try:
            _, total = c.repo().search(**q, limit=1)
            _, novos = c.repo().search(**{**q, "new_since": s.last_viewed_at}, limit=1)
        except Exception:
            total = novos = 0
        with st.container(border=True):
            h, b1, b2, b3 = st.columns([5, 1.3, 1.6, 1.2])
            badge = f" 🆕 **{novos} novos** desde a última visita" if novos else ""
            h.markdown(f"**{s.name}** — {total} imóveis{badge}")
            h.caption(" · ".join(active_filter_labels(f, names).values()) or "Sem filtros")
            if b1.button("📂 Abrir", key=f"so_{s.id}", use_container_width=True):
                c.set_filters(f)
                us.touch_search_viewed(c.db(), s.id)
                st.switch_page("views/explorar.py")
            alert = b2.toggle("🔔 Alertas", value=s.alert_enabled, key=f"sa_{s.id}")
            if alert != s.alert_enabled:
                s.alert_enabled = alert
                c.db().commit()
            if b3.button("🗑️", key=f"sd_{s.id}", use_container_width=True, help="Excluir busca"):
                us.delete_search(c.db(), s.id)
                st.rerun()

with tab_r:
    regs = us.list_regions(c.db())
    if not regs:
        st.info("Nenhuma região salva. Desenhe uma área no **Mapa** e clique em **💾 Salvar região**.")
    for r in regs:
        with st.container(border=True):
            h, b1, b2 = st.columns([5, 1.8, 1.2])
            h.markdown(f"**{r.name}**  \n<small>criada em {c.local_dt(r.created_at)}</small>", unsafe_allow_html=True)
            if b1.button("📂 No Explorar", key=f"rx_{r.id}", use_container_width=True):
                c.set_filters({**c.get_filters(), "region_id": r.id})
                st.switch_page("views/explorar.py")
            if b2.button("🗑️", key=f"rd_{r.id}", use_container_width=True, help="Excluir região"):
                us.delete_region(c.db(), r.id)
                st.rerun()
