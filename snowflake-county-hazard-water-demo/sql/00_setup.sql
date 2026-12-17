-- =====================================================================
-- 00_setup.sql
-- County hazard and water warehouse (portfolio demo, synthetic data)
--
-- Creates everything the later scripts need: a small warehouse with
-- aggressive auto-suspend (trial credits), one database with three
-- schemas (RAW / STAGING / ANALYTICS), a CSV file format, and an
-- internal stage for the seed files.
--
-- Run as ACCOUNTADMIN or SYSADMIN in a fresh trial account.
-- Safe to re-run: every object uses IF NOT EXISTS / OR REPLACE.
-- =====================================================================

use role sysadmin;

-- X-Small is plenty for this data volume. Auto-suspend after 60 seconds
-- so an idle worksheet does not burn trial credits.
create warehouse if not exists demo_wh
    warehouse_size      = 'XSMALL'
    auto_suspend        = 60
    auto_resume         = true
    initially_suspended = true
    comment             = 'Portfolio demo warehouse (county hazard and water)';

use warehouse demo_wh;

create database if not exists county_demo
    comment = 'County hazard and water warehouse demo (synthetic data)';

use database county_demo;

-- Layered schemas: raw lands as-is, staging cleans, analytics is the
-- only layer a BI tool should ever see.
create schema if not exists raw       comment = 'Landed seed files, unmodified';
create schema if not exists staging   comment = 'Typed, cleaned, deduplicated views';
create schema if not exists analytics comment = 'Dimension, fact, and BI-ready mart';

-- One reusable CSV format. The seeds have a header row, quoted fields
-- are allowed, and empty strings land as NULL (one seed event has a
-- missing loss estimate on purpose).
create or replace file format raw.csv_format
    type                         = csv
    field_delimiter              = ','
    skip_header                  = 1
    field_optionally_enclosed_by = '"'
    empty_field_as_null          = true
    trim_space                   = false   -- staging does the trimming, visibly
    comment                      = 'Seed CSV format for the county demo';

-- Internal stage: files uploaded through Snowsight (Data > Databases >
-- COUNTY_DEMO > RAW > Stages > SEED_STAGE > "+ Files") or PUT from
-- SnowSQL land here. See README for both paths.
create stage if not exists raw.seed_stage
    file_format = raw.csv_format
    comment     = 'Seed CSV landing stage for the county demo';

-- Confirm the setup.
show warehouses like 'DEMO_WH';
show schemas in database county_demo;
list @raw.seed_stage;   -- empty until the CSVs are uploaded (README step 3)
