"""
Pipeline runner — orchestrates: Extract → Load → Verify.

Usage:
    python pipeline.py              # Run once with default lookback
    python pipeline.py --days 30    # Run once with 30-day lookback
    python pipeline.py --init-db    # Initialize database schema only
"""

import argparse
import sys
import time
from datetime import datetime

import psycopg2

from config import PipelineConfig, DatabaseConfig
from extract import extract_all
from load import (
    load_cost_by_service,
    load_cost_by_resource_group,
    load_cost_by_tag,
    verify_load,
    init_schema,
)
from logger import get_logger

log = get_logger("pipeline")


def _log_pipeline_start(conn) -> int:
    """Insert a pipeline_runs record and return its ID."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO pipeline_runs (started_at, status) VALUES (%s, 'running') RETURNING id",
            (datetime.utcnow(),),
        )
        run_id = cur.fetchone()[0]
        conn.commit()
    return run_id


def _log_pipeline_end(conn, run_id: int, status: str, counts: dict, error: str = None):
    """Update the pipeline_runs record with results."""
    finished_at = datetime.utcnow()
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE pipeline_runs
            SET finished_at = %s,
                status = %s,
                rows_service = %s,
                rows_rg = %s,
                rows_tag = %s,
                error_message = %s,
                duration_sec = EXTRACT(EPOCH FROM (%s::timestamp - started_at))
            WHERE id = %s
            """,
            (
                finished_at,
                status,
                counts.get("service", 0),
                counts.get("rg", 0),
                counts.get("tag", 0),
                error,
                finished_at,
                run_id,
            ),
        )
        conn.commit()


def run_pipeline(lookback_days: int) -> None:
    """
    Full ETL pipeline:
    1. Extract cost data from Azure Cost Management API
    2. Load into PostgreSQL with upsert
    3. Verify row counts and date ranges
    """
    start_time = time.time()

    log.info("=" * 60)
    log.info("Pipeline starting", lookback_days=lookback_days)
    log.info("=" * 60)

    # Open a connection for pipeline tracking
    conn = psycopg2.connect(DatabaseConfig.connection_string())
    run_id = _log_pipeline_start(conn)
    counts = {}

    try:
        # ── Step 1: Extract ──────────────────────────────────────
        log.info("STEP 1/3: Extracting data from Azure Cost Management API...")
        data = extract_all(lookback_days=lookback_days)

        log.info(
            "Extraction complete",
            services=len(data["by_service"]),
            resource_groups=len(data["by_resource_group"]),
            tags=len(data["by_tag"]),
        )

        # ── Step 2: Load ─────────────────────────────────────────
        log.info("STEP 2/3: Loading data into PostgreSQL...")

        counts["service"] = load_cost_by_service(data["by_service"])
        counts["rg"] = load_cost_by_resource_group(data["by_resource_group"])
        counts["tag"] = load_cost_by_tag(data["by_tag"])

        log.info("Load complete", **counts)

        # ── Step 3: Verify ───────────────────────────────────────
        log.info("STEP 3/3: Verifying loaded data...")
        verification = verify_load()

        for table, count in verification.items():
            log.info(f"  {table}: {count}")

        # Mark success
        elapsed = round(time.time() - start_time, 2)
        _log_pipeline_end(conn, run_id, "success", counts)
        log.info("Pipeline completed successfully", duration_sec=elapsed)

    except Exception as e:
        _log_pipeline_end(conn, run_id, "failed", counts, error=str(e))
        log.error("Pipeline FAILED", error=str(e))
        raise
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Azure FinOps ETL Pipeline")
    parser.add_argument(
        "--days",
        type=int,
        default=PipelineConfig.LOOKBACK_DAYS,
        help=f"Number of days to look back (default: {PipelineConfig.LOOKBACK_DAYS})",
    )
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Initialize database schema and exit",
    )
    args = parser.parse_args()

    if args.init_db:
        log.info("Initializing database schema...")
        init_schema()
        log.info("Database schema ready.")
        sys.exit(0)

    run_pipeline(lookback_days=args.days)


if __name__ == "__main__":
    main()
