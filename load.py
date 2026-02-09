"""
PostgreSQL loader with UPSERT logic (INSERT ... ON CONFLICT UPDATE).
Loads extracted Azure cost data into the finops database.
"""

import psycopg2
from psycopg2.extras import execute_values
from datetime import datetime

from config import DatabaseConfig
from logger import get_logger

log = get_logger("loader")


def _get_connection():
    """Create a new PostgreSQL connection."""
    return psycopg2.connect(DatabaseConfig.connection_string())


def _normalize_date(raw_date) -> str:
    """
    Azure returns UsageDate as int (20250210) or string.
    Normalize it to 'YYYY-MM-DD' format.
    """
    s = str(int(raw_date))  # Handle float like 20250210.0
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"


# ------------------------------------------------------------------
# Loaders — one per table, all use UPSERT
# ------------------------------------------------------------------

def load_cost_by_service(rows: list[dict]) -> int:
    """
    Upsert rows into cost_by_service.
    Expected row keys: Cost, UsageDate, MeterCategory, Currency
    """
    if not rows:
        log.warning("No service cost rows to load")
        return 0

    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            values = []
            for r in rows:
                values.append((
                    _normalize_date(r.get("UsageDate", r.get("BillingMonth", 0))),
                    r.get("MeterCategory", r.get("ServiceName", "Unknown")),
                    float(r.get("Cost", r.get("PreTaxCost", 0))),
                    r.get("Currency", "USD"),
                ))

            sql = """
                INSERT INTO cost_by_service (usage_date, service_name, cost, currency)
                VALUES %s
                ON CONFLICT (usage_date, service_name)
                DO UPDATE SET
                    cost = EXCLUDED.cost,
                    currency = EXCLUDED.currency,
                    ingested_at = NOW()
            """
            execute_values(cur, sql, values)
            conn.commit()
            log.info("Loaded cost_by_service", rows=len(values))
            return len(values)
    except Exception as e:
        conn.rollback()
        log.error("Failed to load cost_by_service", error=str(e))
        raise
    finally:
        conn.close()


def load_cost_by_resource_group(rows: list[dict]) -> int:
    """
    Upsert rows into cost_by_resource_group.
    Expected row keys: Cost, UsageDate, ResourceGroup, Currency
    """
    if not rows:
        log.warning("No resource group cost rows to load")
        return 0

    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            values = []
            for r in rows:
                values.append((
                    _normalize_date(r.get("UsageDate", r.get("BillingMonth", 0))),
                    r.get("ResourceGroup", r.get("ResourceGroupName", "Unknown")),
                    float(r.get("Cost", r.get("PreTaxCost", 0))),
                    r.get("Currency", "USD"),
                ))

            sql = """
                INSERT INTO cost_by_resource_group (usage_date, resource_group, cost, currency)
                VALUES %s
                ON CONFLICT (usage_date, resource_group)
                DO UPDATE SET
                    cost = EXCLUDED.cost,
                    currency = EXCLUDED.currency,
                    ingested_at = NOW()
            """
            execute_values(cur, sql, values)
            conn.commit()
            log.info("Loaded cost_by_resource_group", rows=len(values))
            return len(values)
    except Exception as e:
        conn.rollback()
        log.error("Failed to load cost_by_resource_group", error=str(e))
        raise
    finally:
        conn.close()


def load_cost_by_tag(rows: list[dict], tag_name: str = "team") -> int:
    """
    Upsert rows into cost_by_tag.
    Expected row keys: Cost, UsageDate, Tag, Currency
    """
    if not rows:
        log.warning("No tag cost rows to load")
        return 0

    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            values = []
            for r in rows:
                values.append((
                    _normalize_date(r.get("UsageDate", r.get("BillingMonth", 0))),
                    tag_name,
                    r.get("Tag", r.get(tag_name, "Untagged")),
                    float(r.get("Cost", r.get("PreTaxCost", 0))),
                    r.get("Currency", "USD"),
                ))

            sql = """
                INSERT INTO cost_by_tag (usage_date, tag_name, tag_value, cost, currency)
                VALUES %s
                ON CONFLICT (usage_date, tag_name, tag_value)
                DO UPDATE SET
                    cost = EXCLUDED.cost,
                    currency = EXCLUDED.currency,
                    ingested_at = NOW()
            """
            execute_values(cur, sql, values)
            conn.commit()
            log.info("Loaded cost_by_tag", rows=len(values))
            return len(values)
    except Exception as e:
        conn.rollback()
        log.error("Failed to load cost_by_tag", error=str(e))
        raise
    finally:
        conn.close()


# ------------------------------------------------------------------
# Verification queries
# ------------------------------------------------------------------

def verify_load() -> dict:
    """Run quick counts on each table to verify data was loaded."""
    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            counts = {}
            for table in ["cost_by_service", "cost_by_resource_group", "cost_by_tag"]:
                cur.execute(f"SELECT COUNT(*) FROM {table}")
                counts[table] = cur.fetchone()[0]

                cur.execute(f"SELECT MIN(usage_date), MAX(usage_date) FROM {table}")
                date_range = cur.fetchone()
                counts[f"{table}_range"] = f"{date_range[0]} → {date_range[1]}"

            return counts
    finally:
        conn.close()


def init_schema() -> None:
    """Run the schema.sql file to create tables (idempotent)."""
    import os

    schema_path = os.path.join(os.path.dirname(__file__), "db", "schema.sql")
    with open(schema_path, "r") as f:
        sql = f.read()

    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()
        log.info("Schema initialized successfully")
    except Exception as e:
        conn.rollback()
        log.error("Failed to init schema", error=str(e))
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    init_schema()
    print("Schema created. Table counts:", verify_load())
