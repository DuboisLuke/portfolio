#!/usr/bin/env python3
"""Frequent transit access analysis for Vancouver, WA.

Computes quarter/half-mile walksheds (straight-line buffers around stops)
for C-TRAN frequent routes (15-minute-or-better midday headway: 050, 051,
060, 071) and for all routes, then estimates who lives in those walksheds
inside the City of Vancouver using ACS 2024 5-year block group data with
areal interpolation. Jobs from LEHD LODES8 (2022 WAC, block centroids).

Sources:
- C-TRAN GTFS: https://www.c-tran.com/images/Google/GoogleTransitUpload.zip
- Clark County GIS C-TRAN Routes service (route miles)
- Census TIGER 2024 block groups and places (Washington)
- ACS 2024 5-year via Census Reporter API (Census API now requires a key)
- LEHD LODES8 Washington WAC 2022 + crosswalk

Outputs: ../access-results.json and chart/map images in ../story-assets/
Downloads are cached in /tmp/freqstory-cache (override with FREQ_CACHE).
"""
import io, json, os, sys, urllib.request, zipfile
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from shapely.geometry import Point
from shapely.ops import unary_union

HERE = Path(__file__).resolve().parent
APP = HERE.parent
CACHE = Path(os.environ.get("FREQ_CACHE", "/tmp/freqstory-cache"))
CACHE.mkdir(parents=True, exist_ok=True)
UTM = "EPSG:32610"  # UTM 10N, meters
MILE = 1609.344
FREQUENT = ["050", "051", "060", "071"]
# Typical weekday service_ids, matching route-stats.json (compute_route_stats.py)
SERVICE_IDS = {"1-WKDY/31", "1-WKDY_merged_773798"}

FOREST, FOREST2, MOSS, STONE, CREAM, INK, ACCENT = (
    "#1e3a2f", "#2c5240", "#5a7a5e", "#e8e2d4", "#f7f4ec", "#22302a", "#c98a3d")
BLUE, GOLD, GRAY = "#3a86c8", "#c98a3d", "#9a8f7a"


def fetch(url, name):
    path = CACHE / name
    if not path.exists():
        print("downloading", url)
        urllib.request.urlretrieve(url, path)
    return path


def gtfs_stops_by_route():
    zpath = fetch("https://www.c-tran.com/images/Google/GoogleTransitUpload.zip", "gtfs.zip")
    z = zipfile.ZipFile(zpath)
    trips = pd.read_csv(z.open("trips.txt"), dtype=str)
    trips = trips[trips.service_id.isin(SERVICE_IDS)]
    stop_times = pd.read_csv(z.open("stop_times.txt"), dtype=str,
                             usecols=["trip_id", "stop_id"])
    stops = pd.read_csv(z.open("stops.txt"), dtype=str)
    merged = stop_times.merge(trips[["trip_id", "route_id"]], on="trip_id")
    served = merged.groupby("stop_id")["route_id"].apply(set)
    stops = stops.set_index("stop_id")
    rows = []
    for stop_id, routes in served.items():
        if stop_id not in stops.index:
            continue
        s = stops.loc[stop_id]
        rows.append({
            "stop_id": stop_id, "stop_name": s["stop_name"],
            "routes": sorted(routes),
            "frequent": bool(routes & set(FREQUENT)),
            "geometry": Point(float(s["stop_lon"]), float(s["stop_lat"])),
        })
    feed = pd.read_csv(z.open("feed_info.txt"), dtype=str).iloc[0]
    return gpd.GeoDataFrame(rows, crs="EPSG:4326"), feed


def route_miles():
    base = ("https://gis.clark.wa.gov/arcgisfed/rest/services/ClarkView_Public/"
            "CTranRoutes/MapServer/0/query?where=1%3D1&outFields=LineAbbr,Shape_Length"
            "&returnGeometry=false&f=json")
    with urllib.request.urlopen(base) as r:
        data = json.load(r)
    feats = [f["attributes"] for f in data["features"]]
    total = sum(f["Shape_Length"] for f in feats) / 5280
    freq = sum(f["Shape_Length"] for f in feats
               if str(f["LineAbbr"]).zfill(3) in FREQUENT) / 5280
    return {"total_route_miles": round(total, 1), "frequent_route_miles": round(freq, 1),
            "frequent_share_pct": round(100 * freq / total, 1),
            "features": len(feats)}


def census_geography():
    bg_zip = fetch("https://www2.census.gov/geo/tiger/TIGER2024/BG/tl_2024_53_bg.zip", "bg.zip")
    pl_zip = fetch("https://www2.census.gov/geo/tiger/TIGER2024/PLACE/tl_2024_53_place.zip", "place.zip")
    bg = gpd.read_file(f"zip://{bg_zip}")
    bg = bg[bg.COUNTYFP == "011"].copy()  # Clark County
    places = gpd.read_file(f"zip://{pl_zip}")
    city = places[(places.NAME == "Vancouver") & (places.STATEFP == "53")]
    assert len(city) == 1, city[["NAME", "GEOID"]]
    return bg, city.iloc[0].geometry, city.iloc[0]["GEOID"]


ACS_VARS = {  # Census Reporter column id -> meaning
    "B01003001": "population",
    "B25003001": "occupied_households",
    "B25003003": "renter_households",
    "C17002001": "poverty_universe",  # ratio of income to poverty level
    "C17002002": "poverty_under_050",
    "C17002003": "poverty_050_074",
    "C17002004": "poverty_075_099",
    "B25044001": "households_vehicle_universe",
    "B25044003": "owner_no_vehicle",
    "B25044010": "renter_no_vehicle",
}


def acs_block_groups(geoids):
    tables = "B01003,B25003,C17002,B25044"
    out = {}
    for i in range(0, len(geoids), 40):
        batch = geoids[i:i + 40]
        geo_ids = ",".join("15000US" + g for g in batch)
        url = (f"https://api.censusreporter.org/1.0/data/show/acs2024_5yr"
               f"?table_ids={tables}&geo_ids={geo_ids}")
        req = urllib.request.Request(url, headers={"User-Agent": "LukeDuboisPortfolioResearch/1.0"})
        with urllib.request.urlopen(req) as r:
            data = json.load(r)["data"]
        for geo, tbls in data.items():
            row = {}
            for tbl in tbls.values():
                for col, val in tbl["estimate"].items():
                    if col in ACS_VARS:
                        row[ACS_VARS[col]] = val
            out[geo.replace("15000US", "")] = row
    return pd.DataFrame.from_dict(out, orient="index")


def lodes_jobs(city_utm, buffers):
    wac = fetch("https://lehd.ces.census.gov/data/lodes/LODES8/wa/wac/wa_wac_S000_JT00_2022.csv.gz",
                "wa_wac_2022.csv.gz")
    xw = fetch("https://lehd.ces.census.gov/data/lodes/LODES8/wa/wa_xwalk.csv.gz",
               "wa_xwalk.csv.gz")
    jobs = pd.read_csv(wac, dtype={"w_geocode": str}, usecols=["w_geocode", "C000"])
    # Clark County blocks only (state 53, county 011)
    jobs = jobs[jobs.w_geocode.str.startswith("53011")]
    cross = pd.read_csv(xw, dtype={"tabblk2020": str},
                        usecols=["tabblk2020", "blklatdd", "blklondd"])
    cross = cross[cross.tabblk2020.str.startswith("53011")]
    m = jobs.merge(cross, left_on="w_geocode", right_on="tabblk2020", how="left")
    assert m.blklatdd.notna().all()
    pts = gpd.GeoDataFrame(m, geometry=gpd.points_from_xy(m.blklondd, m.blklatdd),
                           crs="EPSG:4326").to_crs(UTM)
    in_city = pts[pts.within(city_utm)]
    res = {"city_jobs_total": int(in_city.C000.sum()), "vintage": "LODES8 WAC 2022 (JT00, S000)"}
    for name, buf in buffers.items():
        res[name] = int(in_city[in_city.within(buf)].C000.sum())
    return res


def main():
    stops, feed = gtfs_stops_by_route()
    stops_utm = stops.to_crs(UTM)
    freq_stops = stops_utm[stops_utm.frequent]
    buffers = {}
    for label, subset in [("frequent", freq_stops), ("all", stops_utm)]:
        for dist, dname in [(0.25, "quarter"), (0.5, "half")]:
            buffers[f"{label}_{dname}"] = unary_union(
                subset.geometry.buffer(dist * MILE))

    bg, city_geom, city_geoid = census_geography()
    city_utm = gpd.GeoSeries([city_geom], crs=bg.crs).to_crs(UTM).iloc[0]
    bg_utm = bg.to_crs(UTM)
    bg_utm["bg_area"] = bg_utm.geometry.area
    # Block groups intersecting the city; areal interpolation by area share
    bg_utm["city_share"] = bg_utm.geometry.intersection(city_utm).area / bg_utm.bg_area
    bg_city = bg_utm[bg_utm.city_share > 0].copy()
    acs = acs_block_groups(sorted(bg_city.GEOID))
    bg_city = bg_city.join(acs, on="GEOID")
    assert bg_city.population.notna().all(), "ACS missing for some block groups"
    bg_city["below_poverty"] = (bg_city.poverty_under_050 + bg_city.poverty_050_074
                                + bg_city.poverty_075_099)
    bg_city["zero_vehicle_households"] = (bg_city.owner_no_vehicle
                                          + bg_city.renter_no_vehicle)
    measures = ["population", "occupied_households", "renter_households",
                "poverty_universe", "below_poverty",
                "households_vehicle_universe", "zero_vehicle_households"]

    def allocate(geom):
        share = bg_city.geometry.intersection(geom).area / bg_city.bg_area
        return {m: float((bg_city[m] * share).sum()) for m in measures}

    totals = allocate(city_utm)
    walks = {name: allocate(buf.intersection(city_utm))
             for name, buf in buffers.items()}

    def summarize(vals):
        return {
            "population": round(vals["population"]),
            "population_share_of_city_pct": round(100 * vals["population"] / totals["population"], 1),
            "renter_households": round(vals["renter_households"]),
            "renter_share_of_households_pct": round(
                100 * vals["renter_households"] / vals["occupied_households"], 1),
            "below_poverty": round(vals["below_poverty"]),
            "poverty_rate_pct": round(100 * vals["below_poverty"] / vals["poverty_universe"], 1),
            "zero_vehicle_households": round(vals["zero_vehicle_households"]),
            "zero_vehicle_share_pct": round(
                100 * vals["zero_vehicle_households"] / vals["households_vehicle_universe"], 1),
        }

    stats = json.loads((APP / "route-stats.json").read_text())
    routes = stats["routes"]
    total_trips = sum(r["weekdayTrips"] for r in routes.values())
    freq_trips = sum(routes[r]["weekdayTrips"] for r in FREQUENT)
    miles = route_miles()
    jobs = lodes_jobs(city_utm, buffers)

    results = {
        "geography": f"City of Vancouver, WA (TIGER 2024 place GEOID {city_geoid}); "
                     "block groups intersecting city limits, areal interpolation by area share",
        "acs_vintage": "ACS 2024 5-year (2020-2024), via Census Reporter",
        "gtfs_feed_version": str(feed["feed_version"]),
        "frequent_routes": FREQUENT,
        "stops_served_typical_weekday": int(len(stops_utm)),
        "frequent_stops": int(len(freq_stops)),
        "frequent_stops_share_pct": round(100 * len(freq_stops) / len(stops_utm), 1),
        "weekday_trips_total": total_trips,
        "weekday_trips_frequent": freq_trips,
        "frequent_trips_share_pct": round(100 * freq_trips / total_trips, 1),
        **miles,
        "city_totals_acs": summarize(totals),
        "walksheds": {k: summarize(v) for k, v in walks.items()},
        "jobs_lodes": jobs,
        "block_groups_intersecting_city": int(len(bg_city)),
    }
    # Outside frequent half-mile, for comparison
    outside = {m: totals[m] - walks["frequent_half"][m] for m in measures}
    results["outside_frequent_half"] = summarize(outside)
    for name, j in list(jobs.items()):
        if name.endswith(("quarter", "half")):
            results["walksheds"][name]["jobs"] = j
            results["walksheds"][name]["jobs_share_of_city_pct"] = round(
                100 * j / jobs["city_jobs_total"], 1)

    # Cross-checks
    for name, w in results["walksheds"].items():
        assert w["population"] <= results["city_totals_acs"]["population"], name
    assert results["walksheds"]["frequent_quarter"]["population"] <= \
        results["walksheds"]["frequent_half"]["population"] <= \
        results["walksheds"]["all_half"]["population"]

    (APP / "access-results.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))

    make_charts(results, bg_city, city_utm, buffers, stops_utm, freq_stops)
    return results


def make_charts(res, bg_city, city_utm, buffers, stops_utm, freq_stops):
    out = APP / "story-assets"
    out.mkdir(exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": GRAY,
                         "axes.labelcolor": INK, "text.color": INK,
                         "xtick.color": INK, "ytick.color": INK})

    # Chart 1: population reach
    labels = ["Frequent\nquarter mile", "Frequent\nhalf mile",
              "Any route\nquarter mile", "Any route\nhalf mile"]
    keys = ["frequent_quarter", "frequent_half", "all_quarter", "all_half"]
    pops = [res["walksheds"][k]["population"] for k in keys]
    shares = [res["walksheds"][k]["population_share_of_city_pct"] for k in keys]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    fig.patch.set_facecolor(CREAM); ax.set_facecolor(CREAM)
    colors = [FOREST2, MOSS, ACCENT, "#d9b380"]
    ax.bar(labels, pops, color=colors)
    for i, (p, s) in enumerate(zip(pops, shares)):
        ax.text(i, p * 1.02, f"{p:,}\n{s}% of city", ha="center", fontsize=10)
    ax.set_ylabel("Residents (ACS 2024 5-year, areal interpolation)")
    ax.set_title("Residents within a walk of frequent vs any bus service\nCity of Vancouver, Washington",
                 color=FOREST, fontsize=12, loc="left")
    ax.set_ylim(0, max(pops) * 1.22)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(out / "chart-population-reach.png", dpi=200,
                                    facecolor=CREAM); plt.close(fig)

    # Chart 2: who lives near frequent service vs outside
    groups = ["Renters\n(% of households)", "Below poverty\n(% of residents*)",
              "Zero-vehicle households\n(% of households)"]
    near = [res["walksheds"]["frequent_half"]["renter_share_of_households_pct"],
            res["walksheds"]["frequent_half"]["poverty_rate_pct"],
            res["walksheds"]["frequent_half"]["zero_vehicle_share_pct"]]
    far = [res["outside_frequent_half"]["renter_share_of_households_pct"],
           res["outside_frequent_half"]["poverty_rate_pct"],
           res["outside_frequent_half"]["zero_vehicle_share_pct"]]
    city = [res["city_totals_acs"]["renter_share_of_households_pct"],
            res["city_totals_acs"]["poverty_rate_pct"],
            res["city_totals_acs"]["zero_vehicle_share_pct"]]
    x = range(len(groups)); w = 0.26
    fig, ax = plt.subplots(figsize=(8, 4.2))
    fig.patch.set_facecolor(CREAM); ax.set_facecolor(CREAM)
    ax.bar([i - w for i in x], near, w, label="Within half mile of frequent service", color=FOREST2)
    ax.bar(list(x), far, w, label="Rest of Vancouver", color=GRAY)
    ax.bar([i + w for i in x], city, w, label="City overall", color=ACCENT)
    for bars in ax.containers:
        ax.bar_label(bars, fmt="%.1f%%", fontsize=9, padding=2)
    ax.set_xticks(list(x)); ax.set_xticklabels(groups, fontsize=10)
    ax.set_ylabel("Percent")
    ax.set_title("Who lives near frequent service?", color=FOREST, fontsize=12, loc="left")
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    ax.set_ylim(0, max(near + far + city) * 1.25)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(out / "chart-who-lives-near.png", dpi=200,
                                    facecolor=CREAM); plt.close(fig)

    # Map: block groups shaded by zero-vehicle share, frequent walkshed + stops
    bg = bg_city.copy()
    bg["zv_share"] = 100 * bg.zero_vehicle_households / bg.households_vehicle_universe
    bg_clip = bg.copy()
    bg_clip.geometry = bg_clip.geometry.intersection(city_utm)
    bg_clip = bg_clip[~bg_clip.geometry.is_empty]
    fig, ax = plt.subplots(figsize=(9, 7))
    fig.patch.set_facecolor(CREAM); ax.set_facecolor(CREAM)
    bg_clip.plot(column="zv_share", ax=ax, cmap="YlGn", linewidth=0.15,
                 edgecolor="white", legend=True, vmin=0, vmax=30,
                 legend_kwds={"label": "Zero-vehicle households (% of households)",
                              "shrink": 0.55})
    walk = gpd.GeoSeries([buffers["frequent_half"].intersection(city_utm)], crs=UTM)
    walk.plot(ax=ax, facecolor="none", edgecolor=ACCENT, linewidth=1.6)
    freq_stops[freq_stops.within(city_utm.buffer(0.6 * MILE))].plot(ax=ax, color=FOREST, markersize=4, linewidth=0)
    gpd.GeoSeries([city_utm], crs=UTM).boundary.plot(ax=ax, color=FOREST, linewidth=1.2)
    minx, miny, maxx, maxy = city_utm.bounds
    pad = 0.03 * (maxx - minx)
    ax.set_xlim(minx - pad, maxx + pad); ax.set_ylim(miny - pad, maxy + pad)
    ax.set_axis_off()
    ax.set_title("Frequent transit walksheds (half mile, gold outline) and\n"
                 "zero-vehicle households by block group, Vancouver, WA",
                 color=FOREST, fontsize=12, loc="left")
    fig.tight_layout(); fig.savefig(out / "map-frequent-walkshed.png", dpi=200,
                                    facecolor=CREAM); plt.close(fig)
    print("charts written to", out)


if __name__ == "__main__":
    main()
