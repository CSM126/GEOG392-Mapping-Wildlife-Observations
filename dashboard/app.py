from pathlib import Path
from html import escape
import geopandas as gpd
import pandas as pd
import folium
from folium.plugins import HeatMap, Fullscreen
import streamlit as st
import streamlit.components.v1 as components
from prepare_data import SPECIES, species_summary, zip_summary

DATA = Path(__file__).resolve().parent / 'data'
NEAR = '#d97706'
FAR = '#16805a'
URBAN = '#607fa0'
BOUNDARY = '#354653'

st.set_page_config(page_title='Brazos County Wildlife Explorer', page_icon='🐾', layout='wide')
st.markdown('''
<style>
.block-container {padding-top: 2.8rem; max-width: 1400px;}
[data-testid="stSidebar"] {background: #edf2ec;}
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3, [data-testid="stSidebar"] p,
[data-testid="stSidebar"] label {color: #244439;}
.hero {background: linear-gradient(120deg,#183b32,#38654b); color: #fff;
  padding: 25px 30px; border-radius: 16px; margin-bottom: 18px;}
.hero h1 {color: #fff !important; font-size: clamp(1.7rem, 3vw, 2.7rem); margin: 5px 0 8px; padding: 0; line-height: 1.1;}
.hero .eyebrow {color: #cce2ce; font-weight: 650; font-size: .78rem; letter-spacing: .13em;}
.hero p {color: #e4efe6; font-size: .98rem; margin: 0;}
[data-testid="stMetric"] {border: 1px solid #82958955; border-radius: 12px;
  padding: 12px 15px; border-top: 3px solid #558465;}
[data-testid="stMetricValue"] {font-weight: 650;}
.legend-strip {display:flex; gap: 12px 22px; flex-wrap:wrap; align-items:center;
  font-size:.88rem; padding:10px 12px; border:1px solid #82958955;
  border-radius: 9px; margin: 6px 0 12px;}
.legend-strip span {display:inline-flex; align-items:center; gap:7px;}
.legend-strip i {display:inline-block; width:12px; height:12px; flex-shrink:0;}
</style>
<div class="hero"><div class="eyebrow">GEOG 392 &nbsp; / &nbsp; GIS PROGRAMMING</div>
<h1>🐾 Brazos County Wildlife Explorer</h1>
<p>Explore recorded wildlife sightings, road proximity and gaps in observation coverage.</p></div>
''', unsafe_allow_html=True)
st.caption('Brazos County, Texas | GBIF human observations, 2016–2026 | U.S. Census TIGER/Line and TIGERweb')


@st.cache_data
def load_data():
    return [gpd.read_file(DATA / f'{name}.geojson').to_crs('EPSG:4326') for name in
            ['county', 'roads', 'urban', 'observations', 'zip_areas']]


if not (DATA / 'observations.geojson').exists():
    st.error('The prepared data is missing. Keep app.py in the original project folder with the data folder.')
    st.stop()
county, roads, urban, observations, zips = load_data()
if 'animal' not in observations.columns:
    st.error('The data is missing the animal column. Check that the multispecies data folder is being used.')
    st.stop()
zips['GEOID'] = zips['GEOID'].astype(str)
observations['zcta'] = observations['zcta'].astype(str)

# Sidebar filters
st.sidebar.header('Explore the data')
st.sidebar.caption('Choose a species and area, then adjust the distance used to classify sightings near roads.')
animal = st.sidebar.selectbox('Species', ['All species'] + list(SPECIES))
zip_code = st.sidebar.selectbox('ZIP code area (ZCTA)', ['All Brazos County'] + sorted(zips.GEOID.unique().tolist()))
threshold = st.sidebar.select_slider('Near-road distance (meters)', options=[50, 100, 200, 250, 500], value=100)
map_view = st.sidebar.radio('Map display', ['Road proximity', 'Observation heatmap', 'ZIP coverage'], index=0)
st.sidebar.divider()
st.sidebar.caption('ZIP areas are Census ZCTAs clipped to Brazos County, not USPS delivery boundaries.')
st.sidebar.caption('Recorded sightings are not estimates of animal abundance or collision risk.')

selected = observations.copy()
if animal != 'All species':
    selected = selected[selected.animal == animal]
area = county
if zip_code != 'All Brazos County':
    selected = selected[selected.zcta == zip_code]
    area = zips[zips.GEOID == zip_code]
selected = selected.copy()
selected['near_road'] = selected.road_m <= threshold
count = len(selected)
near = int(selected.near_road.sum())
inside = int(selected.inside_urban.sum())
area_km = area.to_crs('EPSG:26914').area.sum() / 1_000_000
near_pct = 100 * near / count if count else 0

st.markdown(f'**Current selection:** {animal} · {zip_code if zip_code == "All Brazos County" else "ZCTA " + zip_code}')
c1, c2, c3, c4 = st.columns(4)
c1.metric('Recorded observations', f'{count:,}')
c2.metric(f'Within {threshold} m of road', f'{near:,}')
c3.metric('Inside urban areas', f'{inside:,}')
c4.metric('Observations / km²', f'{count / area_km:.2f}' if area_km else 'N/A')
if count:
    st.markdown(f'**{near_pct:.1f}%** of selected records are within {threshold} meters of a mapped road.')
else:
    st.info('No records match this selection. This does not establish wildlife absence.')

# The coverage layer summarizes the chosen species across the entire county.
coverage_points = observations if animal == 'All species' else observations[observations.animal == animal]
coverage = zip_summary(coverage_points, zips)
coverage = coverage[coverage.animal == animal].sort_values('density_km2')
coverage_map = zips[['GEOID', 'geometry']].merge(coverage[['GEOID', 'observations', 'density_km2']], on='GEOID', how='left')
coverage_map['density_km2'] = coverage_map.density_km2.round(3)


def coverage_color(density):
    if density <= 0:
        return '#d9dce1'
    if density < .25:
        return '#b7ddc2'
    if density < 1:
        return '#69ad84'
    return '#20674e'


st.subheader('Interactive observation map')
if map_view == 'Road proximity':
    st.markdown(f'''<div class="legend-strip"><b>Map legend</b>
    <span><i style="border-radius:50%;background:{NEAR}"></i> Within {threshold} m of road</span>
    <span><i style="border-radius:50%;background:{FAR}"></i> Farther than {threshold} m</span>
    <span><i style="background:{URBAN}55;border:1px solid {URBAN}"></i> Urban area</span>
    <span><i style="height:0;border-top:3px solid {BOUNDARY}"></i> Selected boundary</span></div>''', unsafe_allow_html=True)
elif map_view == 'Observation heatmap':
    st.markdown('''<div class="legend-strip"><b>Heatmap legend</b><span><i style="width:110px;background:linear-gradient(90deg,blue,cyan,lime,yellow,red)"></i> Lower to higher relative concentration</span></div>''', unsafe_allow_html=True)
else:
    st.markdown('''<div class="legend-strip"><b>Observations / km²</b><span><i style="background:#d9dce1"></i> 0</span><span><i style="background:#b7ddc2"></i> More than 0 to below 0.25</span><span><i style="background:#69ad84"></i> 0.25 to below 1</span><span><i style="background:#20674e"></i> 1 or more</span></div>''', unsafe_allow_html=True)
    st.caption('ZIP coverage is countywide for the selected species, even when a particular ZIP is selected.')

m = folium.Map(tiles='OpenStreetMap', control_scale=True)
x1, y1, x2, y2 = area.total_bounds
m.fit_bounds([[y1, x1], [y2, x2]])
folium.GeoJson(area[['geometry']], name='Selected boundary', style_function=lambda f: {'color': BOUNDARY, 'fillOpacity': 0, 'weight': 2.5}).add_to(m)
folium.GeoJson(gpd.clip(urban, area)[['geometry']], name='Urban areas', show=map_view != 'ZIP coverage', style_function=lambda f: {'color': URBAN, 'fillColor': URBAN, 'fillOpacity': .18, 'weight': 1}).add_to(m)
folium.GeoJson(gpd.clip(roads, area)[['geometry']], name='Road network', show=False, style_function=lambda f: {'color': '#727b85', 'weight': 1}).add_to(m)
folium.GeoJson(coverage_map, name='ZIP observation density', show=map_view == 'ZIP coverage',
               style_function=lambda f: {'fillColor': coverage_color(f['properties']['density_km2']), 'color': '#596b63', 'weight': 1, 'fillOpacity': .55},
               tooltip=folium.GeoJsonTooltip(fields=['GEOID', 'observations', 'density_km2'], aliases=['ZIP area:', 'Records:', 'Records/km²:'])).add_to(m)
point_layer = folium.FeatureGroup(name='Wildlife observations', show=map_view == 'Road proximity').add_to(m)
for _, row in selected.iterrows():
    color = NEAR if row.near_road else FAR
    popup = (f'<b>{escape(str(row.animal))}</b><br>GBIF record: {escape(str(row["key"]))}'
             f'<br>Year: {escape(str(row["year"]))}<br>Road distance: {row.road_m:.1f} m'
             f'<br>Urban distance: {row.urban_m:.1f} m')
    folium.CircleMarker([row.geometry.y, row.geometry.x], radius=4, color=color, weight=1,
                        fill=True, fill_color=color, fill_opacity=.85, popup=popup).add_to(point_layer)
if count:
    heat_layer = folium.FeatureGroup(name='Observation heatmap', show=map_view == 'Observation heatmap').add_to(m)
    HeatMap([[p.y, p.x] for p in selected.geometry], radius=16, gradient={0.2:'blue', 0.4:'cyan', 0.6:'lime', 0.8:'yellow', 1:'red'}).add_to(heat_layer)
Fullscreen(position='topleft').add_to(m)
folium.LayerControl(collapsed=True).add_to(m)
components.html(m.get_root().render(), height=580)
st.caption('Click a sighting for its details. Use the layers menu to toggle roads, urban areas and other map layers. The legend above follows the sidebar map display.')

st.subheader('Explore the findings')
road_tab, species_tab, coverage_tab = st.tabs(['Road & urban patterns', 'Species comparison', 'Observation gaps'])
with road_tab:
    if count:
        st.markdown(f'''<div style="display:flex;align-items:center;gap:22px;flex-wrap:wrap;padding:12px 16px;border:1px solid #82958955;border-radius:12px;margin-bottom:14px">
        <div style="width:112px;height:112px;border-radius:50%;background:conic-gradient({NEAR} 0% {near_pct:.5f}%, {FAR} {near_pct:.5f}% 100%);display:grid;place-items:center">
          <div style="width:82px;height:82px;border-radius:50%;background:#f8faf8;display:grid;place-items:center;color:#203d34;font-weight:bold;font-size:21px">{near_pct:.1f}%</div>
        </div><div><b>Road proximity breakdown</b><br><span style="color:{NEAR}">●</span> Within {threshold} m: {near:,}<br><span style="color:{FAR}">●</span> Farther away: {count-near:,}</div></div>''', unsafe_allow_html=True)
    a, b = st.columns(2)
    with a:
        st.markdown('**Road distance distribution**')
        bands = pd.cut(selected.road_m, [-1, 100, 250, 500, float('inf')], labels=['0–100 m', '>100–250 m', '>250–500 m', '>500 m'])
        dist = bands.value_counts(sort=False).rename('Observations').to_frame()
        dist.index = dist.index.astype(str)
        st.bar_chart(dist, color=NEAR)
        st.caption('Fixed distance bands allow comparison across different slider settings.')
    with b:
        st.markdown('**Urban versus non-urban**')
        urban_counts = pd.DataFrame({'Observations': [inside, count - inside]}, index=['Inside urban areas', 'Outside urban areas'])
        st.bar_chart(urban_counts, color=URBAN)
        if count:
            st.caption(f'{100 * inside / count:.1f}% of selected records are inside mapped urban areas.')
    st.download_button('Download filtered observations (CSV)', selected.drop(columns='geometry').to_csv(index=False), 'filtered_observations.csv', 'text/csv')
with species_tab:
    comparison_points = observations if zip_code == 'All Brazos County' else observations[observations.zcta == zip_code]
    comparison = species_summary(comparison_points, threshold)
    chart = comparison.set_index('animal')[['observations', 'near_road']].copy()
    chart['Farther from roads'] = chart.observations - chart.near_road
    chart = chart.rename(columns={'near_road': 'Near roads'})[['Near roads', 'Farther from roads']]
    st.markdown('**Recorded observations by species**')
    st.bar_chart(chart, color=[NEAR, FAR], stack=True, horizontal=True)
    st.caption(f'All five categories in the selected area. Near-road threshold: {threshold} m.')
    st.dataframe(comparison.rename(columns={'animal':'Species', 'observations':'Records', 'near_road':'Near roads', 'near_road_percent':'Near roads (%)', 'inside_urban':'Inside urban', 'inside_urban_percent':'Inside urban (%)', 'median_road_m':'Median road distance (m)', 'median_urban_m':'Median urban distance (m)'}), hide_index=True)
    st.download_button('Download species comparison', comparison.to_csv(index=False), 'species_summary.csv', 'text/csv')
with coverage_tab:
    st.markdown('**Observation coverage by ZIP area**')
    zero_count = int((coverage.observations == 0).sum())
    st.write(f'{zero_count} of {len(coverage)} ZIP areas have no recorded observations for this species selection.')
    st.bar_chart(coverage.set_index('GEOID')[['density_km2']].rename(columns={'density_km2':'Records/km²'}), color=FAR)
    st.dataframe(coverage[['GEOID', 'area_km2', 'observations', 'density_km2']].rename(columns={'GEOID':'ZIP area','area_km2':'Area (km²)','observations':'Records','density_km2':'Records/km²'}), hide_index=True)
    st.download_button('Download ZIP summary', coverage.to_csv(index=False), 'zip_summary.csv', 'text/csv')

with st.expander('Data sources and limitations'):
    st.markdown('''
- Wildlife records: [GBIF occurrence data](https://www.gbif.org/occurrence/search), human observations, 2016–2026.
- Roads and geographic boundaries: [U.S. Census TIGER/Line](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html) and TIGERweb.
- Distances use NAD83 / UTM zone 14N in meters; ZIP areas are clipped to Brazos County.
- Low counts may reflect reporting effort, accessibility or missing data rather than wildlife absence. Some coordinates have unknown accuracy.
- Proximity to roads does not establish collision risk. Road and urban boundary data represent different vintages.
''')
