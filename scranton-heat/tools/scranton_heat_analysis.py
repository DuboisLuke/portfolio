#!/usr/bin/env python3
"""
Where heat, canopy, and rent collide in Scranton, PA.

Personal portfolio project by Luke Dubois. Public data only:
- Landsat Collection 2 Level-2 surface temperature (ST_B10) and surface
  reflectance, summer scenes 2022-2025, via Microsoft Planetary Computer STAC.
- NLCD 2023 Tree Canopy Cover (USGS/USDA Forest Service), read as a public
  cloud-optimized GeoTIFF mirror because MRLC direct services were unreachable
  from the build network; values cross-checked against Landsat NDVI.
- ACS 2024 5-year block groups via Census Reporter; TIGER 2024 geography.

Method summary: median composite of clear summer Landsat LST scenes, zonal
means by census block group clipped to Scranton city limits, ACS counts
allocated to the city portion of each block group by areal interpolation.
Outputs: ../heat-results.json and charts/maps in ../story-assets/.
Run with a Python that has geopandas, rasterio, matplotlib, numpy, pandas.
Downloads cache in /tmp/scranton-cache.
"""
import json, math, os, subprocess, urllib.parse, zipfile
os.environ.setdefault("GDAL_HTTP_UNSAFESSL", "YES")  # build-network proxy MITM cert
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.windows import from_bounds
from rasterio.warp import transform_bounds, reproject, Resampling
from rasterio.transform import from_origin
from rasterio.features import rasterize
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(ROOT, "story-assets")
CACHE = "/tmp/scranton-cache"
os.makedirs(ASSETS, exist_ok=True); os.makedirs(CACHE, exist_ok=True)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
FOREST, MOSS, ACCENT, CREAM = "#1e3a2f", "#5a7a5e", "#c98a3d", "#f7f4ec"
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": "#999",
                     "figure.facecolor": CREAM, "axes.facecolor": CREAM,
                     "savefig.facecolor": CREAM})

def curl(url, binary=False, data=None):
    cmd = ["curl", "-s", "-m", "120", "-A", UA]
    if data is not None:
        cmd += ["-X", "POST", "-H", "Content-Type: application/json", "-d", json.dumps(data)]
    cmd.append(url)
    out = subprocess.check_output(cmd)
    return out if binary else out.decode()

def cached_download(url, name):
    path = os.path.join(CACHE, name)
    if not os.path.exists(path) or os.path.getsize(path) < 1000:
        open(path, "wb").write(curl(url, binary=True))
    return path

# ---------------------------------------------------------------- geography
place_zip = cached_download(
    "https://www2.census.gov/geo/tiger/TIGER2024/PLACE/tl_2024_42_place.zip", "tl_2024_42_place.zip")
bg_zip = cached_download(
    "https://www2.census.gov/geo/tiger/TIGER2024/BG/tl_2024_42_bg.zip", "tl_2024_42_bg.zip")
places = gpd.read_file("zip://" + place_zip)
city = places[places.GEOID == "4269000"].copy()          # Scranton, PA
assert len(city) == 1, "Scranton place not found"
bgs_all = gpd.read_file("zip://" + bg_zip)
bgs_all = bgs_all[bgs_all.COUNTYFP == "069"].copy()      # Lackawanna County
city_ll = city.to_crs(4326)
bgs = bgs_all[bgs_all.intersects(city_ll.geometry.iloc[0])].copy()
print(f"city {city.NAME.iloc[0]}; block groups intersecting: {len(bgs)}")
minx, miny, maxx, maxy = city_ll.total_bounds
pad = 0.02
BBOX = (minx - pad, miny - pad, maxx + pad, maxy + pad)

# common analysis grid: UTM 18N, 30 m
city_utm = city.to_crs(32618)
gx0, gy0, gx1, gy1 = city_utm.total_bounds
gx0, gy0 = math.floor((gx0-600)/30)*30, math.floor((gy0-600)/30)*30
gx1, gy1 = math.ceil((gx1+600)/30)*30, math.ceil((gy1+600)/30)*30
W, H = int((gx1-gx0)/30), int((gy1-gy0)/30)
GRID_T = from_origin(gx0, gy1, 30, 30)
print("grid", W, H)

def read_window_to_grid(url):
    """Read bbox window of a COG and reproject onto the analysis grid."""
    with rasterio.open(url) as src:
        b = transform_bounds("EPSG:4326", src.crs, *BBOX)
        win = from_bounds(*b, src.transform)
        arr = src.read(1, window=win)
        wt = src.window_transform(win)
        crs = src.crs
    dst = np.full((H, W), np.nan, dtype="float32")
    reproject(source=arr.astype("float32"), destination=dst,
              src_transform=wt, src_crs=crs, dst_transform=GRID_T,
              dst_crs="EPSG:32618", src_nodata=0, dst_nodata=np.nan,
              resampling=Resampling.bilinear)
    return dst

# ---------------------------------------------------------------- Landsat LST
search = json.loads(curl("https://planetarycomputer.microsoft.com/api/stac/v1/search", data={
    "collections": ["landsat-c2-l2"], "bbox": list(BBOX),
    "datetime": "2022-06-01/2025-08-31",
    "query": {"eo:cloud_cover": {"lt": 15}, "platform": {"in": ["landsat-8", "landsat-9"]}},
    "limit": 100}))
cands = []
for f in search["features"]:
    p = f["properties"]
    if "_015031_" in f["id"] and p["datetime"][5:7] in ("06", "07", "08"):
        cands.append(f)
cands.sort(key=lambda f: f["properties"]["eo:cloud_cover"])
scenes, seen_dates = [], set()
for f in cands:                       # up to 6 clearest, distinct dates
    d = f["properties"]["datetime"][:10]
    if d in seen_dates: continue
    seen_dates.add(d); scenes.append(f)
    if len(scenes) == 6: break
print("scenes:", [(s["id"], round(s["properties"]["eo:cloud_cover"],1)) for s in scenes])

def sign(href):
    return json.loads(curl("https://planetarycomputer.microsoft.com/api/sas/v1/sign?href="
                           + urllib.parse.quote(href, safe="")))["href"]

lst_stack, ndvi_stack, scene_meta = [], [], []
for f in scenes:
    a = f["assets"]
    st = read_window_to_grid(sign(a["lwir11"]["href"]))
    qa = read_window_to_grid(sign(a["qa_pixel"]["href"]))
    red = read_window_to_grid(sign(a["red"]["href"]))
    nir = read_window_to_grid(sign(a["nir08"]["href"]))
    lst = st * 0.00341802 + 149.0 - 273.15          # Kelvin to Celsius
    q = np.nan_to_num(qa).astype(int)
    bad = ((q >> 1) & 1) | ((q >> 2) & 1) | ((q >> 3) & 1) | ((q >> 4) & 1)  # dilated cloud, cirrus, cloud, shadow
    lst[(bad == 1) | (st <= 0)] = np.nan
    r = red * 0.0000275 - 0.2; n = nir * 0.0000275 - 0.2
    ndvi = (n - r) / np.where((n + r) == 0, np.nan, n + r)
    ndvi[(bad == 1) | (red <= 0)] = np.nan
    lst_stack.append(lst); ndvi_stack.append(ndvi)
    scene_meta.append({"id": f["id"], "date": f["properties"]["datetime"][:10],
                       "platform": f["properties"]["platform"],
                       "cloud_cover_pct": round(f["properties"]["eo:cloud_cover"], 1),
                       "valid_pixel_share_in_grid": round(float(np.isfinite(lst).mean()), 3)})
lst_med = np.nanmedian(np.stack(lst_stack), axis=0)
ndvi_med = np.nanmedian(np.stack(ndvi_stack), axis=0)
print("LST median composite C: mean", round(float(np.nanmean(lst_med)),1),
      "p10/p90", [round(float(x),1) for x in np.nanpercentile(lst_med,[10,90])])

# ---------------------------------------------------------------- NLCD canopy
CANOPY_URL = ("https://huggingface.co/datasets/jrdn-sentosa/"
              "nlcd-tree-canopy-coverage/resolve/main/nlcd_cog.tif")
canopy = read_window_to_grid(CANOPY_URL)
canopy[(canopy < 0) | (canopy > 100)] = np.nan
print("canopy mean %:", round(float(np.nanmean(canopy)),1))

# ---------------------------------------------------------------- zonal stats
bgs_utm = bgs.to_crs(32618).reset_index(drop=True)
city_geom = city_utm.geometry.iloc[0]
bgs_utm["city_share"] = [g.intersection(city_geom).area / g.area if g.area else 0
                         for g in bgs_utm.geometry]
bgs_utm = bgs_utm[bgs_utm.city_share > 0.001].reset_index(drop=True)
bgs_utm["geometry"] = [g.intersection(city_geom) for g in bgs_utm.geometry]  # clip for zonal + display
shapes = [(g.intersection(city_geom), i + 1) for i, g in enumerate(bgs_utm.geometry)]
zone = rasterize(shapes, out_shape=(H, W), transform=GRID_T, fill=0, dtype="int32")

def zonal(arr):
    out = []
    for i in range(1, len(bgs_utm) + 1):
        v = arr[zone == i]; v = v[np.isfinite(v)]
        out.append(float(v.mean()) if len(v) >= 20 else np.nan)
    return np.array(out)

bgs_utm["lst_c"] = zonal(lst_med)
bgs_utm["lst_f"] = bgs_utm.lst_c * 9 / 5 + 32
bgs_utm["canopy_pct"] = zonal(canopy)
bgs_utm["ndvi"] = zonal(ndvi_med)
print("BGs with LST:", bgs_utm.lst_c.notna().sum(), "of", len(bgs_utm))
print("canopy-NDVI correlation (mirror cross-check):",
      round(float(bgs_utm[["canopy_pct","ndvi"]].corr().iloc[0,1]), 3))

# ---------------------------------------------------------------- ACS
TABLES = ["B01003", "B25003", "B19013", "C17002", "B01001", "B25044"]
url = ("https://api.censusreporter.org/1.0/data/show/acs2024_5yr?table_ids="
       + ",".join(TABLES) + "&geo_ids=150|05000US42069")
acs = json.loads(curl(url))["data"]
def est(geoid, table, col):
    try: return acs["15000US" + geoid][table]["estimate"][col]
    except Exception: return None
rows = []
for _, r in bgs_utm.iterrows():
    g = r.GEOID
    age65 = sum(est(g, "B01001", f"B01001{str(i).zfill(3)}") or 0
                for i in list(range(20, 26)) + list(range(44, 50)))
    pov = sum(est(g, "C17002", f"C17002{str(i).zfill(3)}") or 0 for i in (2, 3))
    rows.append({
        "pop": est(g, "B01003", "B01003001"),
        "hh": est(g, "B25003", "B25003001"),
        "renter_hh": est(g, "B25003", "B25003003"),
        "med_inc": est(g, "B19013", "B19013001"),
        "pov_pop": est(g, "C17002", "C17002001"), "pov": pov,
        "age65": age65,
        "veh_hh": est(g, "B25044", "B25044001"),
        "zero_veh": (est(g, "B25044", "B25044003") or 0) + (est(g, "B25044", "B25044010") or 0),
    })
acs_df = pd.DataFrame(rows)
bgs_utm = pd.concat([bgs_utm.reset_index(drop=True), acs_df], axis=1)
for c in ["pop", "hh", "renter_hh", "pov_pop", "pov", "age65", "veh_hh", "zero_veh"]:
    bgs_utm[c + "_city"] = bgs_utm[c] * bgs_utm.city_share   # areal allocation
bgs_utm["renter_share"] = bgs_utm.renter_hh / bgs_utm.hh
bgs_utm["pov_rate"] = bgs_utm.pov / bgs_utm.pov_pop
bgs_utm["age65_share"] = bgs_utm.age65 / bgs_utm["pop"]
bgs_utm["zero_veh_share"] = bgs_utm.zero_veh / bgs_utm.veh_hh

df = bgs_utm.dropna(subset=["lst_c", "canopy_pct"]).copy()
assert len(df) >= 40, f"too few block groups with data: {len(df)}"

# ---------------------------------------------------------------- findings
def corr(a, b, method="pearson"):
    s = df[[a, b]].dropna()
    return round(float(s.corr(method=method).iloc[0, 1]), 3)

q75 = df.lst_f.quantile(0.75); q25 = df.lst_f.quantile(0.25)
hot = df[df.lst_f >= q75]; rest = df[df.lst_f < q75]; cool = df[df.lst_f <= q25]
def agg(d):
    return {
        "block_groups": int(len(d)),
        "pop_city_alloc": round(float(d.pop_city.sum())),
        "renter_share": round(float(d.renter_hh_city.sum() / d.hh_city.sum()), 4),
        "pov_rate": round(float(d.pov_city.sum() / d.pov_pop_city.sum()), 4),
        "age65_share": round(float(d.age65_city.sum() / d.pop_city.sum()), 4),
        "zero_veh_share": round(float(d.zero_veh_city.sum() / d.veh_hh_city.sum()), 4),
        "canopy_pct_popw": round(float(np.average(d.canopy_pct, weights=d.pop_city)), 1),
        "lst_f_popw": round(float(np.average(d.lst_f, weights=d.pop_city)), 1),
        "med_inc_median_bg": round(float(d.med_inc.median())),
    }
city_agg, hot_agg, rest_agg, cool_agg = agg(df), agg(hot), agg(rest), agg(cool)
assert hot_agg["pop_city_alloc"] <= city_agg["pop_city_alloc"]

# priority score: equal thirds heat / low canopy / vulnerability percentile ranks
def pct(s): return s.rank(pct=True)
df["vuln"] = (pct(df.renter_share) + pct(df.pov_rate) + pct(df.age65_share)
              + pct(df.zero_veh_share)) / 4
df["score"] = (pct(df.lst_f) + pct(-df.canopy_pct) + pct(df.vuln)) / 3
DOWNTOWN = (-75.6624, 41.4089)
def describe(geom):
    c = gpd.GeoSeries([geom.centroid], crs=32618).to_crs(4326).iloc[0]
    dx = (c.x - DOWNTOWN[0]) * 52.0   # approx miles per degree lon at 41.4N
    dy = (c.y - DOWNTOWN[1]) * 69.0
    dist = math.hypot(dx, dy)
    if dist < 0.6: return "Downtown and immediate surroundings"
    ang = (math.degrees(math.atan2(dx, dy)) + 360) % 360
    dirs = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"]
    return f"About {dist:.1f} miles {dirs[int((ang + 22.5) // 45) % 8]} of downtown"
top = df.sort_values("score", ascending=False).head(8)
priority = [{
    "geoid": r.GEOID, "tract": r.TRACTCE, "block_group": r.BLKGRPCE,
    "area": describe(r.geometry), "lst_f": round(r.lst_f, 1),
    "canopy_pct": round(r.canopy_pct, 1), "pop_city_alloc": round(r.pop_city),
    "renter_share": round(r.renter_share, 3), "pov_rate": round(r.pov_rate, 3),
    "age65_share": round(r.age65_share, 3), "med_inc": r.med_inc,
    "score": round(r.score, 3)} for r in top.itertuples()]

results = {
    "geography": "City of Scranton, PA (TIGER 2024 place 4269000); block groups intersecting city, clipped to city limits",
    "block_groups": int(len(df)),
    "scenes": scene_meta,
    "lst_method": "Median composite of clear June-August Landsat 8/9 Collection 2 Level-2 ST_B10, cloud/shadow masked with QA_PIXEL; block group means of pixels inside city limits",
    "canopy_source": "NLCD 2023 Tree Canopy Cover percent (USGS/USDA Forest Service), public COG mirror; MRLC direct services unreachable from build network",
    "acs_source": "ACS 2024 5-year block groups via Census Reporter; counts allocated to city portion by areal interpolation",
    "city": city_agg, "hottest_quartile": hot_agg, "rest_of_city": rest_agg,
    "coolest_quartile": cool_agg,
    "lst_f_quartiles_bg": {"q25": round(float(q25),1), "median": round(float(df.lst_f.median()),1),
                           "q75": round(float(q75),1), "min": round(float(df.lst_f.min()),1),
                           "max": round(float(df.lst_f.max()),1)},
    "correlations": {
        "lst_vs_canopy_pearson": corr("lst_f", "canopy_pct"),
        "lst_vs_canopy_spearman": corr("lst_f", "canopy_pct", "spearman"),
        "lst_vs_median_income_pearson": corr("lst_f", "med_inc"),
        "lst_vs_renter_share_pearson": corr("lst_f", "renter_share"),
        "lst_vs_poverty_pearson": corr("lst_f", "pov_rate"),
        "canopy_vs_ndvi_pearson": corr("canopy_pct", "ndvi")},
    "priority_block_groups": priority,
    "priority_method": "Mean of percentile ranks: heat, low canopy, vulnerability (mean percentile of renter share, poverty rate, share 65+, zero-vehicle share); equal thirds",
}
json.dump(results, open(os.path.join(ROOT, "heat-results.json"), "w"), indent=2)
df.drop(columns="geometry").to_csv(os.path.join(CACHE, "bg_table.csv"), index=False)
print(json.dumps({k: results[k] for k in ("city","hottest_quartile","rest_of_city",
      "coolest_quartile","lst_f_quartiles_bg","correlations")}, indent=1))
print("priority:", [(p["area"], p["lst_f"], p["canopy_pct"]) for p in priority])

# ---------------------------------------------------------------- figures
heat_cmap = LinearSegmentedColormap.from_list("heat", ["#f7f4ec", "#e8c98a", "#c98a3d", "#a34a24", "#6e2418"])
green_cmap = LinearSegmentedColormap.from_list("green", ["#f7f4ec", "#cfe0c8", "#5a7a5e", "#1e3a2f"])
city_b = gpd.GeoSeries([city_geom], crs=32618)

def choropleth(col, cmap, title, label, fname, highlight=None, vmin=None, vmax=None):
    fig, ax = plt.subplots(figsize=(8.6, 7.4))
    df.plot(column=col, cmap=cmap, linewidth=0.25, edgecolor="#8a8272",
            legend=True, ax=ax, vmin=vmin, vmax=vmax, legend_kwds={"label": label, "shrink": 0.75})
    if highlight is not None:
        df[df.GEOID.isin(highlight)].plot(ax=ax, facecolor="none",
            edgecolor="#111", linewidth=1.6)
    city_b.boundary.plot(ax=ax, color=FOREST, linewidth=1.4)
    ax.set_title(title, fontsize=14, color=FOREST, loc="left", fontweight="bold")
    ax.axis("off"); fig.tight_layout()
    fig.savefig(os.path.join(ASSETS, fname), dpi=170); plt.close(fig)

choropleth("lst_f", heat_cmap, "Summer surface heat by block group, Scranton",
           "Mean summer land surface temperature (F)", "map-heat.png",
           highlight=[p["geoid"] for p in priority], vmin=85, vmax=108)
choropleth("canopy_pct", green_cmap, "Tree canopy cover by block group, Scranton",
           "NLCD 2023 tree canopy cover (%)", "map-canopy.png")

fig, ax = plt.subplots(figsize=(8.6, 5.6))
sc = ax.scatter(df.canopy_pct, df.lst_f, c=df.renter_share * 100, cmap="YlOrBr",
                s=55, edgecolor="#555", linewidth=0.4)
z = np.polyfit(df.canopy_pct, df.lst_f, 1)
xs = np.linspace(df.canopy_pct.min(), df.canopy_pct.max(), 10)
ax.plot(xs, np.polyval(z, xs), color=FOREST, lw=2)
ax.set_xlabel("Tree canopy cover (%)"); ax.set_ylabel("Mean summer surface temperature (F)")
ax.set_title("More canopy, cooler surfaces", loc="left", color=FOREST, fontweight="bold", fontsize=14)
cb = fig.colorbar(sc, ax=ax); cb.set_label("Renter households (%)")
ax.grid(alpha=0.25); fig.tight_layout()
fig.savefig(os.path.join(ASSETS, "chart-heat-canopy.png"), dpi=170); plt.close(fig)

labels = ["Renters\n(% of households)", "Poverty rate\n(%)", "Age 65+\n(% of residents)",
          "Zero-vehicle\n(% of households)"]
hot_v = [hot_agg["renter_share"]*100, hot_agg["pov_rate"]*100, hot_agg["age65_share"]*100, hot_agg["zero_veh_share"]*100]
rest_v = [rest_agg["renter_share"]*100, rest_agg["pov_rate"]*100, rest_agg["age65_share"]*100, rest_agg["zero_veh_share"]*100]
x = np.arange(len(labels)); w = 0.38
fig, ax = plt.subplots(figsize=(8.6, 5.4))
b1 = ax.bar(x - w/2, hot_v, w, label="Hottest quartile block groups", color="#a34a24")
b2 = ax.bar(x + w/2, rest_v, w, label="Rest of Scranton", color=MOSS)
for bars in (b1, b2):
    for b in bars: ax.annotate(f"{b.get_height():.1f}", (b.get_x()+b.get_width()/2, b.get_height()),
                               ha="center", va="bottom", fontsize=10)
ax.set_xticks(x, labels); ax.set_ylabel("Percent"); ax.set_ylim(0, max(hot_v+rest_v)*1.18)
ax.set_title("Who lives in Scranton's hottest neighborhoods", loc="left",
             color=FOREST, fontweight="bold", fontsize=14)
ax.legend(frameon=False); ax.grid(axis="y", alpha=0.25); fig.tight_layout()
fig.savefig(os.path.join(ASSETS, "chart-who-lives-hot.png"), dpi=170); plt.close(fig)

# card image: heat map crop
choropleth("lst_f", heat_cmap, "Summer surface heat, Scranton, PA",
           "Mean summer land surface temperature (F)", "card-heat.jpg", vmin=85, vmax=108)
print("figures done")
