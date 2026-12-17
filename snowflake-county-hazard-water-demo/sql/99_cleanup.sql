-- =====================================================================
-- 99_cleanup.sql
-- Optional teardown. Drops everything the demo created so the trial
-- account is left exactly as found. Nothing here runs automatically;
-- execute it only when you are done with the demo.
-- =====================================================================

use role accountadmin;

-- Suspend the task first so it cannot fire mid-teardown.
alter task if exists county_demo.analytics.merge_hazard_events_task suspend;

drop database  if exists county_demo;
drop warehouse if exists demo_wh;
drop role      if exists bi_reader;
