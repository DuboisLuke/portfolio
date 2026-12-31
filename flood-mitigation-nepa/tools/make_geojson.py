"""Build simplified GeoJSON for the interactive Leaflet map.

Reads the TIGER tract shapefile in data/raw plus the published mart CSV,
writes data/tracts.geojson.
"""
import os, json
import geopandas as gpd
import pandas as pd
from shapely.geometry import mapping

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, DATA = os.path.join(HERE, "data/raw"), os.path.join(HERE, "data")

tracts = gpd.read_file(f"zip://{RAW}/tl_2024_42_tract.zip")
tracts = tracts[tracts.COUNTYFP.isin(["069", "079", "131"])][["GEOID", "geometry"]]
mart = pd.read_csv(f"{DATA}/mart_tract_priority.csv", dtype={"tract": str})
cols = ["tract", "county", "place", "priority_rank", "priority_score",
        "mitigation_archetype", "paid_claims", "payout", "payout_per_unit",
        "sfha_land_share", "distinct_loss_years", "population",
        "poverty_share", "renter_share"]
t = tracts.merge(mart[cols], left_on="GEOID", right_on="tract", how="left")
t = t.drop(columns="tract")
for c in ["priority_score", "payout", "payout_per_unit", "sfha_land_share",
          "poverty_share", "renter_share"]:
    t[c] = t[c].round(3)
t.geometry = t.geometry.simplify(0.0004, preserve_topology=True)
feats = []
for _, r in t.iterrows():
    props = {k: (None if pd.isna(v) else v) for k, v in r.drop("geometry").items()}
    feats.append({"type": "Feature", "properties": props,
                  "geometry": mapping(r.geometry)})
path = f"{DATA}/tracts.geojson"
with open(path, "w") as f:
    json.dump({"type": "FeatureCollection", "features": feats}, f)
print(path, len(feats), os.path.getsize(path))
