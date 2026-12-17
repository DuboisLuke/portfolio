-- =====================================================================
-- 04_mart.sql
-- BI-ready county-year mart: hazard event counts and losses joined to
-- water use and capacity. This is the table a Power BI dashboard would
-- sit on, and the only table the BI_READER role in 08_grants_bi_role.sql
-- can see.
--
-- Grain: one row per county per report year (30 rows from the seeds).
-- The mart is a view over the fact/dimension/staging tables so the
-- incremental task's MERGEs show up immediately with no rebuild step.
-- At production scale this would usually be a table refreshed by the
-- same task; the view keeps the demo honest and simple.
-- =====================================================================

use role sysadmin;
use warehouse demo_wh;
use database county_demo;
use schema analytics;

create or replace view mart_county_year_risk
    comment = 'County-year hazard loss and water use mart (synthetic demo data)'
as
with events as (
    select
        county_id,
        year(event_date)        as event_year,
        count(*)                as event_count,
        count(distinct hazard_type) as hazard_types,
        sum(estimated_loss_usd) as total_loss_usd,
        max(estimated_loss_usd) as largest_event_loss_usd
    from fct_hazard_events
    group by county_id, year(event_date)
)
select
    c.county_id,
    c.county_name,
    c.state_code,
    c.population,
    w.report_year,
    coalesce(e.event_count, 0)              as event_count,
    coalesce(e.hazard_types, 0)             as hazard_types,
    coalesce(e.total_loss_usd, 0)           as total_loss_usd,
    coalesce(e.largest_event_loss_usd, 0)   as largest_event_loss_usd,
    round(coalesce(e.total_loss_usd, 0) / nullif(c.population, 0), 2)
                                            as loss_per_capita_usd,
    w.total_use_mgal,
    w.capacity_mgal,
    round(w.total_use_mgal * 1000000 / nullif(c.population, 0), 1)
                                            as water_gal_per_capita,
    round(100 * w.total_use_mgal / nullif(w.capacity_mgal, 0), 1)
                                            as capacity_utilization_pct,
    case
        when coalesce(e.total_loss_usd, 0) >= 1000000 then 'high'
        when coalesce(e.total_loss_usd, 0) >= 100000  then 'moderate'
        else 'low'
    end                                     as risk_band
from dim_county c
join staging.stg_water_use w
  on w.county_id = c.county_id
left join events e
  on e.county_id  = c.county_id
 and e.event_year = w.report_year;

-- The dashboard query: latest year, worst losses first.
select county_name, state_code, report_year, event_count,
       total_loss_usd, loss_per_capita_usd,
       water_gal_per_capita, capacity_utilization_pct, risk_band
from mart_county_year_risk
where report_year = (select max(report_year) from mart_county_year_risk)
order by total_loss_usd desc;
