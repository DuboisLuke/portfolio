# Paid to Flood Again: flood mitigation prioritization in northeastern Pennsylvania

Personal portfolio project by Luke Dubois.

Question: where have paid NFIP flood claims concentrated again and
again in Lackawanna, Luzerne, and Wyoming counties, PA, how much sits
inside versus outside FEMA's mapped Special Flood Hazard Area, who
lives in those tracts today, and which mitigation family should be
screened first in each priority tract so money prevents payouts
instead of funding repeated recovery?

## Data (all public)

- OpenFEMA NFIP Redacted Claims v3 API,
  https://www.fema.gov/api/open/v3/NfipClaims, as of 2026-11-16.
  Paginated at 1,000 rows with $inlinecount reconciliation per
  county: Lackawanna 1,369, Luzerne 4,147, Wyoming 1,189 rows.
  This product uses the Federal Emergency Management Agency's
  OpenFEMA API, but is not endorsed by FEMA.
- FEMA National Flood Hazard Layer, flood hazard zones, via the
  PASDA Pennsylvania mirror (layer vintage 202610), because
  hazards.fema.gov was unreachable from the build machine. SFHA
  polygons only, geometry generalized with maxAllowableOffset
  0.00005 degrees (about 5 m) for reliable paging.
- ACS 2024 5-year table-based summary files: population, median
  income, tenure, year built, median home value, poverty.
- TIGER/Line 2024 tracts and places; Census 2010-to-2020 tract
  relationship file for allocating older-vintage claim tracts.

## Method

1. `tools/pull_raw.py` pulls raw data to `data/raw/` (not committed
   if published; the script recreates it).
2. `tools/analysis.py` builds staging (paid claims), modeled
   (tract by decade), and mart (tract priority) Parquet layers.
   Claims aggregate by the dataset's own censusGeoid truncated to
   tract. Rounded coordinates are never selected or joined.
   Older-vintage tracts allocate to 2020 tracts by relationship
   file land-area weights, so some claim counts are fractional.
3. `pipeline/run_pipeline.py` runs 11 DuckDB tests over the layers,
   including reconciliation of modeled and mart totals back to
   staging. All 11 pass.
4. Priority score: percentile ranks, payout per housing unit 30,
   claims per 1,000 units 25, distinct loss years 15, SFHA land
   share 15, vulnerability (poverty, renter, pre-1960) 15.
5. Mitigation archetype per tract by transparent rules in order:
   drainage (half or more of rated paid claims outside SFHA),
   buyout (repeat years, high payout per claim, below-median home
   value), insurance outreach (large SFHA, few claims),
   floodproofing (median water depth at most 1 ft), else elevation.

## Caveats

Claims measure insured loss, not flood risk. Low claims can mean low
insurance uptake. Screening only, not engineering design; parcel,
first-floor elevation, and benefit-cost work is the next step.
Dollars nominal, 1978 to 2026. 334 paid claims have no usable tract;
they are in the overall paid total only, outside the tract ranking.

## Files

- `story.html`, `story-assets/` maps and charts, card image
- `results.json` headline findings
- `data/mart_tract_priority.csv` ranked tract table
- `tools/pull_raw.py`, `tools/analysis.py`, `tools/make_assets.py`
- `pipeline/run_pipeline.py`, `pipeline/test_results.json`
