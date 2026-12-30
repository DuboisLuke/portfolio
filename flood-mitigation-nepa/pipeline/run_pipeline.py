"""DuckDB medallion tests for the flood mitigation pipeline.

Layers (written by tools/analysis.py):
- staging_claims.parquet: one row per paid claim
- modeled_tract_decade.parquet: paid claims by tract and decade
- mart_tract_priority.parquet: one row per tract with score/archetype

Run with a Python that has duckdb installed. Every test is a SQL
query that must return zero failing rows; results print and are
written to pipeline/test_results.json.
"""
import json
import os

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
DATA = os.path.join(ROOT, "data")

TESTS = {
    "staging_paid_positive":
        "SELECT count(*) FROM staging WHERE paid_total <= 0",
    "staging_unique_ids":
        "SELECT count(*) - count(DISTINCT id) FROM staging",
    "staging_tract_format":
        "SELECT count(*) FROM staging WHERE tract IS NOT NULL "
        "AND NOT regexp_matches(tract, '^[0-9]{11}$')",
    "modeled_reconciles_staging":
        "SELECT CASE WHEN abs((SELECT sum(paid_claims) FROM modeled) - "
        "(SELECT count(*) FROM staging WHERE tract IS NOT NULL "
        "AND substr(tract, 1, 5) IN ('42069','42079','42131'))) > 2 "
        "THEN 1 ELSE 0 END",
    "modeled_payout_reconciles":
        "SELECT CASE WHEN abs((SELECT sum(payout) FROM modeled) - "
        "(SELECT sum(paid_total) FROM staging WHERE tract IS NOT NULL "
        "AND substr(tract, 1, 5) IN ('42069','42079','42131'))) "
        "> 5000 THEN 1 ELSE 0 END",
    "mart_one_row_per_tract":
        "SELECT count(*) - count(DISTINCT tract) FROM mart",
    "mart_tract_count_168":
        "SELECT CASE WHEN count(*) = 168 THEN 0 ELSE 1 END FROM mart",
    "mart_score_range":
        "SELECT count(*) FROM mart WHERE priority_score < 0 "
        "OR priority_score > 100",
    "mart_sfha_share_range":
        "SELECT count(*) FROM mart WHERE sfha_land_share < 0 "
        "OR sfha_land_share > 1",
    "mart_archetype_present":
        "SELECT count(*) FROM mart WHERE mitigation_archetype IS NULL",
    "mart_claims_reconcile_modeled":
        "SELECT CASE WHEN abs((SELECT sum(paid_claims) FROM mart) - "
        "(SELECT sum(paid_claims) FROM modeled)) > 0.01 THEN 1 ELSE 0 END",
}


def main():
    con = duckdb.connect()
    con.execute(f"CREATE VIEW staging AS SELECT * FROM "
                f"'{DATA}/staging_claims.parquet'")
    con.execute(f"CREATE VIEW modeled AS SELECT * FROM "
                f"'{DATA}/modeled_tract_decade.parquet'")
    con.execute(f"CREATE VIEW mart AS SELECT * EXCLUDE (geometry) FROM "
                f"'{DATA}/mart_tract_priority.parquet'")
    results = {}
    for name, sql in TESTS.items():
        failing = con.execute(sql).fetchone()[0]
        results[name] = {"failing_rows": int(failing),
                         "status": "pass" if failing == 0 else "FAIL"}
        print(f"{name}: {results[name]['status']} ({failing} failing)")
    with open(os.path.join(HERE, "test_results.json"), "w") as f:
        json.dump(results, f, indent=2)
    assert all(v["status"] == "pass" for v in results.values()), results
    print(f"all {len(results)} pipeline tests pass")


if __name__ == "__main__":
    main()
