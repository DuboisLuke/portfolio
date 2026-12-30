"""Pull raw public data for Paid to Flood Again (NEPA flood mitigation).

Sources (all public, no keys):
1. OpenFEMA NFIP Redacted Claims v3 API
   https://www.fema.gov/api/open/v3/NfipClaims
   Paginated with $top/$skip and $inlinecount=allpages; row counts are
   reconciled against the API count per county. This product uses the
   Federal Emergency Management Agency's OpenFEMA API, but is not
   endorsed by FEMA. The v3 censusGeoid is a 12 digit block group GEOID;
   the tract is its first 11 digits. Rounded latitude/longitude are
   deliberately NOT selected: claims are aggregated by the dataset's
   own census geography, never spatially joined.
2. FEMA National Flood Hazard Layer flood hazard zones, Pennsylvania
   mirror at PASDA (mapservices.pasda.psu.edu), layer 0, vintage
   202610. The direct hazards.fema.gov service was unreachable from
   the build machine, so the PASDA mirror of the same NFHL is used
   and disclosed. Only Special Flood Hazard Area polygons
   (SFHA_TF = 'T') for the three county DFIRM databases are pulled.
3. ACS 2024 5-year table-based summary files (www2.census.gov),
   tract rows: B01003 population, B19013 median household income,
   B25003 tenure, B25034 year built, B25077 median home value,
   B17001 poverty.
4. TIGER/Line 2024 Pennsylvania census tracts and places.

Counties: Lackawanna 42069, Luzerne 42079, Wyoming 42131.
"""
import csv
import io
import json
import os
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "..", "data", "raw")
COUNTIES = {"42069": "Lackawanna", "42079": "Luzerne", "42131": "Wyoming"}
UA = {"User-Agent": "flood-mitigation-nepa portfolio project (Luke Dubois)",
      "Accept-Encoding": "identity"}

CLAIM_FIELDS = [
    "id", "countyCode", "censusGeoid", "yearOfLoss", "dateOfLoss",
    "amountPaidOnBuildingClaim", "amountPaidOnContentsClaim",
    "amountPaidOnIncreasedCostOfComplianceClaim",
    "netBuildingPaymentAmount", "netContentsPaymentAmount",
    "ratedFloodZone", "floodZoneCurrent", "occupancyType",
    "primaryResidenceIndicator", "rentalPropertyIndicator",
    "preFirmIndicator", "elevatedBuildingIndicator",
    "buildingPropertyValue", "totalBuildingInsuranceCoverage",
    "waterDepth", "floodEvent", "asOfDate",
]


def get_json(url, params, tries=5):
    qs = urllib.parse.urlencode(params)
    for attempt in range(tries):
        req = urllib.request.Request(f"{url}?{qs}", headers=UA)
        with urllib.request.urlopen(req, timeout=300) as r:
            body = r.read()
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            # PASDA intermittently returns an HTML timeout page
            if attempt == tries - 1:
                raise
            print(f"  retry {attempt + 1}: non-JSON response", flush=True)


def pull_claims():
    url = "https://www.fema.gov/api/open/v3/NfipClaims"
    rows = []
    for county in COUNTIES:
        skip, total = 0, None
        while True:
            d = get_json(url, {
                "$filter": f"countyCode eq '{county}'",
                "$select": ",".join(CLAIM_FIELDS),
                "$top": 1000, "$skip": skip, "$orderby": "id",
                "$inlinecount": "allpages", "$format": "json",
            })
            if total is None:
                total = d["metadata"]["count"]
            batch = d["NfipClaims"]
            rows.extend(batch)
            skip += len(batch)
            if skip >= total or not batch:
                break
        got = sum(1 for r in rows if r["countyCode"] == county)
        assert got == total, f"{county}: pulled {got}, API count {total}"
        print(f"claims {county} ({COUNTIES[county]}): {got} rows, "
              f"reconciled with API count")
    out = os.path.join(RAW, "nfip_claims_nepa.json")
    with open(out, "w") as f:
        json.dump(rows, f)
    print(f"claims total: {len(rows)} -> {out}")


def pull_nfhl():
    # Geometry generalized with maxAllowableOffset 0.00005 degrees
    # (about 5 m) so the service returns pages reliably; SFHA share
    # by tract is unaffected at screening precision.
    base = ("https://mapservices.pasda.psu.edu/server/rest/services/pasda/"
            "FEMA_NationalFloodHazardLayer_PA/MapServer/0/query")
    features = []
    for county in COUNTIES:
        where = f"SFHA_TF='T' AND DFIRM_ID='{county}C'"
        count = get_json(base, {"where": where, "returnCountOnly": "true",
                                "f": "json"})["count"]
        offset = 0
        while offset < count:
            d = get_json(base, {
                "where": where,
                "outFields": "DFIRM_ID,FLD_ZONE,ZONE_SUBTY,SFHA_TF,STATIC_BFE",
                "returnGeometry": "true", "outSR": 4326,
                "orderByFields": "OBJECTID",
                "resultOffset": offset, "resultRecordCount": 100,
                "geometryPrecision": 5, "maxAllowableOffset": 0.00005,
                "f": "geojson",
            })
            batch = d["features"]
            features.extend(batch)
            offset += len(batch)
            if not batch:
                break
        print(f"NFHL {county}: {count} SFHA polygons")
    out = os.path.join(RAW, "nfhl_sfha_nepa.geojson")
    with open(out, "w") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f)
    print(f"NFHL total: {len(features)} polygons -> {out}")


def stream(url):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=300)


def pull_acs():
    tables = ["b01003", "b19013", "b25003", "b25034", "b25077", "b17001"]
    for t in tables:
        url = ("https://www2.census.gov/programs-surveys/acs/summary_file/"
               f"2024/table-based-SF/data/5YRData/acsdt5y2024-{t}.dat")
        out = os.path.join(RAW, f"acs2024_{t}_tracts_nepa.csv")
        keep = 0
        with stream(url) as r, open(out, "w", newline="") as fo:
            text = io.TextIOWrapper(r, encoding="utf-8", errors="replace")
            writer = csv.writer(fo)
            header = text.readline().strip().split("|")
            writer.writerow(header)
            for line in text:
                geo = line[:14]
                if geo.startswith("1400000US") and geo[9:14] in COUNTIES:
                    writer.writerow(line.strip().split("|"))
                    keep += 1
        print(f"ACS {t}: kept {keep} tracts -> {out}")


def pull_tiger():
    for name, folder in [("tl_2024_42_tract", "TRACT"),
                         ("tl_2024_42_place", "PLACE")]:
        url = f"https://www2.census.gov/geo/tiger/TIGER2024/{folder}/{name}.zip"
        out = os.path.join(RAW, f"{name}.zip")
        with stream(url) as r, open(out, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        print(f"TIGER {name}: {os.path.getsize(out)} bytes -> {out}")


def pull_tract_crosswalk():
    url = ("https://www2.census.gov/geo/docs/maps-data/data/rel2020/tract/"
           "tab20_tract20_tract10_st42.txt")
    out = os.path.join(RAW, "tab20_tract20_tract10_st42.txt")
    with stream(url) as r, open(out, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    print(f"tract crosswalk: {os.path.getsize(out)} bytes -> {out}")


if __name__ == "__main__":
    os.makedirs(RAW, exist_ok=True)
    pull_claims()
    pull_tract_crosswalk()
    pull_nfhl()
    pull_acs()
    pull_tiger()
