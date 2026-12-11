GEOG 392 GIS Programming | Team Project

This project uses wildlife sightings from the Global Biodiversity Information
Facility (GBIF) to explore how reported observations in Brazos County, Texas,
relate to mapped roads and urban areas. The analysis measures distances to
the nearest mapped road, counts road segments within 100 meters of each
sighting, and identifies sightings in mapped urban areas. The records show
reported sightings and cannot be used to estimate vehicle collision rates.

## Project files

- `road_proximity.py` — ArcPy script for measuring road distances and counting
  road segments within 100 meters of wildlife sightings.
- `dashboard/prepare_data.py` — Downloads and prepares data for the dashboard.
- `dashboard/app.py` — Runs the interactive Brazos County Wildlife Explorer.
- `dashboard/requirements.txt` — Python packages required by the dashboard
  and its data preparation script.

## Requirements

**ArcGIS analysis:** Use ArcGIS Pro's Python environment, which includes
`arcpy`. The analysis scripts expect `Data/Brazos_Wildlife.gdb` with the
prepared sighting and reference layers. This geodatabase is kept separately
from the GitHub repository.

**Streamlit dashboard:** The dashboard workflow uses `geopandas`, `pandas`,
`shapely`, `pyogrio`, `requests`, `folium`, and `streamlit`. Install them
using `dashboard/requirements.txt`.

## Run the dashboard locally

From the repository root:

```bash
cd dashboard
python -m pip install -r requirements.txt
python prepare_data.py
python -m streamlit run app.py
```

The preparation script downloads the source data and creates the files the
app reads from `dashboard/data/`. The generated data is not included in this
repository. A fresh download may produce counts that differ from those in
the presentation.

You can also view the [live Brazos County Wildlife Explorer](https://brazoswildlife.streamlit.app/),
developed by Nathan Mungai.
