"""Redo of the SLC bus air quality suitability analysis (2026 version).

Sources (all public, no keys):
1. UTA static GTFS, https://gtfsfeed.rideuta.com/GTFS.zip
   (route and departure data provided by permission of UTA).
2. ACS 2024 5-year table-based summary files (www2.census.gov), tract
   rows for Salt Lake County, UT (49035): B01003 population, B17001
   poverty, B19013 median household income, B25003 tenure, B25044
   vehicles available, B03002 race and Hispanic origin.
3. TIGER/Line 2024 Utah census tracts.

Method follows the Spring 2022 partner-weighted suitability model as
closely as current public data allow. Eight factors in the partners'
rank order (pollution point sources, health risks, housing type and
transportation, socioeconomic status, household composition and
disability, population density, traffic proximity, minority status and
language) are translated to weights 22/18/15/13/11/9/7/5. The original
report did not publish numeric weights, so these are a transparent
translation of the ranking, not recovered values. Layers: EPA FRS
AIR MAJOR sources as Gaussian kernel density (2.5 mile bandwidth, as in
2022), CDC PLACES current asthma by tract, CDC SVI 2022 theme ranks
(Utah file), ACS 2024 population density, and TIGER primary/secondary
road proximity (tract share within a half mile). Each layer is a county
percentile rank. Scenario 1 uses point sources and road proximity only,
renormalized. Scenario 2 uses asthma and the socioeconomic/health SVI
themes, renormalized. Combined uses all eight weights. Local routes are
buffered a half mile; tract population is allocated by land-area share
and route scores are population-weighted mean tract suitability.
"""
import csv
import io
import json
import os
import urllib.request
import zipfile

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from shapely.geometry import LineString

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
RAW = os.path.join(ROOT, "data", "raw")
ASSETS = os.path.join(ROOT, "story-assets")
COUNTY = "49035"
UA = {"User-Agent": "bus-air-quality portfolio project (Luke Dubois)"}
GTFS_URL = "https://gtfsfeed.rideuta.com/GTFS.zip"
ACS_TABLES = ["b01003", "b17001", "b19013", "b25003", "b25044", "b03002"]
WEIGHTS = {"point_sources": 22, "health_asthma": 18, "housing_transport": 15,
           "socioeconomic": 13, "household_disability": 11, "pop_density": 9,
           "traffic_proximity": 7, "minority_language": 5}
EXTRA = {
 "svi2022_utah.csv": "https://svi.cdc.gov/Documents/Data/2022/csv/states/Utah.csv",
 "frs_state_single_ut.zip": "https://ordsext.epa.gov/FLA/www3/state_files/state_single_ut.zip",
 "tl_2024_49035_roads.zip": "https://www2.census.gov/geo/tiger/TIGER2024/ROADS/tl_2024_49035_roads.zip",
 "places_asthma_slc.json": ("https://data.cdc.gov/resource/cwsq-ngmh.json?"
   "$limit=5000&stateabbr=UT&countyname=Salt%20Lake&measureid=CASTHMA&datavaluetypeid=CrdPrv"),
}


def stream(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300)


def pull():
    os.makedirs(RAW, exist_ok=True)
    gtfs = os.path.join(RAW, "uta_gtfs.zip")
    if not os.path.exists(gtfs):
        with stream(GTFS_URL) as r, open(gtfs, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
    print("GTFS bytes", os.path.getsize(gtfs))
    for t in ACS_TABLES:
        out = os.path.join(RAW, f"acs2024_{t}_tracts_slc.csv")
        if os.path.exists(out):
            continue
        url = ("https://www2.census.gov/programs-surveys/acs/summary_file/2024/"
               f"table-based-SF/data/5YRData/acsdt5y2024-{t}.dat")
        keep = 0
        with stream(url) as r, open(out, "w", newline="") as fo:
            text = io.TextIOWrapper(r, encoding="utf-8", errors="replace")
            writer = csv.writer(fo)
            writer.writerow(text.readline().strip().split("|"))
            for line in text:
                geo = line[:14]
                if geo.startswith("1400000US") and geo[9:14] == COUNTY:
                    writer.writerow(line.strip().split("|"))
                    keep += 1
        print(f"ACS {t}: {keep} tracts")
    tiger = os.path.join(RAW, "tl_2024_49_tract.zip")
    if not os.path.exists(tiger):
        with stream("https://www2.census.gov/geo/tiger/TIGER2024/TRACT/tl_2024_49_tract.zip") as r, open(tiger, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
    print("TIGER bytes", os.path.getsize(tiger))
    for name, url in EXTRA.items():
        out = os.path.join(RAW, name)
        if not os.path.exists(out):
            with stream(url) as r, open(out, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
        print(name, os.path.getsize(out))


def acs(table, cols):
    df = pd.read_csv(os.path.join(RAW, f"acs2024_{table}_tracts_slc.csv"), dtype={"GEO_ID": str})
    df["geoid"] = df["GEO_ID"].str[-11:]
    out = df[["geoid"]].copy()
    for name, col in cols.items():
        out[name] = pd.to_numeric(df[col], errors="coerce")
    return out


def tracts():
    g = gpd.read_file(os.path.join(RAW, "tl_2024_49_tract.zip"))
    g = g[g["COUNTYFP"] == "035"].copy()
    g["geoid"] = g["GEOID"]
    g = g.merge(acs("b01003", {"pop": "B01003_E001"}), on="geoid")
    g = g.merge(acs("b17001", {"pov_tot": "B17001_E001", "pov_below": "B17001_E002"}), on="geoid")
    g = g.merge(acs("b19013", {"medinc": "B19013_E001"}), on="geoid")
    g = g.merge(acs("b25003", {"ten_tot": "B25003_E001", "renter": "B25003_E003"}), on="geoid")
    g = g.merge(acs("b25044", {"veh_tot": "B25044_E001", "veh0_own": "B25044_E003",
                                "veh0_rent": "B25044_E010"}), on="geoid")
    g = g.merge(acs("b03002", {"race_tot": "B03002_E001", "white_nh": "B03002_E003"}), on="geoid")
    g["poverty"] = g.pov_below / g.pov_tot
    g["renter_share"] = g.renter / g.ten_tot
    g["zeroveh_share"] = (g.veh0_own + g.veh0_rent) / g.veh_tot
    g["minority_share"] = 1 - g.white_nh / g.race_tot
    g.loc[g.medinc <= 0, "medinc"] = np.nan
    parts = {
        "poverty": g.poverty.rank(pct=True),
        "low_income": (-g.medinc).rank(pct=True),
        "zero_vehicle": g.zeroveh_share.rank(pct=True),
        "renter": g.renter_share.rank(pct=True),
        "minority": g.minority_share.rank(pct=True),
    }
    g["index"] = pd.concat(parts.values(), axis=1).mean(axis=1, skipna=True) * 100
    g = g.to_crs(26912)
    # CDC SVI 2022 Utah tract themes (state percentile ranks, 0 to 1; -999 missing)
    svi = pd.read_csv(os.path.join(RAW, "svi2022_utah.csv"), dtype={"FIPS": str},
                      encoding="utf-8-sig", low_memory=False)
    svi = svi[svi.FIPS.str.startswith(COUNTY)][["FIPS", "RPL_THEME1", "RPL_THEME2",
                                                 "RPL_THEME3", "RPL_THEME4", "RPL_THEMES"]]
    svi.columns = ["geoid", "svi_socioeconomic", "svi_household", "svi_minority",
                   "svi_housing_transport", "svi_overall"]
    g = g.merge(svi, on="geoid", how="left")
    for c in svi.columns[1:]:
        g.loc[g[c] < 0, c] = np.nan
    # CDC PLACES current asthma, crude prevalence, tract
    places = pd.read_json(os.path.join(RAW, "places_asthma_slc.json"), dtype={"locationid": str})
    places = places[["locationid", "data_value"]].rename(
        columns={"locationid": "geoid", "data_value": "asthma_pct"})
    g = g.merge(places, on="geoid", how="left")
    # EPA FRS major air sources, Gaussian KDE at tract centroids, 2.5 mi bandwidth
    zf = zipfile.ZipFile(os.path.join(RAW, "frs_state_single_ut.zip"))
    frs = pd.read_csv(zf.open("STATE_SINGLE_UT.CSV"), dtype=str, low_memory=False,
                      usecols=["PRIMARY_NAME", "FIPS_CODE", "INTEREST_TYPES",
                               "LATITUDE83", "LONGITUDE83"])
    major = frs[frs.INTEREST_TYPES.fillna("").str.contains(r"(^|, )AIR MAJOR(,|$)", regex=True)].copy()
    major["lat"] = pd.to_numeric(major.LATITUDE83, errors="coerce")
    major["lon"] = pd.to_numeric(major.LONGITUDE83, errors="coerce")
    major = major.dropna(subset=["lat", "lon"])
    pts = gpd.GeoDataFrame(major, geometry=gpd.points_from_xy(major.lon, major.lat),
                           crs=4326).to_crs(26912)
    county_buf = g.dissolve().geometry.iloc[0].buffer(16000)
    pts = pts[pts.geometry.within(county_buf)]
    g.attrs["frs_major_near"] = int(len(pts))
    g.attrs["frs_major_county"] = int((major.FIPS_CODE == COUNTY).sum())
    cent = np.column_stack([g.geometry.centroid.x, g.geometry.centroid.y])
    src = np.column_stack([pts.geometry.x, pts.geometry.y])
    bw = 4023.0  # 2.5 miles, the 2022 kernel radius
    kde = np.zeros(len(g))
    for i in range(0, len(g), 64):
        d2 = ((cent[i:i+64, None, :] - src[None, :, :]) ** 2).sum(axis=2)
        kde[i:i+64] = np.exp(-d2 / (2 * bw ** 2)).sum(axis=1)
    g["frs_kde"] = kde
    # Major roads: TIGER primary (S1100) and secondary (S1200), tract share within half mile
    roads = gpd.read_file(os.path.join(RAW, "tl_2024_49035_roads.zip"))
    roads = roads[roads.MTFCC.isin(["S1100", "S1200"])].to_crs(26912)
    g.attrs["major_road_km"] = float(roads.geometry.length.sum() / 1000)
    road_buf = roads.geometry.union_all().buffer(804.672)
    g["road_halfmi_share"] = (g.geometry.intersection(road_buf).area / g.geometry.area).clip(0, 1)
    g["pop_density"] = g["pop"] / (g.geometry.area / 1e6)
    layers = {
        "point_sources": g.frs_kde.rank(pct=True),
        "health_asthma": g.asthma_pct.rank(pct=True),
        "housing_transport": g.svi_housing_transport.rank(pct=True),
        "socioeconomic": g.svi_socioeconomic.rank(pct=True),
        "household_disability": g.svi_household.rank(pct=True),
        "pop_density": g.pop_density.rank(pct=True),
        "traffic_proximity": g.road_halfmi_share.rank(pct=True),
        "minority_language": g.svi_minority.rank(pct=True),
    }
    for k, v in layers.items():
        g[f"pct_{k}"] = v * 100
    def blend(keys):
        w = np.array([WEIGHTS[k] for k in keys], dtype=float)
        m = np.column_stack([layers[k].fillna(0.5) for k in keys])
        return (m * w).sum(axis=1) / w.sum() * 100
    g["suit_combined"] = blend(list(WEIGHTS))
    g["suit_scenario1"] = blend(["point_sources", "traffic_proximity"])
    g["suit_scenario2"] = blend(["health_asthma", "housing_transport", "socioeconomic",
                                 "household_disability", "minority_language"])
    return g


def routes(tract_gdf):
    zf = zipfile.ZipFile(os.path.join(RAW, "uta_gtfs.zip"))
    def read(name):
        return pd.read_csv(zf.open(name), dtype=str)
    feed = read("feed_info.txt").iloc[0].to_dict()
    rts = read("routes.txt")
    trips = read("trips.txt")
    shapes = read("shapes.txt")
    cal = read("calendar.txt")
    bus = rts[rts.route_type == "3"].copy()
    # regular Wednesday service: service_ids active Wed, in window
    wed = cal[(cal.wednesday == "1")]
    wed_ids = set(wed.service_id)
    weekday_trips = (trips[trips.service_id.isin(wed_ids)]
                     .groupby("route_id").size().rename("weekday_trips"))
    shape_route = trips.drop_duplicates("shape_id").set_index("shape_id")["route_id"]
    shapes["shape_pt_lat"] = shapes.shape_pt_lat.astype(float)
    shapes["shape_pt_lon"] = shapes.shape_pt_lon.astype(float)
    shapes["shape_pt_sequence"] = shapes.shape_pt_sequence.astype(int)
    lines = {}
    for sid, grp in shapes.sort_values("shape_pt_sequence").groupby("shape_id"):
        rid = shape_route.get(sid)
        if rid is None or len(grp) < 2:
            continue
        line = LineString(zip(grp.shape_pt_lon, grp.shape_pt_lat))
        lines.setdefault(rid, []).append(line)
    county = tract_gdf.dissolve()
    rows, geoms = [], {}
    tract_gdf = tract_gdf.copy()
    tract_gdf["tract_area"] = tract_gdf.geometry.area
    sindex = tract_gdf.sindex
    for _, r in bus.iterrows():
        rid = r.route_id
        if rid not in lines:
            continue
        g = gpd.GeoSeries(lines[rid], crs=4326).to_crs(26912)
        merged = g.union_all()
        if not merged.intersects(county.geometry.iloc[0]):
            continue
        in_county_share = merged.intersection(county.geometry.iloc[0]).length / merged.length
        if in_county_share < 0.5 or "FLEX" in str(r.route_long_name).upper() or "CANYON" in str(r.route_long_name).upper() or any(k in str(r.route_long_name).upper() for k in ["EXPRESS", "FAST BUS", "INTERCITY"]):
            continue
        buf = merged.buffer(804.672).intersection(county.geometry.iloc[0])
        cand = tract_gdf.iloc[list(sindex.query(buf, predicate="intersects"))]
        inter = cand.geometry.intersection(buf)
        share = (inter.area / cand.tract_area).clip(0, 1)
        alloc_pop = cand["pop"] * share
        if alloc_pop.sum() <= 0:
            continue
        def wmean(s):
            m = s.notna() & (alloc_pop > 0)
            return float(np.average(s[m], weights=alloc_pop[m]))
        rows.append({
            "route_id": rid,
            "route": str(r.route_short_name),
            "name": str(r.route_long_name),
            "weekday_trips": int(weekday_trips.get(rid, 0)),
            "pop_served": float(alloc_pop.sum()),
            "score": wmean(cand["index"]),
            "poverty": wmean(cand["poverty"]),
            "medinc": wmean(cand["medinc"].fillna(cand["medinc"].median())),
            "zeroveh_share": wmean(cand["zeroveh_share"]),
            "renter_share": wmean(cand["renter_share"]),
            "minority_share": wmean(cand["minority_share"]),
            "disadv_pop": float((alloc_pop * cand["index"].fillna(50) / 100).sum()),
            "scenario1": wmean(cand["suit_scenario1"]),
            "scenario2": wmean(cand["suit_scenario2"]),
            "combined": wmean(cand["suit_combined"]),
            "asthma_pct": wmean(cand["asthma_pct"]),
            "svi_overall": wmean(cand["svi_overall"]),
            "length_km": float(merged.length / 1000),
            "in_county_share": float(in_county_share),
        })
        geoms[rid] = merged
    df = pd.DataFrame(rows)
    df["disadv_pct"] = df.disadv_pop.rank(pct=True) * 100
    df["priority"] = df.combined
    for col in ["scenario1", "scenario2", "combined"]:
        df[f"rank_{col}"] = df[col].rank(ascending=False, method="min").astype(int)
    df = df.sort_values("combined", ascending=False).reset_index(drop=True)
    df["rank"] = df.index + 1
    return df, geoms, feed


def assets(tract_gdf, df, geoms):
    os.makedirs(ASSETS, exist_ok=True)
    top = df.head(10)
    fig, ax = plt.subplots(figsize=(8, 7))
    tract_gdf.plot(column="suit_combined", ax=ax, cmap="YlOrRd", linewidth=0,
                   legend=True, legend_kwds={"label": "Combined suitability (0 to 100)", "shrink": 0.7})
    for _, r in top.iterrows():
        gpd.GeoSeries([geoms[r.route_id]], crs=26912).plot(ax=ax, color="#123524", linewidth=1.6)
        c = geoms[r.route_id].centroid
        ax.annotate(r.route, (c.x, c.y), fontsize=8, color="#123524", weight="bold",
                    bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.75))
    ax.set_xlim(408000, 452000); ax.set_ylim(4480000, 4532000)
    ax.set_axis_off()
    ax.set_title("Combined suitability by census tract, top 10 routes in green", fontsize=11)
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, "map-priority-routes.png"), dpi=200)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 5))
    t = top.iloc[::-1]
    y = np.arange(len(t))
    ax.barh(y - 0.25, t.scenario1, height=0.25, color="#b5651d", label="Scenario 1: point sources and roads")
    ax.barh(y, t.scenario2, height=0.25, color="#2e6b4f", label="Scenario 2: asthma and socioeconomic")
    ax.barh(y + 0.25, t.combined, height=0.25, color="#123524", label="Combined")
    ax.set_yticks(y, t.route + " " + t.name.str.slice(0, 30))
    ax.legend(fontsize=8, loc="lower right")
    ax.set_xlabel("Suitability score (0 to 100)")
    ax.set_title("Top 10 combined routes, by scenario", fontsize=11)
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, "chart-top-routes.png"), dpi=200)
    plt.close(fig)


def main():
    pull()
    tg = tracts()
    df, geoms, feed = routes(tg)
    assets(tg, df, geoms)
    df.round(3).to_csv(os.path.join(ROOT, "data", "route_rankings.csv"), index=False)
    tg.drop(columns="geometry").round(3).to_csv(
        os.path.join(ROOT, "data", "tract_index.csv"), index=False)
    results = {
        "feed_version": feed.get("feed_version"),
        "feed_start": feed.get("feed_start_date"),
        "feed_end": feed.get("feed_end_date"),
        "tracts": int(len(tg)),
        "county_pop_acs2024": float(tg["pop"].sum()),
        "bus_routes_scored": int(len(df)),
        "weights": WEIGHTS,
        "frs_major_air_sources_county": tg.attrs.get("frs_major_county"),
        "frs_major_air_sources_near_county": tg.attrs.get("frs_major_near"),
        "major_road_km": tg.attrs.get("major_road_km"),
        "scenario1_top10": df.sort_values("scenario1", ascending=False).head(10).round(2).to_dict("records"),
        "scenario2_top10": df.sort_values("scenario2", ascending=False).head(10).round(2).to_dict("records"),
        "routes_217_35_519": df[df.route.isin(["217", "35", "519"])].round(2).to_dict("records"),
        "top10": df.head(10).round(2).to_dict("records"),
        "bottom5": df.tail(5).round(2).to_dict("records"),
        "county_medians": {
            "poverty": float(tg.poverty.median()),
            "medinc": float(tg.medinc.median()),
            "zeroveh_share": float(tg.zeroveh_share.median()),
            "renter_share": float(tg.renter_share.median()),
            "minority_share": float(tg.minority_share.median()),
        },
    }
    with open(os.path.join(ROOT, "results.json"), "w") as f:
        json.dump(results, f, indent=2)
    print(df.head(15)[["rank", "route", "name", "combined", "scenario1", "scenario2", "pop_served",
                       "disadv_pop", "weekday_trips", "poverty", "medinc"]].to_string())
    print("tracts", len(tg), "routes", len(df), "feed", feed)


if __name__ == "__main__":
    main()
