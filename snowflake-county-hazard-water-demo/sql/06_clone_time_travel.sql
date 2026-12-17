-- =====================================================================
-- 06_clone_time_travel.sql
-- Zero-copy cloning and Time Travel, the two Snowflake features that
-- make dev environments and bad-load recovery cheap.
--
-- Zero-copy clone: a metadata-only copy that shares storage with the
-- source until either side changes. Cloning the whole ANALYTICS schema
-- gives an instant dev sandbox; cloning one table gives a pre-change
-- backup that costs nothing until rows diverge.
--
-- Time Travel: query a table as it was at an earlier timestamp, and
-- restore it by cloning from that point. Retention here is the trial
-- default (1 day); production tables can set DATA_RETENTION_TIME_IN_DAYS
-- up to 90 on Enterprise edition.
-- =====================================================================

use role sysadmin;
use warehouse demo_wh;
use database county_demo;

-- ---------------------------------------------------------------------
-- 1. Zero-copy clone: instant dev copy of the analytics schema.
-- ---------------------------------------------------------------------
create or replace schema analytics_dev
    clone analytics
    comment = 'Zero-copy dev clone of ANALYTICS (demo)';

-- Same rows, no extra storage until something changes on either side.
select 'analytics.fct_hazard_events'     as object_name, count(*) as rows_out
from analytics.fct_hazard_events
union all
select 'analytics_dev.fct_hazard_events', count(*)
from analytics_dev.fct_hazard_events;

-- ---------------------------------------------------------------------
-- 2. Time Travel: simulate a bad load, then look back and recover.
-- ---------------------------------------------------------------------
-- Remember the moment before the "accident" (run these in one session;
-- if you run the script statement by statement, note the timestamp).
set before_bad_load = current_timestamp();

-- The accident: a fat-fingered update zeroes every loss estimate.
update analytics.fct_hazard_events
set estimated_loss_usd = 0;

select sum(estimated_loss_usd) as total_loss_after_bad_update
from analytics.fct_hazard_events;   -- 0.00, oops

-- Look back at the table as it was before the update.
select sum(estimated_loss_usd) as total_loss_before_bad_update
from analytics.fct_hazard_events
at (timestamp => $before_bad_load);

-- Row-level diff between then and now, if you want to see the damage.
select event_id, estimated_loss_usd as loss_now
from analytics.fct_hazard_events
where event_id = 'E900'
union all
select event_id, estimated_loss_usd
from analytics.fct_hazard_events
at (timestamp => $before_bad_load)
where event_id = 'E900';

-- Recover: clone the table from the pre-accident timestamp into a
-- restore table, verify it, then swap it into place. SWAP is atomic,
-- so readers never see a half-restored table. The damaged table ends
-- up in fct_hazard_events_bad and can be dropped once verified.
create or replace table analytics.fct_hazard_events_restore
    clone analytics.fct_hazard_events
    at (timestamp => $before_bad_load);

select count(*) as restored_rows, sum(estimated_loss_usd) as restored_total_loss
from analytics.fct_hazard_events_restore;

alter table analytics.fct_hazard_events
    swap with analytics.fct_hazard_events_restore;

-- fct_hazard_events is healthy again; the zeroed copy sits in
-- fct_hazard_events_restore for inspection. Drop it when satisfied.
select event_id, estimated_loss_usd
from analytics.fct_hazard_events
where event_id = 'E900';

drop table if exists analytics.fct_hazard_events_restore;

-- ---------------------------------------------------------------------
-- 3. UNDROP: the other half of accidental-change insurance.
-- ---------------------------------------------------------------------
-- drop table analytics.dim_county;          -- do not run for real
-- undrop table analytics.dim_county;        -- brings it straight back
--
-- Cleanup when done experimenting:
-- drop schema if exists analytics_dev;
