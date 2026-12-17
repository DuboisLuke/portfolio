# County hazard and water warehouse: a Snowflake portfolio demo

A small end-to-end warehouse build in Snowflake: staged CSV loads,
cleaned staging views, a county dimension, a hazard event fact table,
a BI-ready county-year mart, incremental loading with a stream and
task, zero-copy cloning, Time Travel recovery, data quality tests, and
least-privilege grants for the BI layer.

The subject matter is county hazard events and water use/capacity,
which mirrors my background in emergency-management GIS (Utah Division
of Emergency Management) and water planning dashboards (the ISC Water
Planning Dashboard for New Mexico). All data in this repo is synthetic:
fictional counties, invented events, invented water numbers. No real
statistics, client data, or personal data are included or claimed.

## Honest framing

I built this to practice after completing DataCamp's Associate Data
Engineer in Snowflake credential in December 2026. It is a portfolio
demo, not production Snowflake experience. It shows warehouse modeling,
SQL transformations, incremental loading patterns, and data testing on
a small dataset. It does not show production administration, cost
management at scale, or dbt, and I describe it that way when I share
it. My production warehouse and BI experience is Power BI on Amazon
Redshift; this project is how I am closing the Snowflake gap.

## Architecture

```
data/*.csv
    |  upload to internal stage, COPY INTO (01_load_raw.sql)
    v
RAW schema        raw_counties, raw_hazard_events, raw_water_use
    |  typed + cleaned + deduplicated views (02_staging_views.sql)
    v
STAGING schema    stg_counties, stg_hazard_events, stg_water_use
    |  dimension + fact (03_dim_fact.sql)
    v
ANALYTICS schema  dim_county, fct_hazard_events
                  mart_county_year_risk  <- the only object BI_READER sees
```

Incremental path: new files land in `raw_hazard_events`, a stream
captures the changes, and a task MERGEs them into `fct_hazard_events`
(`05_stream_task.sql`). The mart is a view, so merged events appear in
it immediately.

The seed data contains deliberate mess so the cleaning logic has
something to prove: a duplicate county row with a stale population, a
duplicate event (`E900`) whose loss estimate was revised in a later
load, padded and mixed-case values (`" Flood "`, `"WILDFIRE"`), and one
event with a missing loss estimate. Staging trims, normalizes case,
casts safely with `TRY_TO_*`, and keeps the latest load of each natural
key with `QUALIFY ROW_NUMBER()`.

## Repository layout

| Path | What it is |
|---|---|
| `sql/00_setup.sql` | Warehouse (X-Small, 60s auto-suspend), database, RAW/STAGING/ANALYTICS schemas, CSV file format, internal stage |
| `sql/01_load_raw.sql` | Raw landing tables (all VARCHAR) and `COPY INTO` loads with strict error handling |
| `sql/02_staging_views.sql` | Typed, cleaned, deduplicated staging views; `QUALIFY` latest-record logic |
| `sql/03_dim_fact.sql` | `dim_county` and `fct_hazard_events` with primary keys |
| `sql/04_mart.sql` | `mart_county_year_risk`: county-year event counts, losses, loss per capita, water use per capita, capacity utilization, risk band |
| `sql/05_stream_task.sql` | Stream on the raw events table plus a task that MERGEs new/revised events into the fact table |
| `sql/06_clone_time_travel.sql` | Zero-copy clone of the analytics schema; simulated bad update recovered with Time Travel and an atomic table swap |
| `sql/07_tests.sql` | 12 data quality assertions, plus a scripting block that raises an error if any fail |
| `sql/08_grants_bi_role.sql` | `BI_READER` role: warehouse use plus SELECT on the mart only, no access to RAW or STAGING |
| `sql/99_cleanup.sql` | Optional teardown of everything the demo created |
| `data/raw_counties.csv` | 11 rows: 10 fictional counties plus one deliberate duplicate |
| `data/raw_hazard_events.csv` | 36 synthetic hazard events, 2023 to 2025, including the deliberate mess described above |
| `data/raw_water_use.csv` | 30 rows: water use and capacity per county per year, 2023 to 2025 |
| `data/incremental/raw_hazard_events_batch2.csv` | Incremental batch: 3 new events and 1 revision of `E900`, for the stream/task demo |
| `run_local.py` | SQLite mirror of the model logic, merge, and tests; verifies everything without a Snowflake account |

## How to run it in a Snowflake trial account

You need a Snowflake trial account (the free 30-day trial with $400 in
credits is far more than this demo uses; the whole run costs a few
cents of X-Small warehouse time). Nothing here needs a paid edition.

1. **Sign in** to Snowsight as the trial admin user and open a SQL
   worksheet (Worksheets, then the + button).
2. **Run `sql/00_setup.sql`.** Paste the whole file and run all
   statements. It creates the `DEMO_WH` warehouse, the `COUNTY_DEMO`
   database with RAW, STAGING, and ANALYTICS schemas, the CSV file
   format, and the internal stage `RAW.SEED_STAGE`.
3. **Upload the seed CSVs to the stage.** In Snowsight: Data, then
   Databases, then COUNTY_DEMO, then RAW, then Stages, then
   SEED_STAGE, then "+ Files". Upload the three files from `data/`
   (`raw_counties.csv`, `raw_hazard_events.csv`, `raw_water_use.csv`).
   If you prefer SnowSQL, the equivalent `PUT` commands are in the
   header of `01_load_raw.sql`. Note that `PUT` does not run inside
   Snowsight worksheets, which is why the upload step is separate.
4. **Run `sql/01_load_raw.sql`.** It creates the raw tables and loads
   them with `COPY INTO`. The load check at the end should show 11,
   36, and 30 rows.
5. **Run `sql/02_staging_views.sql`, then `sql/03_dim_fact.sql`, then
   `sql/04_mart.sql`.** Staging should show 10, 35, and 30 rows (the
   duplicates are gone, `E900` kept once at its revised loss). The
   mart query at the end of `04` prints the latest year ranked by
   total loss.
6. **Run `sql/07_tests.sql`.** All 12 tests should report PASS, and
   the final block returns "All data quality tests passed."
7. **Try the incremental load (`sql/05_stream_task.sql`).** Run the
   script first; it creates the stream and the task (suspended, so it
   costs nothing). Then upload
   `data/incremental/raw_hazard_events_batch2.csv` to the stage the
   same way as step 3, and run the commented "Try it" section at the
   bottom of the script: `COPY INTO` the batch, check
   `SYSTEM$STREAM_HAS_DATA`, then `EXECUTE TASK` to run the merge
   once. The fact table should go from 35 to 38 rows, with `E900`
   updated to the revised 1,525,000 loss. The script also shows how
   to resume the task on its 5-minute schedule instead; suspend it
   again afterward so it never touches trial credits while idle.
8. **Try clone and Time Travel (`sql/06_clone_time_travel.sql`).**
   Run it top to bottom in one session. It clones the ANALYTICS
   schema as `ANALYTICS_DEV` (zero-copy), simulates a bad update that
   zeroes every loss estimate, queries the table as it was before the
   update with `AT (TIMESTAMP => ...)`, and restores it by cloning
   from that timestamp and swapping tables atomically. Re-run
   `07_tests.sql` afterward to confirm the recovery.
9. **Optional: `sql/08_grants_bi_role.sql`** creates the `BI_READER`
   role with SELECT on the mart only. Uncomment the grant at the
   bottom with your trial username to test that the mart is readable
   and the raw tables are denied.
10. **Optional: `sql/99_cleanup.sql`** drops the database, warehouse,
    and role when you are done.

Order matters only where noted: `00` before everything, upload before
`01`, `01` to `04` in sequence, tests any time after `04`. Scripts are
safe to re-run; objects use `IF NOT EXISTS` or `CREATE OR REPLACE`,
and re-running `01` reloads the raw tables from the staged files.

## What each Snowflake feature demonstrates

- **Internal stage + file format + `COPY INTO`** (`00`, `01`): the
  standard file-loading path, with explicit `ON_ERROR` behavior
  instead of silent partial loads.
- **Layered schemas** (`00`): RAW lands files unmodified, STAGING
  cleans, ANALYTICS is the only layer downstream tools touch.
- **`TRY_TO_*` casts and `QUALIFY`** (`02`): safe typing that turns
  bad values into NULLs for tests to catch, and latest-record-per-key
  deduplication without a self-join.
- **Dimension/fact/mart modeling** (`03`, `04`): a conformed county
  dimension, an event-grain fact table, and a county-year mart shaped
  for a BI tool, including per-capita and capacity-utilization
  measures and a simple risk band.
- **Stream + task + MERGE** (`05`): change data capture on the raw
  table feeding an incremental upsert, so revised events update the
  fact row instead of duplicating it. The task's
  `WHEN SYSTEM$STREAM_HAS_DATA` clause means the warehouse only runs
  when there is work.
- **Zero-copy clone** (`06`): an instant dev copy of a schema that
  shares storage with the source until rows diverge.
- **Time Travel** (`06`): point-in-time queries and recovery from a
  bad update by cloning from a past timestamp and swapping tables,
  with no backup restore job.
- **Data tests as SQL assertions** (`07`): uniqueness, null, range,
  referential, and grain checks, plus a Snowflake scripting block
  that raises so the tests can gate a pipeline.
- **Role-based grants** (`08`): least-privilege BI access, mart only.
- **Warehouse auto-suspend** (`00`): cost hygiene, 60-second suspend
  on an X-Small warehouse.

## Verifying without Snowflake

`run_local.py` mirrors the staging, dimension, fact, mart, batch-2
merge, and all 12 tests in SQLite against the same seed CSVs:

```
python3 run_local.py
```

It prints row counts at each layer, confirms the `E900` deduplication
and merge revision, runs every test, and exits nonzero if anything
fails. The Snowflake-specific features (stage/COPY, stream/task,
clone, Time Travel, grants) have no SQLite equivalent and are verified
by running the scripts in a trial account as described above.

## What this proves, stated plainly

Warehouse modeling (staging, dimension, fact, mart), SQL
transformations, incremental loading patterns, Snowflake-specific
features (QUALIFY, streams, tasks, cloning, Time Travel), data
testing, and a BI-ready output table, in the subject matter I already
work in. It does not prove production Snowflake administration, cost
management at scale, or dbt. It is a credential plus a working demo
you can read and run.
