-- =====================================================================
-- 05_stream_task.sql
-- Incremental loading: a stream on the raw hazard table plus a task
-- that MERGEs new/changed events into the fact table.
--
-- How to demo it:
--   1. Run this script (creates the stream and the task, suspended).
--   2. Upload data/incremental/raw_hazard_events_batch2.csv to the
--      stage and run the COPY INTO in the "try it" section below.
--      The batch has 3 new events and 1 revision of event E900.
--   3. Run EXECUTE TASK (or resume the task and wait for the schedule).
--   4. Check the fact table: 38 rows, E900 at the revised 1,525,000.
--
-- Cost note: the task is created suspended and this script leaves it
-- suspended. A resumed task on a 5-minute schedule with
-- WHEN SYSTEM$STREAM_HAS_DATA only spins up the warehouse when the
-- stream actually has rows, but suspend it again after the demo so a
-- forgotten task never touches trial credits.
-- =====================================================================

use role sysadmin;
use warehouse demo_wh;
use database county_demo;

-- The stream tracks inserts/updates/deletes against the raw table from
-- this point forward. Existing rows are not replayed.
create or replace stream raw.raw_hazard_events_stream
    on table raw.raw_hazard_events
    comment = 'Change capture for incremental hazard event loads';

-- The task merges whatever the stream captured into the fact table.
-- The stream rows get the same cleaning and QUALIFY deduplication as
-- the staging view, so a revised event in a later batch updates the
-- fact row instead of duplicating it.
create or replace task analytics.merge_hazard_events_task
    warehouse = demo_wh
    schedule  = '5 minute'
    comment   = 'Merge streamed hazard events into fct_hazard_events'
    when system$stream_has_data('county_demo.raw.raw_hazard_events_stream')
as
merge into analytics.fct_hazard_events as tgt
using (
    select
        trim(event_id)                              as event_id,
        trim(county_id)                             as county_id,
        lower(trim(hazard_type))                    as hazard_type,
        try_to_date(event_date)                     as event_date,
        coalesce(try_to_number(estimated_loss_usd), 0)::number(14, 2)
                                                    as estimated_loss_usd,
        try_to_timestamp_ntz(loaded_at)             as loaded_at
    from raw.raw_hazard_events_stream
    where metadata$action = 'INSERT'
      and nullif(trim(event_id), '') is not null
    qualify row_number() over (
                partition by trim(event_id)
                order by try_to_timestamp_ntz(loaded_at) desc
            ) = 1
) as src
on tgt.event_id = src.event_id
when matched and src.loaded_at > tgt.loaded_at then update set
    tgt.county_id          = src.county_id,
    tgt.hazard_type        = src.hazard_type,
    tgt.event_date         = src.event_date,
    tgt.estimated_loss_usd = src.estimated_loss_usd,
    tgt.loaded_at          = src.loaded_at
when not matched then insert
    (event_id, county_id, hazard_type, event_date, estimated_loss_usd, loaded_at)
values
    (src.event_id, src.county_id, src.hazard_type, src.event_date,
     src.estimated_loss_usd, src.loaded_at);

-- Tasks are created suspended. Confirm state before the demo load.
show tasks like 'MERGE_HAZARD_EVENTS_TASK' in schema analytics;
select system$stream_has_data('county_demo.raw.raw_hazard_events_stream')
       as stream_has_data;   -- false until batch 2 lands

-- =====================================================================
-- Try it (run after uploading raw_hazard_events_batch2.csv to the stage)
-- =====================================================================
-- copy into raw.raw_hazard_events
--     from @raw.seed_stage/raw_hazard_events_batch2.csv
--     file_format = (format_name = raw.csv_format)
--     on_error    = 'abort_statement';
--
-- select system$stream_has_data('county_demo.raw.raw_hazard_events_stream');
--
-- -- Option A: run the task once, right now (no schedule wait).
-- execute task analytics.merge_hazard_events_task;
--
-- -- Option B: let the schedule do it, then suspend again.
-- -- alter task analytics.merge_hazard_events_task resume;
-- -- ... wait ~5 minutes ...
-- -- alter task analytics.merge_hazard_events_task suspend;
--
-- -- Verify: 38 fact rows; E900 revised to 1,525,000; E950-E952 present.
-- select count(*) as fact_rows from analytics.fct_hazard_events;
-- select event_id, county_id, hazard_type, estimated_loss_usd
-- from analytics.fct_hazard_events
-- where event_id in ('E900', 'E950', 'E951', 'E952')
-- order by event_id;
--
-- -- Task run history.
-- select name, state, scheduled_time, completed_time, error_message
-- from table(information_schema.task_history(
--     task_name => 'MERGE_HAZARD_EVENTS_TASK'))
-- order by scheduled_time desc;
