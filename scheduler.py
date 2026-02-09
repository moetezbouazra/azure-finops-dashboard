"""
Scheduler — runs the pipeline daily at a configured time.

Usage:
    python scheduler.py                # Run daily at 06:00 UTC (default)
    python scheduler.py --time 08:30   # Run daily at 08:30 UTC
"""

import argparse
import time

import schedule

from pipeline import run_pipeline
from config import PipelineConfig
from logger import get_logger

log = get_logger("scheduler")


def job():
    """Wrapper that catches errors so the scheduler keeps running."""
    try:
        log.info("Scheduled job triggered")
        run_pipeline(lookback_days=PipelineConfig.LOOKBACK_DAYS)
    except Exception as e:
        log.error("Scheduled job failed (will retry next cycle)", error=str(e))


def main():
    parser = argparse.ArgumentParser(description="FinOps Pipeline Scheduler")
    parser.add_argument(
        "--time",
        type=str,
        default="06:00",
        help="Daily run time in HH:MM UTC format (default: 06:00)",
    )
    args = parser.parse_args()

    log.info(f"Scheduling pipeline to run daily at {args.time} UTC")

    schedule.every().day.at(args.time).do(job)

    # Also run immediately on first start
    log.info("Running initial pipeline execution...")
    job()

    log.info("Scheduler active. Waiting for next scheduled run...")
    while True:
        schedule.run_pending()
        time.sleep(60)  # Check every minute


if __name__ == "__main__":
    main()
