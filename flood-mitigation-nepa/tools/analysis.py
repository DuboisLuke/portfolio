"""Analysis for Paid to Flood Again (NEPA flood mitigation prioritization).

Reads data/raw/ (see pull_raw.py), writes:
- data/staging_claims.parquet, data/modeled_tract_claims.parquet
  (medallion-style layers; pipeline/run_pipeline.py tests them in DuckDB)
- data/mart_tract_priority.csv (one row per tract, publishable)
- results.json (headline findings for the story page)
- story-assets/*.png (maps and charts, via make_assets.py functions here)

Claims are aggregated by the dataset's own census geography
(censusGeoid block group, truncated to tract). Rounded coordinates
are never used. Paid claims only: building + contents payments > 0.
"""
import json
import os

import geopandas as gpd
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
RAW = os.path.join(ROOT, "data", "raw")
DATA = os.path.join(ROOT, "data")
COUNTIES = {"42069": "Lackawanna", "42079": "Luzerne", "42131": "Wyoming"}


def load_claims():
    c = pd.DataFrame(json.load(open(os.path.join(RAW, "nfip_claims_nepa.json"))))
    c["paid_building"] = c["amountPaidOnBuildingClaim"].fillna(0)
    c["paid_contents"] = c["amountPaidOnContentsClaim"].fillna(0)
    c["paid_total"] = c["paid_building"] + c["paid_contents"]
    c["tract"] = c["censusGeoid"].str[:11]
    def sfha(zone):
        if pd.isna(zone):
            return np.nan
        z = str(zone).upper()
        return z.startswith("A") or z.startswith("V")
    c["sfha_rated"] = c["ratedFloodZone"].map(sfha).astype("boolean")
    # waterDepth has wild outliers in the source; keep plausible feet only
    c.loc[(c["waterDepth"] < 0) | (c["waterDepth"] > 30), "waterDepth"] = np.nan
    return c


def load_acs():
    def table(name, cols):
        df = pd.read_csv(os.path.join(RAW, f"acs2024_{name}_tracts_nepa.csv"),
                         dtype={"GEO_ID": str})
        df["tract"] = df["GEO_ID"].str[-11:]
        return df[["tract"] + list(cols)].rename(columns=cols)
    acs = table("b01003", {"B01003_E001": "population"})
    acs = acs.merge(table("b19013", {"B19013_E001": "median_income"}), on="tract")
    acs = acs.merge(table("b25077", {"B25077_E001": "median_home_value"}), on="tract")
    tenure = table("b25003", {"B25003_E001": "occupied_units",
                              "B25003_E002": "owner_units",
                              "B25003_E003": "renter_units"})
    acs = acs.merge(tenure, on="tract")
    built = pd.read_csv(os.path.join(RAW, "acs2024_b25034_tracts_nepa.csv"),
                        dtype={"GEO_ID": str})
    built["tract"] = built["GEO_ID"].str[-11:]
    built["housing_units"] = built["B25034_E001"]
    built["pre1960_units"] = built[["B25034_E009", "B25034_E010",
                                    "B25034_E011"]].sum(axis=1)
    acs = acs.merge(built[["tract", "housing_units", "pre1960_units"]], on="tract")
    pov = table("b17001", {"B17001_E001": "poverty_universe",
                           "B17001_E002": "below_poverty"})
    acs = acs.merge(pov, on="tract")
    for col in ["median_income", "median_home_value"]:
        acs.loc[acs[col] < 0, col] = np.nan
    acs["renter_share"] = acs["renter_units"] / acs["occupied_units"]
    acs["pre1960_share"] = acs["pre1960_units"] / acs["housing_units"]
    acs["poverty_share"] = acs["below_poverty"] / acs["poverty_universe"]
    return acs


def load_tracts():
    tracts = gpd.read_file(os.path.join(RAW, "tl_2024_42_tract.zip"))
    tracts = tracts[tracts["GEOID"].str[:5].isin(COUNTIES)].copy()
    tracts["county"] = tracts["GEOID"].str[:5].map(COUNTIES)
    places = gpd.read_file(os.path.join(RAW, "tl_2024_42_place.zip"))
    # name each tract by the place covering most of its centroid area:
    # simple centroid-in-place join, disclosed in methods
    cent = tracts.copy()
    cent["geometry"] = tracts.geometry.representative_point()
    joined = gpd.sjoin(cent[["GEOID", "geometry"]],
                       places[["NAME", "geometry"]], how="left",
                       predicate="within")
    names = joined.drop_duplicates("GEOID").set_index("GEOID")["NAME"]
    tracts["place"] = tracts["GEOID"].map(names)
    return tracts


def sfha_share(tracts):
    sfha = gpd.read_file(os.path.join(RAW, "nfhl_sfha_nepa.geojson"))
    sfha = sfha[sfha.geometry.notna() & ~sfha.geometry.is_empty]
    sfha["geometry"] = sfha.geometry.make_valid()
    sfha = sfha.explode(index_parts=False)
    sfha = sfha[sfha.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
    proj = "EPSG:5070"
    t = tracts.to_crs(proj)
    s = sfha.to_crs(proj)
    inter = gpd.overlay(t[["GEOID", "geometry"]], s[["geometry"]],
                        how="intersection")
    area = inter.geometry.area.groupby(inter["GEOID"]).sum()
    tract_area = t.set_index("GEOID").geometry.area
    share = (area / tract_area).clip(0, 1)
    return share.rename("sfha_land_share")


def archetype(row, med_home_value):
    """Transparent screening rules, applied in order. Not design."""
    if row["paid_claims"] >= 10 and row["outside_sfha_claim_share"] >= 0.5:
        return ("Drainage and stormwater screening",
                "Half or more of paid claims were rated outside the "
                "Special Flood Hazard Area, which points at pluvial or "
                "drainage flooding the map does not capture.")
    if (row["paid_claims"] >= 20 and row["distinct_loss_years"] >= 5
            and pd.notna(row["median_home_value"])
            and row["median_home_value"] < med_home_value
            and row["payout_per_claim"] >= 20000):
        return ("Buyout screening",
                "Repeat paid losses across many years, high average "
                "payout, and home values below the regional median: "
                "acquisition often beats elevation on benefit-cost here.")
    if row["sfha_land_share"] >= 0.10 and row["paid_claims"] < 10:
        return ("Insurance and outreach screening",
                "Meaningful mapped floodplain but few paid claims: low "
                "uptake may be hiding risk rather than absence of risk.")
    if pd.notna(row["median_water_depth_ft"]) and row["median_water_depth_ft"] <= 1:
        return ("Floodproofing screening",
                "Shallow median water depth in paid claims: floodproofing, "
                "utility elevation, and contents protection fit first.")
    return ("Elevation screening",
            "Mapped floodplain exposure with repeat paid losses and home "
            "values that may justify elevation; confirm with first-floor "
            "elevation data.")


def main():
    claims = load_claims()
    paid = claims[claims["paid_total"] > 0].copy()
    staging = paid[["id", "countyCode", "tract", "yearOfLoss", "paid_building",
                    "paid_contents", "paid_total", "ratedFloodZone",
                    "sfha_rated", "occupancyType", "waterDepth",
                    "floodEvent"]].copy()
    staging.to_parquet(os.path.join(DATA, "staging_claims.parquet"), index=False)

    located = paid[paid["tract"].notna()
                   & paid["tract"].str[:5].isin(COUNTIES)].copy()
    # Claim GEOIDs use an older tract vintage for some tracts (for
    # example Luzerne 2160, now part of 2157.02). Allocate those
    # claims to 2020 tracts with Census 2010-to-2020 relationship
    # file land-area weights; fractional claims are disclosed.
    tracts_2024 = load_tracts()
    valid = set(tracts_2024["GEOID"])
    rel = pd.read_csv(os.path.join(RAW, "tab20_tract20_tract10_st42.txt"),
                      sep="|", dtype=str)
    rel["AREALAND_PART"] = pd.to_numeric(rel["AREALAND_PART"])
    located["weight"] = 1.0
    old = located[~located["tract"].isin(valid)]
    if len(old):
        parts = []
        for _, row in old.iterrows():
            x = rel[rel["GEOID_TRACT_10"] == row["tract"]]
            x = x[x["AREALAND_PART"] > 0]
            if len(x) == 0:
                continue
            shares = x["AREALAND_PART"] / x["AREALAND_PART"].sum()
            for (_, xr), share in zip(x.iterrows(), shares):
                r2 = row.copy()
                r2["tract"] = xr["GEOID_TRACT_20"]
                r2["weight"] = share
                parts.append(r2)
        located = pd.concat([located[located["tract"].isin(valid)],
                             pd.DataFrame(parts)], ignore_index=True)
    located["paid_weighted"] = located["paid_total"] * located["weight"]
    located["decade"] = (located["yearOfLoss"] // 10 * 10).astype(int)
    modeled = (located.groupby(["tract", "decade"])
               .agg(paid_claims=("weight", "sum"),
                    payout=("paid_weighted", "sum"))
               .reset_index())
    modeled.to_parquet(os.path.join(DATA, "modeled_tract_decade.parquet"),
                       index=False)

    agg = located.groupby("tract").agg(
        paid_claims=("weight", "sum"),
        payout=("paid_weighted", "sum"),
        distinct_loss_years=("yearOfLoss", "nunique"),
        first_loss_year=("yearOfLoss", "min"),
        last_loss_year=("yearOfLoss", "max"),
        median_water_depth_ft=("waterDepth", "median"),
    )
    recent = located[located["yearOfLoss"] >= 2010].groupby("tract").agg(
        claims_2010_plus=("weight", "sum"),
        payout_2010_plus=("paid_weighted", "sum"))
    agg = agg.join(recent).fillna({"claims_2010_plus": 0,
                                   "payout_2010_plus": 0})
    rated = located.dropna(subset=["sfha_rated"])
    outside = (rated[rated["sfha_rated"] == False].groupby("tract")["weight"].sum()
               / rated.groupby("tract")["weight"].sum())
    agg["outside_sfha_claim_share"] = outside
    agg["payout_per_claim"] = agg["payout"] / agg["paid_claims"]

    tracts = tracts_2024
    acs = load_acs()
    df = tracts[["GEOID", "county", "place", "geometry"]].rename(
        columns={"GEOID": "tract"})
    df = df.merge(acs, on="tract", how="left")
    df = df.merge(agg, left_on="tract", right_index=True, how="left")
    df["sfha_land_share"] = df["tract"].map(sfha_share(tracts)).fillna(0)
    for col in ["paid_claims", "payout", "distinct_loss_years",
                "claims_2010_plus", "payout_2010_plus"]:
        df[col] = df[col].fillna(0)
    df["claims_per_1000_units"] = (df["paid_claims"]
                                   / df["housing_units"] * 1000)
    df["payout_per_unit"] = df["payout"] / df["housing_units"]
    df["vulnerability"] = df[["poverty_share", "renter_share",
                              "pre1960_share"]].mean(axis=1)

    def pct(s):
        return s.rank(pct=True) * 100
    df["priority_score"] = (
        0.30 * pct(df["payout_per_unit"].fillna(0))
        + 0.25 * pct(df["claims_per_1000_units"].fillna(0))
        + 0.15 * pct(df["distinct_loss_years"])
        + 0.15 * pct(df["sfha_land_share"])
        + 0.15 * pct(df["vulnerability"].fillna(0)))
    med_home = df["median_home_value"].median()
    arch = df.apply(lambda r: archetype(r, med_home), axis=1)
    df["mitigation_archetype"] = [a[0] for a in arch]
    df["archetype_reason"] = [a[1] for a in arch]
    df = df.sort_values("priority_score", ascending=False)
    df["priority_rank"] = range(1, len(df) + 1)

    mart_cols = ["priority_rank", "tract", "county", "place", "population",
                 "housing_units", "paid_claims", "payout",
                 "payout_per_claim", "claims_2010_plus", "payout_2010_plus",
                 "distinct_loss_years", "first_loss_year", "last_loss_year",
                 "outside_sfha_claim_share", "sfha_land_share",
                 "median_water_depth_ft", "median_income",
                 "median_home_value", "renter_share", "poverty_share",
                 "pre1960_share", "claims_per_1000_units", "payout_per_unit",
                 "priority_score", "mitigation_archetype", "archetype_reason"]
    df[mart_cols].to_csv(os.path.join(DATA, "mart_tract_priority.csv"),
                         index=False)
    df.to_parquet(os.path.join(DATA, "mart_tract_priority.parquet"),
                  index=False)

    decade = (located.groupby("decade")
              .agg(claims=("weight", "sum"), payout=("paid_weighted", "sum"))
              .reset_index())
    events = (located.groupby("floodEvent")["paid_weighted"]
              .agg(["size", "sum"]).sort_values("sum", ascending=False))
    top = df.head(15)
    results = {
        "as_of": str(claims["asOfDate"].max()),
        "tracts": int(len(df)),
        "population": int(df["population"].sum()),
        "claims_pulled": int(len(claims)),
        "paid_claims": int(len(paid)),
        "paid_total": float(paid["paid_total"].sum()),
        "paid_located_to_tract": int(round(located["weight"].sum())),
        "paid_located_total": float(located["paid_weighted"].sum()),
        "paid_no_tract": int(len(paid) - round(located["weight"].sum())),
        "paid_no_tract_total": float(paid["paid_total"].sum()
                                     - located["paid_weighted"].sum()),
        "year_min": int(paid["yearOfLoss"].min()),
        "year_max": int(paid["yearOfLoss"].max()),
        "outside_sfha_paid_claims": int(
            (paid["sfha_rated"] == False).sum()),
        "outside_sfha_payout": float(
            paid.loc[paid["sfha_rated"] == False, "paid_total"].sum()),
        "rated_claims": int(paid["sfha_rated"].notna().sum()),
        "top10_tract_payout_share": float(
            df.nlargest(10, "payout")["payout"].sum() / located["paid_weighted"].sum()),
        "tracts_with_paid_claims": int((df["paid_claims"] > 0).sum()),
        "by_county_tract_located": located.groupby("countyCode")
                     .agg(claims_weighted=("weight", "sum"),
                          payout=("paid_weighted", "sum"))
                     .to_dict("index"),
        "by_decade": decade.to_dict("records"),
        "top_events": [{"event": k, "claims": int(v["size"]),
                        "payout": float(v["sum"])}
                       for k, v in events.head(6).iterrows()
                       if isinstance(k, str)],
        "archetype_counts_top25": df.head(25)["mitigation_archetype"]
                                  .value_counts().to_dict(),
        "top_tracts": top[mart_cols].where(pd.notna(top[mart_cols]), None)
                      .to_dict("records"),
    }
    with open(os.path.join(ROOT, "results.json"), "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(json.dumps({k: v for k, v in results.items()
                      if k not in ("top_tracts", "by_decade")}, indent=2,
                     default=str))
    print(top[["priority_rank", "tract", "county", "place", "paid_claims",
               "payout", "priority_score", "mitigation_archetype"]]
          .to_string(index=False))


if __name__ == "__main__":
    main()
