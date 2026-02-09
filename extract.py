"""
Azure Cost Management data extractor.

Uses the azure-mgmt-costmanagement SDK to query cost data
grouped by service, resource group, and tags.
Authentication uses DefaultAzureCredential (Service Principal via env vars).

Reference: https://learn.microsoft.com/en-us/python/api/azure-mgmt-costmanagement/
"""

from datetime import datetime, timedelta
from typing import Any

from azure.identity import DefaultAzureCredential
from azure.mgmt.costmanagement import CostManagementClient
from azure.mgmt.costmanagement.models import (
    QueryDefinition,
    QueryDataset,
    QueryAggregation,
    QueryGrouping,
    QueryTimePeriod,
    QueryFilter,
    QueryComparisonExpression,
    ExportType,
    TimeframeType,
)

from config import AzureConfig
from logger import get_logger

log = get_logger("extractor")


def _get_client() -> CostManagementClient:
    """
    Create an authenticated CostManagementClient.
    DefaultAzureCredential reads AZURE_TENANT_ID, AZURE_CLIENT_ID,
    and AZURE_CLIENT_SECRET from environment variables automatically.
    """
    AzureConfig.validate()
    credential = DefaultAzureCredential()
    return CostManagementClient(credential=credential)


def _get_scope() -> str:
    """Build the subscription scope string."""
    return f"/subscriptions/{AzureConfig.SUBSCRIPTION_ID}"


def _parse_query_result(result: Any) -> list[dict]:
    """
    Convert Azure QueryResult into a list of flat dictionaries.
    The result contains .columns (name+type) and .rows (data).
    """
    if result is None or result.rows is None:
        return []

    columns = [col.name for col in result.columns]
    rows = []
    for row in result.rows:
        rows.append(dict(zip(columns, row)))
    return rows


# ------------------------------------------------------------------
# Extraction functions — one per grouping dimension
# ------------------------------------------------------------------

def extract_cost_by_service(start_date: datetime, end_date: datetime) -> list[dict]:
    """
    Extract daily cost grouped by Azure service name (MeterCategory).
    Returns rows with: Cost, UsageDate, MeterCategory, Currency
    """
    log.info("Extracting cost by service", start=str(start_date.date()), end=str(end_date.date()))

    client = _get_client()
    scope = _get_scope()

    query = QueryDefinition(
        type=ExportType.ACTUAL_COST,
        timeframe=TimeframeType.CUSTOM,
        time_period=QueryTimePeriod(
            from_property=start_date,
            to=end_date,
        ),
        dataset=QueryDataset(
            granularity="Daily",
            aggregation={
                "totalCost": QueryAggregation(name="Cost", function="Sum"),
            },
            grouping=[
                QueryGrouping(type="Dimension", name="MeterCategory"),
            ],
        ),
    )

    result = client.query.usage(scope=scope, parameters=query)
    rows = _parse_query_result(result)
    log.info("Extracted cost by service", row_count=len(rows))
    return rows


def extract_cost_by_resource_group(start_date: datetime, end_date: datetime) -> list[dict]:
    """
    Extract daily cost grouped by resource group.
    Returns rows with: Cost, UsageDate, ResourceGroup, Currency
    """
    log.info("Extracting cost by resource group", start=str(start_date.date()), end=str(end_date.date()))

    client = _get_client()
    scope = _get_scope()

    query = QueryDefinition(
        type=ExportType.ACTUAL_COST,
        timeframe=TimeframeType.CUSTOM,
        time_period=QueryTimePeriod(
            from_property=start_date,
            to=end_date,
        ),
        dataset=QueryDataset(
            granularity="Daily",
            aggregation={
                "totalCost": QueryAggregation(name="Cost", function="Sum"),
            },
            grouping=[
                QueryGrouping(type="Dimension", name="ResourceGroup"),
            ],
        ),
    )

    result = client.query.usage(scope=scope, parameters=query)
    rows = _parse_query_result(result)
    log.info("Extracted cost by resource group", row_count=len(rows))
    return rows


def extract_cost_by_tag(
    start_date: datetime,
    end_date: datetime,
    tag_name: str = "team",
) -> list[dict]:
    """
    Extract daily cost grouped by a specific tag (default: 'team').
    Returns rows with: Cost, UsageDate, Tag, Currency
    """
    log.info("Extracting cost by tag", tag=tag_name, start=str(start_date.date()), end=str(end_date.date()))

    client = _get_client()
    scope = _get_scope()

    query = QueryDefinition(
        type=ExportType.ACTUAL_COST,
        timeframe=TimeframeType.CUSTOM,
        time_period=QueryTimePeriod(
            from_property=start_date,
            to=end_date,
        ),
        dataset=QueryDataset(
            granularity="Daily",
            aggregation={
                "totalCost": QueryAggregation(name="Cost", function="Sum"),
            },
            grouping=[
                QueryGrouping(type="Tag", name=tag_name),
            ],
        ),
    )

    result = client.query.usage(scope=scope, parameters=query)
    rows = _parse_query_result(result)
    log.info("Extracted cost by tag", tag=tag_name, row_count=len(rows))
    return rows


def extract_all(lookback_days: int = 7) -> dict[str, list[dict]]:
    """
    Run all extractions for the given lookback window.
    Returns a dict with keys: 'by_service', 'by_resource_group', 'by_tag'.
    """
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=lookback_days)

    return {
        "by_service": extract_cost_by_service(start_date, end_date),
        "by_resource_group": extract_cost_by_resource_group(start_date, end_date),
        "by_tag": extract_cost_by_tag(start_date, end_date, tag_name="team"),
    }


# ------------------------------------------------------------------
# Quick test
# ------------------------------------------------------------------
if __name__ == "__main__":
    import json

    data = extract_all(lookback_days=3)
    for key, rows in data.items():
        print(f"\n{'='*60}")
        print(f"  {key}: {len(rows)} rows")
        print(f"{'='*60}")
        for row in rows[:3]:
            print(json.dumps(row, indent=2, default=str))
