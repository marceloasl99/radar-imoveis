"""Radar Imobiliário SP — ponto de entrada do painel (menu superior)."""

import streamlit as st

st.set_page_config(page_title="Radar Imobiliário SP", page_icon="🏠", layout="wide", initial_sidebar_state="expanded")

from radar.dashboard import common
from radar.services import user_service as us

st.markdown(
    """
<style>
    .block-container { padding-top: 3.2rem !important; max-width: 100% !important; }
    button[kind="secondary"], button[kind="primary"] { min-height: 2rem; }
    div[data-testid="stMetricValue"] { font-size: 1.25rem; }
</style>
""",
    unsafe_allow_html=True,
)

common.refresh_db()
unread = us.unread_count(common.db())
alerts_title = f"Buscas e Alertas ({unread})" if unread else "Buscas e Alertas"

pages = [
    st.Page("views/explorar.py", title="Explorar", icon="🏠", url_path="explorar", default=True),
    st.Page("views/mapa.py", title="Mapa", icon="🗺️", url_path="mapa"),
    st.Page("views/minha_lista.py", title="Minha Lista", icon="⭐", url_path="minha-lista"),
    st.Page("views/buscas.py", title=alerts_title, icon="🔔", url_path="buscas-e-alertas"),
    st.Page("views/mercado.py", title="Mercado", icon="📊", url_path="mercado"),
    st.Page("views/comparar.py", title="Comparar", icon="⚖️", url_path="comparar"),
    st.Page("views/admin.py", title="Administração", icon="⚙️", url_path="administracao"),
]
st.navigation(pages, position="top").run()
