-- =====================================================================
-- 03_dim_fact.sql
-- Conformed county dimension and event-grain hazard fact table.
--
-- The fact table is a real table (not a view) because the stream + task
-- in 05_stream_task.sql MERGEs incremental events into it. The
-- dimension is rebuilt from staging; at demo scale a full rebuild is
-- simpler and safer than incremental dimension maintenance.
-- =====================================================================

use role sysadmin;
use warehouse demo_wh;
use database county_demo;
use schema analytics;

create or replace table dim_county (
    county_id   varchar     not null,
    county_name varchar     not null,
    state_code  varchar(2)  not null,
    population  int,
    constraint pk_dim_county primary key (county_id)
)
comment = 'One row per county (synthetic demo data)';

insert into dim_county (county_id, county_name, state_code, population)
select county_id, county_name, state_code, population
from staging.stg_counties;

create or replace table fct_hazard_events (
    event_id           varchar        not null,
    county_id          varchar        not null,
    hazard_type        varchar        not null,
    event_date         date           not null,
    estimated_loss_usd number(14, 2)  not null,
    loaded_at          timestamp_ntz,
    constraint pk_fct_hazard_events primary key (event_id)
)
comment = 'One row per hazard event; MERGE target for the incremental task';

insert into fct_hazard_events
    (event_id, county_id, hazard_type, event_date, estimated_loss_usd, loaded_at)
select event_id, county_id, hazard_type, event_date, estimated_loss_usd, loaded_at
from staging.stg_hazard_events;

-- Expected: 10 dimension rows, 35 fact rows.
select 'dim_county'        as table_name, count(*) as rows_out from dim_county
union all
select 'fct_hazard_events', count(*) from fct_hazard_events;

select hazard_type, count(*) as events, sum(estimated_loss_usd) as total_loss_usd
from fct_hazard_events
group by hazard_type
order by total_loss_usd desc;
