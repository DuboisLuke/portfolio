-- =====================================================================
-- 02_staging_views.sql
-- Typed, cleaned, deduplicated staging views over the raw tables.
--
-- Two Snowflake idioms do the work here:
--   * TRY_TO_* casts, so one bad value becomes NULL instead of failing
--     the whole query (the tests in 07_tests.sql then catch it).
--   * QUALIFY with ROW_NUMBER() to keep the latest load of each
--     natural key. The seeds deliberately contain a duplicate county
--     row and a duplicate event with a revised loss estimate; the row
--     with the greatest loaded_at wins.
-- =====================================================================

use role sysadmin;
use warehouse demo_wh;
use database county_demo;
use schema staging;

create or replace view stg_counties as
select
    trim(county_id)                 as county_id,
    trim(county_name)               as county_name,
    upper(trim(state_code))         as state_code,
    try_to_number(population)::int  as population,
    try_to_timestamp_ntz(loaded_at) as loaded_at
from raw.raw_counties
where nullif(trim(county_id), '') is not null
qualify row_number() over (
            partition by trim(county_id)
            order by try_to_timestamp_ntz(loaded_at) desc
        ) = 1;

create or replace view stg_hazard_events as
select
    trim(event_id)                              as event_id,
    trim(county_id)                             as county_id,
    lower(trim(hazard_type))                    as hazard_type,
    try_to_date(event_date)                     as event_date,
    coalesce(try_to_number(estimated_loss_usd), 0)::number(14, 2)
                                                as estimated_loss_usd,
    try_to_timestamp_ntz(loaded_at)             as loaded_at
from raw.raw_hazard_events
where nullif(trim(event_id), '') is not null
qualify row_number() over (
            partition by trim(event_id)
            order by try_to_timestamp_ntz(loaded_at) desc
        ) = 1;

create or replace view stg_water_use as
select
    trim(county_id)                    as county_id,
    try_to_number(report_year)::int    as report_year,
    try_to_number(total_use_mgal)      as total_use_mgal,
    try_to_number(capacity_mgal)       as capacity_mgal,
    try_to_timestamp_ntz(loaded_at)    as loaded_at
from raw.raw_water_use
where nullif(trim(county_id), '') is not null
qualify row_number() over (
            partition by trim(county_id), try_to_number(report_year)
            order by try_to_timestamp_ntz(loaded_at) desc
        ) = 1;

-- Spot checks: 10 counties (duplicate removed), 35 events (E900 kept
-- once, at the revised 1,410,000 loss), 30 water rows.
select 'stg_counties'      as view_name, count(*) as rows_out from stg_counties
union all
select 'stg_hazard_events', count(*) from stg_hazard_events
union all
select 'stg_water_use',     count(*) from stg_water_use;

select event_id, county_id, hazard_type, event_date, estimated_loss_usd
from stg_hazard_events
where event_id in ('E900', 'E901')
order by event_id;
