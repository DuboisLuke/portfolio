"""Build simplified GeoJSON for the interactive Leaflet map.

Reads the tract shapefile and UTA GTFS already in data/raw plus the
published CSVs, writes data/tracts.geojson and data/routes.geojson.
"""
import os, zipfile
import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, mapping
import json

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, DATA = os.path.join(HERE, "data/raw"), os.path.join(HERE, "data")

def dump(gdf, path):
    feats = []
    for _, r in gdf.iterrows():
        props = {k: (None if pd.isna(v) else v) for k, v in r.drop("geometry").items()}
        feats.append({"type": "Feature", "properties": props,
                      "geometry": mapping(r.geometry)})
    with open(path, "w") as f:
        json.dump({"type": "FeatureCollection", "features": feats}, f)
    print(path, len(feats), os.path.getsize(path))

tracts = gpd.read_file(f"zip://{RAW}/tl_2024_49_tract.zip")
tracts = tracts[tracts.COUNTYFP == "035"][["GEOID", "NAMELSAD", "geometry"]]
idx = pd.read_csv(f"{DATA}/tract_index.csv", dtype={"geoid": str})
cols = ["geoid", "pop", "poverty", "medinc", "asthma_pct", "svi_overall",
        "suit_combined", "suit_scenario1", "suit_scenario2"]
t = tracts.merge(idx[cols], left_on="GEOID", right_on="geoid").drop(columns="geoid")
for c in cols[1:]:
    t[c] = t[c].round(3)
t.geometry = t.geometry.simplify(0.0004, preserve_topology=True)
dump(t, f"{DATA}/tracts.geojson")

rank = pd.read_csv(f"{DATA}/route_rankings.csv", dtype={"route_id": str, "route": str})
zf = zipfile.ZipFile(f"{RAW}/uta_gtfs.zip")
trips = pd.read_csv(zf.open("trips.txt"), dtype=str)
shapes = pd.read_csv(zf.open("shapes.txt"), dtype=str)
shapes["lat"] = shapes.shape_pt_lat.astype(float)
shapes["lon"] = shapes.shape_pt_lon.astype(float)
shapes["seq"] = shapes.shape_pt_sequence.astype(int)
shape_route = trips.drop_duplicates("shape_id").set_index("shape_id")["route_id"]
lines = {}
for sid, grp in shapes.sort_values("seq").groupby("shape_id"):
    rid = shape_route.get(sid)
    if rid in set(rank.route_id) and len(grp) >= 2:
        lines.setdefault(rid, []).append(LineString(zip(grp.lon, grp.lat)))
rows = []
for _, r in rank.iterrows():
    g = max(lines[r.route_id], key=lambda l: l.length)
    rows.append({"route": r.route, "name": r["name"].title(),
                 "combined": round(r.combined, 1), "scenario1": round(r.scenario1, 1),
                 "scenario2": round(r.scenario2, 1), "rank": int(r["rank"]),
                 "weekday_trips": int(r.weekday_trips),
                 "pop_served": int(round(r.pop_served)),
                 "poverty": round(r.poverty, 3), "asthma_pct": round(r.asthma_pct, 1),
                 "geometry": g.simplify(0.0008, preserve_topology=True)})
dump(gpd.GeoDataFrame(rows, crs=4326), f"{DATA}/routes.geojson")
