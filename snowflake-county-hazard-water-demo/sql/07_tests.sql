-- =====================================================================
-- 07_tests.sql
-- Data quality assertions. Every test must report 0 failures.
--
-- Run after 04_mart.sql (and again after the incremental load in
-- 05_stream_task.sql and the recovery in 06_clone_time_travel.sql).
-- The final scripting block raises an error if anything fails, so the
-- file can gate a pipeline instead of relying on eyeballs.
-- =====================================================================

use role sysadmin;
use warehouse demo_wh;
use database county_demo;

-- Human-readable report first.
with tests as (
    select 'dim_county: duplicate county_id' as test_name, count(*) as failures
    from (select county_id from analytics.dim_county
          group by county_id having count(*) > 1)
    union all
    select 'dim_county: null key or name', count(*)
    from analytics.dim_county
    where county_id is null or county_name is null or state_code is null
    union all
    select 'dim_county: non-positive population', count(*)
    from analytics.dim_county
    where population is null or population <= 0
    union all
    select 'fct_hazard_events: duplicate event_id', count(*)
    from (select event_id from analytics.fct_hazard_events
          group by event_id having count(*) > 1)
    union all
    select 'fct_hazard_events: null key or date', count(*)
    from analytics.fct_hazard_events
    where event_id is null or county_id is null or event_date is null
    union all
    select 'fct_hazard_events: negative loss', count(*)
    from analytics.fct_hazard_events
    where estimated_loss_usd < 0
    union all
    select 'fct_hazard_events: county missing from dim', count(*)
    from analytics.fct_hazard_events f
    left join analytics.dim_county d on d.county_id = f.county_id
    where d.county_id is null
    union all
    select 'fct_hazard_events: unknown hazard_type', count(*)
    from analytics.fct_hazard_events
    where hazard_type not in
        ('flood', 'wildfire', 'drought', 'winter_storm', 'heat', 'earthquake')
    union all
    select 'mart: duplicate county-year grain', count(*)
    from (select county_id, report_year
          from analytics.mart_county_year_risk
          group by county_id, report_year having count(*) > 1)
    union all
    select 'mart: invalid risk_band', count(*)
    from analytics.mart_county_year_risk
    where risk_band not in ('low', 'moderate', 'high')
    union all
    select 'mart: use exceeds capacity', count(*)
    from analytics.mart_county_year_risk
    where total_use_mgal > capacity_mgal
    union all
    select 'mart: negative or null measures', count(*)
    from analytics.mart_county_year_risk
    where event_count < 0 or total_loss_usd < 0
       or water_gal_per_capita is null or water_gal_per_capita <= 0
)
select test_name, failures,
       case when failures = 0 then 'PASS' else 'FAIL' end as result
from tests
order by result desc, test_name;

-- Same checks as a hard gate: raises if any test fails.
declare
    failure_count int;
    test_exception exception (-20001, 'Data quality tests failed; see report above.');
begin
    select sum(failures) into :failure_count
    from (
        select count(*) as failures from (
            select county_id from analytics.dim_county
            group by county_id having count(*) > 1)
        union all
        select count(*) from analytics.dim_county
        where county_id is null or population is null or population <= 0
        union all
        select count(*) from (
            select event_id from analytics.fct_hazard_events
            group by event_id having count(*) > 1)
        union all
        select count(*) from analytics.fct_hazard_events
        where event_id is null or county_id is null
           or event_date is null or estimated_loss_usd < 0
        union all
        select count(*) from analytics.fct_hazard_events f
        left join analytics.dim_county d on d.county_id = f.county_id
        where d.county_id is null
        union all
        select count(*) from (
            select county_id, report_year
            from analytics.mart_county_year_risk
            group by county_id, report_year having count(*) > 1)
        union all
        select count(*) from analytics.mart_county_year_risk
        where risk_band not in ('low', 'moderate', 'high')
           or total_use_mgal > capacity_mgal
    );
    if (failure_count > 0) then
        raise test_exception;
    end if;
    return 'All data quality tests passed.';
end;
