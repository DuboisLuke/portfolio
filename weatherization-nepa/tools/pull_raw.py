"""Pull raw public data for Cold Homes, High Bills (NEPA weatherization).

Sources (all public, no keys):
1. DOE LEAD Tool 2022 update, Pennsylvania FPL census tract file, from
   OpenEI submission 6219 (https://data.openei.org/submissions/6219).
   Underlying data: ACS 5-year 2018-2022 PUMS calibrated to EIA utility
   data. The full PA zip is ~393 MB; we stream it and keep only the six
   study counties. Set LEAD_ZIP to a local copy to skip the download.
2. ACS 2024 5-year table-based summary files (www2.census.gov), tract
   rows for the six counties: B25034 year built, B25040 heating fuel,
   B25003 tenure, B19013 median household income, B25070 gross rent as
   percent of income, B01003 population.
3. TIGER/Line 2024 Pennsylvania census tracts and places (for tract
   geometry and naming the place a shortlist tract sits in).

Counties: Lackawanna 42069, Luzerne 42079, Monroe 42089,
Susquehanna 42115, Wyoming 42131, Wayne 42127.
"""
import csv
import io
import os
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "..", "data", "raw")
COUNTIES = {"42069": "Lackawanna", "42079": "Luzerne", "42089": "Monroe",
            "42115": "Susquehanna", "42131": "Wyoming", "42127": "Wayne"}
UA = {"User-Agent": "weatherization-nepa portfolio project (Luke Dubois)"}


def stream(url):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=300)


def pull_lead():
    out = os.path.join(RAW, "lead_fpl_tracts_nepa.csv")
    local = os.environ.get("LEAD_ZIP", "/tmp/nepa/PA-2022-LEAD-data.zip")
    if os.path.exists(local):
        zf = zipfile.ZipFile(local)
    else:
        tmp = "/tmp/PA-2022-LEAD-data.zip"
        print("downloading LEAD PA zip (~393 MB)...", flush=True)
        with stream("https://data.openei.org/files/6219/PA-2022-LEAD-data.zip") as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        zf = zipfile.ZipFile(tmp)
    keep = 0
    with zf.open("PA FPL Census Tracts 2022.csv") as fh, open(out, "w", newline="") as fo:
        reader = csv.reader(io.TextIOWrapper(fh, encoding="utf-8"))
        writer = csv.writer(fo)
        header = next(reader)
        writer.writerow(header)
        fip_i = header.index("FIP")
        for row in reader:
            if row[fip_i][:5] in COUNTIES:
                writer.writerow(row)
                keep += 1
    print(f"LEAD: kept {keep} cohort rows -> {out}")


def pull_acs():
    tables = ["b25034", "b25040", "b25003", "b19013", "b25070", "b01003"]
    for t in tables:
        url = ("https://www2.census.gov/programs-surveys/acs/summary_file/2024/"
               f"table-based-SF/data/5YRData/acsdt5y2024-{t}.dat")
        out = os.path.join(RAW, f"acs2024_{t}_tracts_nepa.csv")
        keep = 0
        with stream(url) as r, open(out, "w", newline="") as fo:
            text = io.TextIOWrapper(r, encoding="utf-8", errors="replace")
            writer = csv.writer(fo)
            header = text.readline().strip().split("|")
            writer.writerow(header)
            for line in text:
                geo = line[:14]  # 1400000US42069xxxxxx
                if geo.startswith("1400000US") and geo[9:14] in COUNTIES:
                    writer.writerow(line.strip().split("|"))
                    keep += 1
        print(f"ACS {t}: kept {keep} tracts -> {out}")


def pull_tiger():
    for name, folder in [("tl_2024_42_tract", "TRACT"), ("tl_2024_42_place", "PLACE")]:
        url = f"https://www2.census.gov/geo/tiger/TIGER2024/{folder}/{name}.zip"
        out = os.path.join(RAW, f"{name}.zip")
        with stream(url) as r, open(out, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        print(f"TIGER {name}: {os.path.getsize(out)} bytes -> {out}")


if __name__ == "__main__":
    os.makedirs(RAW, exist_ok=True)
    pull_lead()
    pull_acs()
    pull_tiger()
