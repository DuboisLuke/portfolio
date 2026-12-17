"""Run the demo model logic locally on the synthetic seeds (SQLite mirror).

Verifies staging -> dim/fact -> mart -> incremental merge -> tests end to
end without a Snowflake account. The Snowflake SQL lives in sql/; this
runner mirrors its logic (QUALIFY dedupe becomes a ROW_NUMBER window
filter, the stream/task MERGE becomes an upsert of the batch-2 file).

Usage: python3 run_local.py
Exit code 0 means every data test passed.
"""
import csv
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).parent
con = sqlite3.connect(":memory:")
cur = con.cursor()


def load_csv(table, path):
    rows = list(csv.DictReader(open(path, newline="")))
    cols = list(rows[0])
    cur.execute(f"create table {table} ({', '.join(c + ' text' for c in cols)})")
    cur.executemany(
        f"insert into {table} values ({', '.join('?' * len(cols))})",
        [[(r[c] if r[c] != "" else None) for c in cols] for r in rows],
    )
    return len(rows)


for table in ("raw_counties", "raw_hazard_events", "raw_water_use"):
    n = load_csv(table, HERE / "data" / f"{table}.csv")
    print(f"loaded {table}: {n} rows")

# --- Staging: typed, cleaned, latest-load-wins dedupe (mirrors 02) ---
cur.executescript(
    """
    create view stg_counties as
    select county_id, county_name, state_code, population, loaded_at from (
        select trim(county_id) county_id, trim(county_name) county_name,
               upper(trim(state_code)) state_code,
               cast(population as integer) population, loaded_at,
               row_number() over (partition by trim(county_id)
                                  order by loaded_at desc) rn
        from raw_counties
        where nullif(trim(county_id), '') is not null
    ) where rn = 1;

    create view stg_hazard_events as
    select event_id, county_id, hazard_type, event_date,
           estimated_loss_usd, loaded_at from (
        select trim(event_id) event_id, trim(county_id) county_id,
               lower(trim(hazard_type)) hazard_type, event_date,
               coalesce(cast(estimated_loss_usd as real), 0) estimated_loss_usd,
               loaded_at,
               row_number() over (partition by trim(event_id)
                                  order by loaded_at desc) rn
        from raw_hazard_events
        where nullif(trim(event_id), '') is not null
    ) where rn = 1;

    create view stg_water_use as
    select county_id, report_year, total_use_mgal, capacity_mgal, loaded_at from (
        select trim(county_id) county_id,
               cast(report_year as integer) report_year,
               cast(total_use_mgal as real) total_use_mgal,
               cast(capacity_mgal as real) capacity_mgal, loaded_at,
               row_number() over (partition by trim(county_id),
                                      cast(report_year as integer)
                                  order by loaded_at desc) rn
        from raw_water_use
        where nullif(trim(county_id), '') is not null
    ) where rn = 1;

    -- --- Dimension and fact (mirrors 03) ---
    create table dim_county as
    select county_id, county_name, state_code, population from stg_counties;

    create table fct_hazard_events as
    select event_id, county_id, hazard_type, event_date,
           estimated_loss_usd, loaded_at
    from stg_hazard_events;

    -- --- Mart (mirrors 04) ---
    create view mart_county_year_risk as
    with events as (
        select county_id,
               cast(strftime('%Y', event_date) as integer) event_year,
               count(*) event_count,
               count(distinct hazard_type) hazard_types,
               sum(estimated_loss_usd) total_loss_usd,
               max(estimated_loss_usd) largest_event_loss_usd
        from fct_hazard_events
        group by county_id, event_year
    )
    select c.county_id, c.county_name, c.state_code, c.population,
           w.report_year,
           coalesce(e.event_count, 0) event_count,
           coalesce(e.hazard_types, 0) hazard_types,
           coalesce(e.total_loss_usd, 0) total_loss_usd,
           coalesce(e.largest_event_loss_usd, 0) largest_event_loss_usd,
           round(coalesce(e.total_loss_usd, 0) / nullif(c.population, 0), 2)
               loss_per_capita_usd,
           w.total_use_mgal, w.capacity_mgal,
           round(w.total_use_mgal * 1000000 / nullif(c.population, 0), 1)
               water_gal_per_capita,
           round(100.0 * w.total_use_mgal / nullif(w.capacity_mgal, 0), 1)
               capacity_utilization_pct,
           case when coalesce(e.total_loss_usd, 0) >= 1000000 then 'high'
                when coalesce(e.total_loss_usd, 0) >= 100000 then 'moderate'
                else 'low' end risk_band
    from dim_county c
    join stg_water_use w on w.county_id = c.county_id
    left join events e on e.county_id = c.county_id
                      and e.event_year = w.report_year;
    """
)

for name in ("stg_counties", "stg_hazard_events", "stg_water_use",
             "dim_county", "fct_hazard_events", "mart_county_year_risk"):
    n = cur.execute(f"select count(*) from {name}").fetchone()[0]
    print(f"{name}: {n} rows")

e900 = cur.execute(
    "select estimated_loss_usd from fct_hazard_events where event_id = 'E900'"
).fetchone()[0]
print(f"E900 after dedupe (revised loss wins): {e900:,.0f}")
assert e900 == 1410000

# --- Incremental merge simulation (mirrors 05 stream + task) ---
load_csv("batch2", HERE / "data" / "incremental" / "raw_hazard_events_batch2.csv")
cur.executescript(
    """
    create temp table batch2_clean as
    select event_id, county_id, hazard_type, event_date,
           estimated_loss_usd, loaded_at from (
        select trim(event_id) event_id, trim(county_id) county_id,
               lower(trim(hazard_type)) hazard_type, event_date,
               coalesce(cast(estimated_loss_usd as real), 0) estimated_loss_usd,
               loaded_at,
               row_number() over (partition by trim(event_id)
                                  order by loaded_at desc) rn
        from batch2
        where nullif(trim(event_id), '') is not null
    ) where rn = 1;

    -- MERGE ... WHEN MATCHED AND src.loaded_at > tgt.loaded_at THEN UPDATE
    update fct_hazard_events
    set county_id = (select county_id from batch2_clean b
                     where b.event_id = fct_hazard_events.event_id),
        hazard_type = (select hazard_type from batch2_clean b
                       where b.event_id = fct_hazard_events.event_id),
        event_date = (select event_date from batch2_clean b
                      where b.event_id = fct_hazard_events.event_id),
        estimated_loss_usd = (select estimated_loss_usd from batch2_clean b
                              where b.event_id = fct_hazard_events.event_id),
        loaded_at = (select loaded_at from batch2_clean b
                     where b.event_id = fct_hazard_events.event_id)
    where event_id in (select event_id from batch2_clean)
      and loaded_at < (select loaded_at from batch2_clean b
                       where b.event_id = fct_hazard_events.event_id);

    -- MERGE ... WHEN NOT MATCHED THEN INSERT
    insert into fct_hazard_events
    select * from batch2_clean
    where event_id not in (select event_id from fct_hazard_events);
    """
)
n = cur.execute("select count(*) from fct_hazard_events").fetchone()[0]
e900 = cur.execute(
    "select estimated_loss_usd from fct_hazard_events where event_id = 'E900'"
).fetchone()[0]
print(f"after batch-2 merge: fct_hazard_events {n} rows, E900 = {e900:,.0f}")
assert n == 38 and e900 == 1525000

# --- Data tests (mirror 07_tests.sql) ---
TESTS = {
    "dim_county: duplicate county_id":
        "select count(*) from (select county_id from dim_county group by county_id having count(*) > 1)",
    "dim_county: null key or name":
        "select count(*) from dim_county where county_id is null or county_name is null or state_code is null",
    "dim_county: non-positive population":
        "select count(*) from dim_county where population is null or population <= 0",
    "fct_hazard_events: duplicate event_id":
        "select count(*) from (select event_id from fct_hazard_events group by event_id having count(*) > 1)",
    "fct_hazard_events: null key or date":
        "select count(*) from fct_hazard_events where event_id is null or county_id is null or event_date is null",
    "fct_hazard_events: negative loss":
        "select count(*) from fct_hazard_events where estimated_loss_usd < 0",
    "fct_hazard_events: county missing from dim":
        "select count(*) from fct_hazard_events f left join dim_county d on d.county_id = f.county_id where d.county_id is null",
    "fct_hazard_events: unknown hazard_type":
        "select count(*) from fct_hazard_events where hazard_type not in ('flood','wildfire','drought','winter_storm','heat','earthquake')",
    "mart: duplicate county-year grain":
        "select count(*) from (select county_id, report_year from mart_county_year_risk group by county_id, report_year having count(*) > 1)",
    "mart: invalid risk_band":
        "select count(*) from mart_county_year_risk where risk_band not in ('low','moderate','high')",
    "mart: use exceeds capacity":
        "select count(*) from mart_county_year_risk where total_use_mgal > capacity_mgal",
    "mart: negative or null measures":
        "select count(*) from mart_county_year_risk where event_count < 0 or total_loss_usd < 0 or water_gal_per_capita is null or water_gal_per_capita <= 0",
}

print()
failed = 0
for name, sql in TESTS.items():
    failures = cur.execute(sql).fetchone()[0]
    status = "PASS" if failures == 0 else "FAIL"
    failed += failures > 0
    print(f"[{status}] {name}: {failures} failures")

print("\nmart_county_year_risk (latest year, worst losses first):")
for row in cur.execute(
    "select county_name, state_code, report_year, event_count, "
    "total_loss_usd, loss_per_capita_usd, water_gal_per_capita, "
    "capacity_utilization_pct, risk_band "
    "from mart_county_year_risk "
    "where report_year = (select max(report_year) from mart_county_year_risk) "
    "order by total_loss_usd desc"
):
    print(" ", row)

if failed:
    print(f"\n{failed} test(s) FAILED.")
    sys.exit(1)
print(f"\nAll {len(TESTS)} tests passed.")
