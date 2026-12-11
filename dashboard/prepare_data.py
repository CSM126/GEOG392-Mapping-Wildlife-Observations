from pathlib import Path
from datetime import datetime, timezone
import json
import requests
import pandas as pd
import geopandas as gpd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
CRS = 'EPSG:26914'  # NAD83 / UTM zone 14N, meters
TIGER = 'https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Current/MapServer'
GBIF = 'https://api.gbif.org/v1'
ROADS = 'https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_48041_roads.zip'

# Keep scientific names separate from the labels used in the dashboard.
SPECIES = {
    'Armadillo': ['Dasypus mexicanus', 'Dasypus novemcinctus'],
    'White-tailed deer': ['Odocoileus virginianus'],
    'Gray fox': ['Urocyon cinereoargenteus'],
    'Red fox': ['Vulpes vulpes'],
    'Virginia opossum': ['Didelphis virginiana'],
}
NAME_TO_LABEL = {name.lower(): label for label, names in SPECIES.items() for name in names}



def get_json(url, params):
    response = requests.get(url, params=params, timeout=120)
    response.raise_for_status()
    result = response.json()
    if 'error' in result:
        raise RuntimeError(result['error'])
    return result


def census_layer(layer, where='1=1', bounds=None):
    params = {'where': where, 'outFields': 'GEOID,NAME',
              'outSR': 4326, 'returnGeometry': 'true', 'f': 'geojson'}
    if bounds is not None:
        params.update({'geometry': ','.join(map(str, bounds)),
                       'geometryType': 'esriGeometryEnvelope', 'inSR': 4326,
                       'spatialRel': 'esriSpatialRelIntersects'})
    result = get_json(f'{TIGER}/{layer}/query', params)
    if result.get('exceededTransferLimit') or result.get('properties', {}).get('exceededTransferLimit'):
        raise RuntimeError('Census query exceeded its record limit.')
    if not result.get('features'):
        raise RuntimeError(f'No Census features returned for layer {layer}.')
    return gpd.GeoDataFrame.from_features(result['features'], crs='EPSG:4326')


def wildlife_records(bounds):
    # Query armadillos at genus level to capture the older and revised names.
    queries = [('Dasypus', 'GENUS')] + [(names[0], 'SPECIES') for label, names in SPECIES.items() if label != 'Armadillo']
    x1, y1, x2, y2 = bounds
    records = []
    taxon_keys = {}
    for name, rank in queries:
        match = get_json(f'{GBIF}/species/match', {'name': name, 'rank': rank})
        if match.get('rank') != rank or not match.get('usageKey') or match.get('matchType') != 'EXACT':
            raise RuntimeError(f'Could not match taxon {name}: {match}')
        taxon_keys[name] = match['usageKey']
        params = {'taxonKey': match['usageKey'], 'country': 'US',
                  'decimalLatitude': f'{y1},{y2}', 'decimalLongitude': f'{x1},{x2}',
                  'hasCoordinate': 'true', 'hasGeospatialIssue': 'false',
                  'occurrenceStatus': 'PRESENT', 'year': '2016,2026',
                  'basisOfRecord': 'HUMAN_OBSERVATION', 'limit': 300, 'offset': 0}
        n = 0
        while True:
            result = get_json(f'{GBIF}/occurrence/search', params)
            page = result['results']
            records.extend(page)
            n += len(page)
            if result.get('endOfRecords') or not page:
                break
            params['offset'] += len(page)
        print(f'{name}: {n} records before county clipping and cleaning')
    return records, taxon_keys


def clean_records(records, county):
    fields = ['key', 'species', 'scientificName', 'decimalLatitude',
              'decimalLongitude', 'eventDate', 'year', 'coordinateUncertaintyInMeters',
              'datasetKey', 'occurrenceID', 'license', 'references']
    df = pd.DataFrame(records).reindex(columns=fields)
    for col in ['decimalLatitude', 'decimalLongitude', 'coordinateUncertaintyInMeters']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    df = df.dropna(subset=['key', 'decimalLatitude', 'decimalLongitude'])
    df = df.drop_duplicates(subset='key')
    names = df['species'].fillna('').str.lower()
    df['animal'] = names.map(NAME_TO_LABEL)
    df = df.dropna(subset=['animal']).copy()
    # Remove known coarse coordinates (>100 m); keep missing uncertainty flagged.
    u = df['coordinateUncertaintyInMeters']
    df = df[u.isna() | u.between(0, 100)].copy()
    df['day'] = pd.to_datetime(df['eventDate'], errors='coerce', utc=True, format='mixed').dt.strftime('%Y-%m-%d')
    # Same location and calendar day are treated as one sighting, when date is known.
    dated = df[df['day'].notna()].drop_duplicates(subset=['animal', 'decimalLatitude', 'decimalLongitude', 'day'])
    df = pd.concat([dated, df[df['day'].isna()]], ignore_index=True)
    points = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.decimalLongitude, df.decimalLatitude), crs='EPSG:4326')
    return gpd.clip(points, county).reset_index(drop=True)


def analyze(points, roads, urban, zips):
    points = points.to_crs(CRS)
    roads = roads.to_crs(CRS)
    urban = urban.to_crs(CRS)
    zips = zips.to_crs(CRS)
    if points.empty or roads.empty or urban.empty:
        raise RuntimeError('No usable observations, roads or urban polygons. Check data before analysis.')
    # Nearest road distance; equal-distance ties are reduced to one row per observation.
    nearest = gpd.sjoin_nearest(points, roads[['geometry']], how='left', distance_col='road_m')
    points['road_m'] = nearest.groupby(level=0)['road_m'].min()
    # Explicit 100 m buffers around observations, as proposed in the slides.
    buffers = points[['geometry']].copy()
    buffers['geometry'] = buffers.buffer(100)
    hits = gpd.sjoin(buffers, roads[['geometry']], predicate='intersects', how='inner')
    points['near_road_100m'] = points.index.isin(hits.index)
    urban_nearest = gpd.sjoin_nearest(points, urban[['geometry']], how='left', distance_col='urban_m')
    points['urban_m'] = urban_nearest.groupby(level=0)['urban_m'].min()
    points['inside_urban'] = points['urban_m'].eq(0)
    joined = gpd.sjoin(points, zips[['GEOID', 'geometry']], how='left', predicate='intersects')
    points['zcta'] = joined.groupby(level=0)['GEOID'].first().reindex(points.index).fillna('Unassigned')
    zips['area_km2'] = zips.area / 1_000_000
    return points, zips


def zip_summary(points, zips):
    # Retain zero-count ZIP areas for each species, including species with no records.
    frames = []
    for animal in ['All species'] + list(SPECIES):
        selected = points if animal == 'All species' else points[points.animal == animal]
        summary = zips[['GEOID', 'area_km2']].copy()
        summary.insert(0, 'animal', animal)
        summary['observations'] = summary.GEOID.map(selected.zcta.value_counts()).fillna(0).astype(int)
        summary['density_km2'] = summary.observations / summary.area_km2
        frames.append(summary)
    return pd.concat(frames, ignore_index=True)


def species_summary(points, threshold=100):
    rows = []
    for animal in SPECIES:
        selected = points[points.animal == animal]
        count = len(selected)
        near = int((selected.road_m <= threshold).sum())
        inside = int(selected.inside_urban.sum())
        rows.append({'animal': animal, 'observations': count,
                     'near_road': near, 'near_road_percent': round(100 * near / count, 1) if count else None,
                     'inside_urban': inside, 'inside_urban_percent': round(100 * inside / count, 1) if count else None,
                     'median_road_m': selected.road_m.median() if count else None,
                     'median_urban_m': selected.urban_m.median() if count else None})
    return pd.DataFrame(rows)


def main():
    DATA.mkdir(exist_ok=True)
    print('Downloading county boundary...')
    county = census_layer(82, "GEOID='48041'")
    bounds = county.total_bounds
    print('Downloading urban areas and ZIP code areas...')
    # Retain nearby urban areas outside the county for distance calculations.
    expanded = [bounds[0] - .2, bounds[1] - .2, bounds[2] + .2, bounds[3] + .2]
    urban = census_layer(88, bounds=expanded)
    zips = gpd.clip(census_layer(2, bounds=bounds), county, keep_geom_type=True)
    zips = zips[~zips.is_empty].reset_index(drop=True)
    zips = zips[zips.to_crs(CRS).area > 0].copy()
    print('Downloading roads...')
    road_file = DATA / 'roads.zip'
    if not road_file.exists():
        response = requests.get(ROADS, timeout=120)
        response.raise_for_status()
        road_file.write_bytes(response.content)
    roads = gpd.read_file(f'zip://{road_file.as_posix()}').to_crs('EPSG:4326')
    # TIGER All Roads includes paths. Use primary, secondary and local roads only.
    roads = roads[roads['MTFCC'].isin(['S1100', 'S1200', 'S1400'])].reset_index(drop=True)
    print('Retrieving GBIF observations...')
    records, taxon_keys = wildlife_records(bounds)
    (DATA / 'gbif_raw.json').write_text(json.dumps(records, ensure_ascii=False), encoding='utf-8')
    points = clean_records(records, county)
    print(f'GBIF records retrieved: {len(records)}; after filtering: {len(points)}')
    points, zips = analyze(points, roads, urban, zips)
    for name, frame in [('county', county), ('roads', roads), ('urban', gpd.clip(urban, county)),
                        ('observations', points), ('zip_areas', zips)]:
        frame.to_crs('EPSG:4326').to_file(DATA / f'{name}.geojson', driver='GeoJSON')
    points.drop(columns='geometry').to_csv(DATA / 'observations.csv', index=False)
    zip_summary(points, zips).to_csv(DATA / 'zip_summary.csv', index=False)
    species_summary(points).to_csv(DATA / 'species_summary.csv', index=False)
    metadata = {'retrieved_utc': datetime.now(timezone.utc).isoformat(), 'gbif_taxon_keys': taxon_keys,
                'species': SPECIES, 'counts_by_species': {name: int((points.animal == name).sum()) for name in SPECIES},
                'raw_records': len(records), 'cleaned_records': len(points), 'roads_source': ROADS,
                'census_service': TIGER, 'gbif_api': GBIF, 'years': '2016–2026',
                'missing_uncertainty': int(points.coordinateUncertaintyInMeters.isna().sum())}
    (DATA / 'metadata.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    print(f'Finished. {len(points)} observations; {points.near_road_100m.sum()} within 100 m of roads.')
    print('Run: python -m streamlit run app.py')


if __name__ == '__main__':
    main()
