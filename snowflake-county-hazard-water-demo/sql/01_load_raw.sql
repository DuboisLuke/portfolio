-- =====================================================================
-- 01_load_raw.sql
-- Create the raw landing tables and COPY INTO them from the stage.
--
-- Prerequisite: the three seed CSVs from ../data are on @raw.seed_stage
-- (README step 3). If you use SnowSQL instead of the Snowsight upload
-- UI, run these PUT commands from the project root first (PUT does not
-- run inside Snowsight worksheets):
--
--   PUT file://data/raw_counties.csv      @county_demo.raw.seed_stage auto_compress=true;
--   PUT file://data/raw_hazard_events.csv @county_demo.raw.seed_stage auto_compress=true;
--   PUT file://data/raw_water_use.csv     @county_demo.raw.seed_stage auto_compress=true;
--
-- Raw tables keep every column as VARCHAR on purpose: the raw layer is
-- a faithful copy of the file, and all typing/cleaning happens in the
-- staging views where it is visible and testable. loaded_at comes from
-- the file so the deduplication logic is deterministic and rerunnable.
-- =====================================================================

use role sysadmin;
use warehouse demo_wh;
use database county_demo;
use schema raw;

list @seed_stage;

create or replace table raw_counties (
    county_id   varchar,
    county_name varchar,
    state_code  varchar,
    population  varchar,
    loaded_at   varchar
);

create or replace table raw_hazard_events (
    event_id           varchar,
    county_id          varchar,
    hazard_type        varchar,
    event_date         varchar,
    estimated_loss_usd varchar,
    loaded_at          varchar
);

create or replace table raw_water_use (
    county_id      varchar,
    report_year    varchar,
    total_use_mgal varchar,
    capacity_mgal  varchar,
    loaded_at      varchar
);

-- COPY INTO with explicit error handling. ON_ERROR = 'ABORT_STATEMENT'
-- is the strict choice for seeds: a malformed file fails loudly instead
-- of silently landing partial data. PURGE is left off so the staged
-- files survive for re-runs during the demo.
copy into raw_counties
    from @seed_stage/raw_counties.csv
    file_format = (format_name = csv_format)
    on_error    = 'abort_statement';

copy into raw_hazard_events
    from @seed_stage/raw_hazard_events.csv
    file_format = (format_name = csv_format)
    on_error    = 'abort_statement';

copy into raw_water_use
    from @seed_stage/raw_water_use.csv
    file_format = (format_name = csv_format)
    on_error    = 'abort_statement';

-- Load check: expected 11 counties (one deliberate duplicate),
-- 36 hazard events (one duplicate id, one null loss), 30 water rows.
select 'raw_counties'      as table_name, count(*) as rows_loaded from raw_counties
union all
select 'raw_hazard_events', count(*) from raw_hazard_events
union all
select 'raw_water_use',     count(*) from raw_water_use;

-- Peek at the deliberate mess the staging layer has to clean up:
-- duplicate event E900 with a revised loss, padded/mixed-case values,
-- and a missing loss estimate.
select *
from raw_hazard_events
where trim(event_id) in ('E900', 'E901')
order by event_id, loaded_at;
