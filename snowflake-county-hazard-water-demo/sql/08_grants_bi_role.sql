-- =====================================================================
-- 08_grants_bi_role.sql
-- Least-privilege access for the BI layer: a BI_READER role that can
-- use the warehouse and select from the mart, and nothing else. It
-- cannot see RAW or STAGING, so a dashboard connection can never
-- accidentally query unlanded or uncleaned data.
--
-- Run as ACCOUNTADMIN (role creation) or SECURITYADMIN.
-- =====================================================================

use role accountadmin;

create role if not exists bi_reader
    comment = 'Read-only access to the county demo mart for BI tools';

-- Warehouse use (compute) without any ability to resize or drop it.
grant usage on warehouse demo_wh to role bi_reader;

-- Database/schema traversal only as far as ANALYTICS.
grant usage on database county_demo            to role bi_reader;
grant usage on schema county_demo.analytics    to role bi_reader;

-- The mart, and only the mart. (Granting on the view is enough;
-- Snowflake does not require grants on the underlying tables for a
-- view owned by another role.)
grant select on view county_demo.analytics.mart_county_year_risk
    to role bi_reader;

-- Future marts in ANALYTICS become readable automatically; future
-- tables do not, which is the point.
grant select on future views in schema county_demo.analytics
    to role bi_reader;

-- Attach the role to your trial user so you can test it. Replace the
-- username with your own, then in a worksheet:
--   use role bi_reader;
--   select * from county_demo.analytics.mart_county_year_risk limit 5;  -- works
--   select * from county_demo.raw.raw_counties limit 5;                 -- denied
-- grant role bi_reader to user <your_trial_username>;

show grants to role bi_reader;
