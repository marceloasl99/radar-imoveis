import html
import json

import folium
import streamlit as st
from folium.plugins import Draw
from streamlit_folium import st_folium

from radar.dashboard import common as c
from radar.domain.geo_regions import SP_CENTER, approx_point
from radar.services import user_service as us

ss = st.session_state
MAX_MARKERS = 2500

f = c.render_filters(show_region=False)
regions = us.list_regions(c.db())
region_by_id = {r.id: r for r in regions}

st.markdown("### 🗺️ Mapa — selecione imóveis por região")
st.caption("Use as ferramentas no canto esquerdo do mapa (retângulo, polígono ou círculo) para desenhar a área. "
           "Os imóveis dentro dela aparecem na tabela abaixo e respeitam os filtros da barra lateral.")

top1, top2, top3 = st.columns([2.4, 1.6, 1.2])
sel_id = top1.selectbox("Região salva", [None] + list(region_by_id), key="map_region_sel",
                        format_func=lambda x: "— desenhar nova área —" if x is None else region_by_id[x].name)
f["approx"] = top2.toggle("Incluir localização aproximada", value=f["approx"], key="map_approx",
                          help="Anúncios sem coordenadas exatas são posicionados no centro do bairro.")
if top3.button("🧹 Limpar desenho", use_container_width=True):
    ss["_drawn"] = []
    ss["_map_key"] = ss.get("_map_key", 0) + 1
    st.rerun()

drawn = ss.get("_drawn") or []
if drawn:
    region_geo = json.dumps({"type": "FeatureCollection", "features": drawn})
elif sel_id:
    region_geo = region_by_id[sel_id].geojson
else:
    region_geo = None

query = c.build_query({**f, "region_id": None}, region_geo)
query["has_coordinates"] = not f["approx"]
items, total = c.repo().search(**query, limit=MAX_MARKERS, offset=0)

# ------------------------------------------------------------------ mapa
base = folium.Map(location=SP_CENTER, zoom_start=11, tiles="OpenStreetMap", control_scale=True)
Draw(
    export=False,
    draw_options={"polyline": False, "marker": False, "circlemarker": False, "rectangle": True, "polygon": True, "circle": True},
    edit_options={"edit": True, "remove": True},
).add_to(base)

layer = folium.FeatureGroup(name="Imóveis")
if sel_id and not drawn:
    folium.GeoJson(json.loads(region_by_id[sel_id].geojson), style_function=lambda _: {"color": "#38bdf8", "weight": 2, "fillOpacity": 0.08}).add_to(layer)


def _color(score):
    if score is None:
        return "#94a3b8"
    return "#22c55e" if score >= 70 else "#eab308" if score >= 50 else "#f97316"


shown = 0
for it in items:
    exact = it.latitude is not None and it.longitude is not None
    pt = (it.latitude, it.longitude) if exact else approx_point(it.id, it.neighborhood)
    if not pt:
        continue
    popup = (f"<b>{html.escape(it.title or '')}</b><br>{c.brl(it.effective_price)}"
             f"{' · ' + c.brl(it.price_per_m2) + '/m²' if it.price_per_m2 else ''}"
             f"{' · ' + c.num(it.area_useful_m2, ' m²') if it.area_useful_m2 else ''}<br>"
             f"{html.escape(it.neighborhood or '')}{'' if exact else ' (aprox.)'}<br>"
             f"<a href='{html.escape(it.canonical_url or '', quote=True)}' target='_blank'>Abrir anúncio ↗</a>")
    folium.CircleMarker(
        location=pt, radius=5, color=_color(it.opportunity_score), weight=2 if exact else 1,
        fill=True, fill_opacity=0.85 if exact else 0.25, dash_array=None if exact else "3",
        tooltip=f"{c.brl(it.effective_price)} · {it.neighborhood}", popup=folium.Popup(popup, max_width=300),
    ).add_to(layer)
    shown += 1

out = st_folium(
    base, key=f"mapa_{ss.get('_map_key', 0)}", feature_group_to_add=layer, returned_objects=["all_drawings"],
    height=520, use_container_width=True,
)
new_drawn = (out or {}).get("all_drawings") or []
if new_drawn != drawn:
    ss["_drawn"] = new_drawn
    st.rerun()

st.caption(f"🟢 score ≥ 70 · 🟡 ≥ 50 · 🟠 abaixo · ⚪ sem score · círculos vazados = localização aproximada. "
           f"Mostrando {shown:,} de {total:,} imóveis no mapa.".replace(",", "."))

# ------------------------------------------------------------------ ações da região
st.markdown(f"#### Imóveis {'na área' if region_geo else 'nos filtros'}: {total:,}".replace(",", "."))
if drawn:
    a, b, d = st.columns([2.5, 1.3, 1.6])
    name = a.text_input("Nome para salvar esta região", key="region_name", placeholder="Ex.: Perto do metrô Vila Mariana",
                        label_visibility="collapsed")
    if b.button("💾 Salvar região", use_container_width=True):
        try:
            reg = us.save_region(c.db(), name, region_geo)
            ss.pop("map_region_sel", None)
            st.success(f"Região “{reg.name}” salva. Use-a no Explorar, nas buscas salvas e no Mercado.")
        except ValueError as e:
            st.error(str(e))
    if d.button("➡️ Ver no Explorar", use_container_width=True, help="Salva como “Região atual” e abre o Explorar com ela"):
        reg = us.save_region(c.db(), "Região atual (mapa)", region_geo)
        c.set_filters({**f, "region_id": reg.id})
        st.switch_page("views/explorar.py")
elif sel_id:
    a, b = st.columns([1.5, 4])
    if a.button("🗑️ Excluir região", use_container_width=True):
        us.delete_region(c.db(), sel_id)
        ss.pop("map_region_sel", None)
        st.rerun()
    if b.button("➡️ Ver no Explorar", use_container_width=False):
        c.set_filters({**f, "region_id": sel_id})
        st.switch_page("views/explorar.py")

if items:
    selected = c.listings_table(items[: c.PAGE_SIZE], key="tbl_mapa")
    c.selection_actions(selected, "mp")
    st.caption(f"Tabela com os {min(len(items), c.PAGE_SIZE)} primeiros por **{f['ord']}**. Para ver todos use ➡️ Ver no Explorar.")
elif region_geo:
    st.info("Nenhum imóvel dentro desta área com os filtros atuais. Tente ampliar a área ou ativar a localização aproximada.")
