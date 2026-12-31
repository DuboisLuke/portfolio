# Air Quality Sensors for Salt Lake City Bus Routes (2026 version)

New rendition of my Spring 2022 CMP 6455 project with Carrie Marsh and
Lonnie Olson, following the original partner-weighted suitability method
with current data. Previous report linked at the bottom of story.html.
Unpublished local draft.

Run: `~/workspace/.venvs/gis/bin/python tools/redo_analysis.py`
Downloads UTA GTFS, ACS 2024 tract tables, TIGER tracts and roads, EPA
FRS Utah facilities, CDC SVI 2022 Utah tracts, and CDC PLACES asthma
into data/raw/, writes data/route_rankings.csv, data/tract_index.csv,
results.json, and story-assets/ map and chart.

Method: eight partner-ranked factors translated to weights
22/18/15/13/11/9/7/5 (point sources, asthma, SVI housing/transport,
SVI socioeconomic, SVI household/disability, population density,
major-road proximity, SVI minority). Original numeric weights were not
published. Scenario 1 is point sources plus roads, scenario 2 is asthma
plus SVI themes, combined is all eight. Half-mile route buffers,
population-weighted tract suitability, 35 local routes scored.
