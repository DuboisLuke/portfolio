# Cold Homes, High Bills: Where Weatherization Should Go First in Northeastern Pennsylvania

Personal portfolio project by Luke Dubois. Not an official DCED, county, or
agency product. Built locally December 2026; publishing needs separate
approval.

Which census tracts in Lackawanna, Luzerne, Monroe, Susquehanna, Wyoming,
and Wayne counties combine high energy burden, older housing, and expensive
heating fuels, so weatherization, LIHEAP outreach, and heat-pump programs
help the most households first?

Headline results (248 tracts, about 827,000 people):

- Median energy burden for weatherization-eligible households (at or below
  200% of poverty) is 12.8% by tract, against 4.1% for all households.
- Households below the poverty line average 25.6% burden; above 400% of
  poverty, 2.6%.
- About 91,000 eligible households regionwide. Burden tracks heating fuel
  (correlation 0.68 with oil/propane/electric heat share) more than housing
  age (correlation -0.54 with pre-1960 share).
- Priority score weights percentile ranks: burden 40, pre-1960 housing 25,
  expensive heat 20, renter share 15. Top tract: Freeland borough, Luzerne
  County (score 89.7). Top 25 tracts hold about 10% of eligible households.

## Honest framing

This is the dbt showcase piece, and it is a personal project. Luke is
partway through DataCamp's dbt Fundamentals track (enrolled 2026-12-17);
this project turns that training into a real, tested dbt build on real
public data. It is not production dbt experience and should never be
described that way.

Resume bullet draft:

- Built a dbt and DuckDB analytics pipeline on DOE LEAD Tool and ACS tract
  data for six Pennsylvania counties (staging, intermediate, and mart
  models, 20 schema and singular tests, generated lineage docs), joined
  the mart to TIGER tract geometry in GeoPandas, and published a map story
  ranking weatherization outreach priority by energy burden, housing age,
  heating fuel, and renter share.

## Data provenance

All public, no keys, no employer or client data.

- DOE Low-Income Energy Affordability Data (LEAD) Tool, 2022 update,
  Pennsylvania FPL census tract file, from OpenEI submission 6219
  (https://data.openei.org/submissions/6219). Underlying data: ACS 5-year
  2018-2022 PUMS calibrated to EIA utility data. Modeled estimates, not
  bills. The full PA zip is about 393 MB; tools/pull_raw.py streams it and
  keeps the six study counties (92,242 cohort rows, 27 MB extract in
  data/raw/).
- ACS 2024 5-year table-based summary files from www2.census.gov, tract
  rows for the six counties: B25034 year built, B25040 heating fuel,
  B25003 tenure, B19013 median household income, B25070 rent burden,
  B01003 population. (The Census API now redirects without a key; the
  summary files are the same estimates.)
- TIGER/Line 2024 Pennsylvania tracts and places for geometry and naming.
- Pennsylvania DCED Weatherization Assistance Program rules for context:
  eligibility at or below 200% of federal poverty guidelines, priority for
  elderly, disabled, families with children, and high energy burden.

Note on geography: Wyoming County, PA is FIPS 42131. An early build used
42119 (Union County) and was caught by place-name sanity checks, then
rebuilt end to end.

## Layout

- story.html: the data story, styled to match the portfolio.
- story-assets/: maps, charts, card image, generated dbt docs.
- results.json: every number quoted on the story page.
- data/raw/: landed raw extracts with provenance in tools/pull_raw.py.
- data/mart_tract_priority.csv: exported dbt mart, one row per tract.
- data/weatherization.duckdb: the DuckDB database dbt builds into.
- dbt/: the dbt project (models/staging, intermediate, marts; tests/).
- tools/pull_raw.py: downloads and filters raw sources.
- tools/make_assets.py: GeoPandas join, maps, charts, results.json.

## Run steps

```bash
# 1. Raw data (LEAD zip download is about 393 MB; set LEAD_ZIP to reuse)
python tools/pull_raw.py

# 2. dbt build and tests (dbt-duckdb in a venv)
python3 -m venv ~/.venvs/dbt
~/.venvs/dbt/bin/pip install dbt-duckdb duckdb
cd dbt && DBT_PROFILES_DIR=. ~/.venvs/dbt/bin/dbt build
DBT_PROFILES_DIR=. ~/.venvs/dbt/bin/dbt docs generate
cp target/index.html ../story-assets/dbt-docs.html
cd ..

# 3. Export the mart, then render maps and results
~/.venvs/dbt/bin/python -c "import duckdb; c=duckdb.connect('data/weatherization.duckdb', read_only=True); c.sql(\"copy mart_tract_priority to 'data/mart_tract_priority.csv' (header)\")"
python tools/make_assets.py   # needs geopandas, matplotlib, pandas
```

Verified 2026-12-24: dbt build PASS=26 (6 models, 20 tests, 0 warnings),
docs generated, 248 tracts in the mart, story assets rendered from the
mart, zero em dashes in user-facing text.

## What publishing would expose

Everything here is public data and derived tract-level aggregates. No
household-level records, no employer data. Publishing would expose: the
story page and images, results.json, the tract mart CSV, the dbt project
and generated docs, and the raw extracts in data/raw/ (27 MB LEAD extract
plus TIGER zips) if the whole folder were pushed. Recommend publishing the
story, assets, results, mart CSV, tools, and dbt models, and leaving
data/raw/ and the DuckDB file out of the repo since pull_raw.py recreates
them.
