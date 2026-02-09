# Azure FinOps Dashboard

A complete data pipeline that extracts Azure cloud cost data, stores it in PostgreSQL, and visualizes it in Grafana.

```
Azure Cost Management API  →  Python ETL  →  PostgreSQL  →  Grafana
```

---

## Table of Contents

1. [Project Structure](#1-project-structure)
2. [Getting Azure Credentials](#2-getting-azure-credentials)
3. [Environment Setup](#3-environment-setup)
4. [How Authentication Works](#4-how-authentication-works)
5. [How Data Extraction Works](#5-how-data-extraction-works)
6. [Database Design](#6-database-design)
7. [Running the Pipeline](#7-running-the-pipeline)
8. [Scheduling Daily Runs](#8-scheduling-daily-runs)
9. [Grafana Setup](#9-grafana-setup)
10. [Grafana Dashboard Panels & SQL Queries](#10-grafana-dashboard-panels--sql-queries)
11. [Troubleshooting](#11-troubleshooting)

---

## 1. Project Structure

```
azure-finops-dashboard/
├── .env.example            # Template for environment variables
├── .env                    # Your actual secrets (git-ignored)
├── .gitignore
├── requirements.txt        # Python dependencies
├── config.py               # Configuration loader
├── logger.py               # Structured logging setup
├── extract.py              # Azure Cost Management API extractor
├── load.py                 # PostgreSQL loader with UPSERT
├── pipeline.py             # Orchestrator: Extract → Load → Verify
├── scheduler.py            # Daily scheduling via Python `schedule`
├── docker-compose.yml      # PostgreSQL + Grafana containers
├── db/
│   └── schema.sql          # PostgreSQL table definitions
└── grafana/
    ├── dashboard.json      # Pre-built Grafana dashboard
    └── provisioning/
        ├── datasources/
        │   └── finops.yaml # Auto-configures PostgreSQL in Grafana
        └── dashboards/
            └── finops.yaml # Auto-loads dashboard JSON
```

---

## 2. Getting Azure Credentials

### What to ask your Azure admin

Send this message to your admin:

> "I'm building a FinOps cost dashboard. I need a **Service Principal** (App Registration) with the following:
>
> 1. **Create an App Registration** in Microsoft Entra ID (Azure AD)
> 2. **Generate a Client Secret** for it
> 3. **Assign the role** `Cost Management Reader` at the **subscription** scope
>    (or `Reader` role at minimum)
> 4. **Send me these 4 values:**
>    - Tenant ID
>    - Client ID (Application ID)
>    - Client Secret (value, not the secret ID)
>    - Subscription ID

### What the admin needs to do (step-by-step)

| Step | Action | Where |
|------|--------|-------|
| 1 | Go to **Entra ID → App registrations → New registration** | Azure Portal |
| 2 | Name it `finops-dashboard`, leave defaults, click Register | Azure Portal |
| 3 | Copy the **Application (client) ID** and **Directory (tenant) ID** | Overview page |
| 4 | Go to **Certificates & secrets → New client secret** | App Registration |
| 5 | Copy the **Value** (not the Secret ID) immediately | It disappears! |
| 6 | Go to **Subscriptions → [Your Sub] → Access control (IAM)** | Azure Portal |
| 7 | Click **Add role assignment** | IAM blade |
| 8 | Search for `Cost Management Reader`, select it | Role tab |
| 9 | Select **User, group, or service principal**, search for `finops-dashboard` | Members tab |
| 10 | Click **Review + assign** | Confirm |

### Required RBAC role

| Role | Scope | Why |
|------|-------|-----|
| `Cost Management Reader` | Subscription | Read-only access to cost/usage data |

> **Security note**: Never use `Owner` or `Contributor`. The `Cost Management Reader` role
> follows the principle of least privilege — it can only *read* cost data, never modify resources.

---

## 3. Environment Setup

### Prerequisites

- Python 3.10+
- Docker & Docker Compose (for PostgreSQL + Grafana)
- Azure credentials (from Step 2)

### Step-by-step

```bash
# 1. Navigate to the project
cd azure-finops-dashboard

# 2. Create a Python virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create your .env file from the template
cp .env.example .env

# 5. Edit .env and fill in your Azure credentials + DB password
#    AZURE_TENANT_ID=...
#    AZURE_CLIENT_ID=...
#    AZURE_CLIENT_SECRET=...
#    AZURE_SUBSCRIPTION_ID=...
#    PG_PASSWORD=choose-a-strong-password

# 6. Start PostgreSQL + Grafana via Docker
docker compose up -d

# 7. Initialize the database schema
python pipeline.py --init-db

# 8. Run the pipeline once to test
python pipeline.py --days 7
```

---

## 4. How Authentication Works

The project uses `DefaultAzureCredential` from the `azure-identity` SDK. It automatically picks up credentials from environment variables:

```python
from azure.identity import DefaultAzureCredential
from azure.mgmt.costmanagement import CostManagementClient

# Reads AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET
credential = DefaultAzureCredential()
client = CostManagementClient(credential=credential)
```

`DefaultAzureCredential` tries these sources in order:
1. Environment variables (what we use) ← **Service Principal**
2. Managed Identity (for Azure-hosted apps)
3. Azure CLI login (`az login`)
4. Visual Studio Code credential
5. Interactive browser login

For a cron job / server, environment variables (Service Principal) are the correct choice.

---

## 5. How Data Extraction Works

The extractor uses the `CostManagementClient.query.usage()` method with a `QueryDefinition`:

```python
query = QueryDefinition(
    type=ExportType.ACTUAL_COST,
    timeframe=TimeframeType.CUSTOM,
    time_period=QueryTimePeriod(from_property=start, to=end),
    dataset=QueryDataset(
        granularity="Daily",
        aggregation={
            "totalCost": QueryAggregation(name="Cost", function="Sum"),
        },
        grouping=[
            QueryGrouping(type="Dimension", name="MeterCategory"),  # Service name
        ],
    ),
)
result = client.query.usage(scope=f"/subscriptions/{sub_id}", parameters=query)
```

### Extraction dimensions

| What | Grouping type | Grouping name | Table |
|------|--------------|---------------|-------|
| Cost by service | `Dimension` | `MeterCategory` | `cost_by_service` |
| Cost by resource group | `Dimension` | `ResourceGroup` | `cost_by_resource_group` |
| Cost by team tag | `Tag` | `team` | `cost_by_tag` |

### API limits

- Max **1,000 rows** per query result (paginate by reducing date range)
- Rate limit: ~**10 requests/second** per subscription
- Data freshness: cost data is updated roughly **every 4 hours**
- Historical data available for **13 months** via the query API

---

## 6. Database Design

### Tables

```
cost_by_service         cost_by_resource_group     cost_by_tag
┌─────────────────┐    ┌─────────────────────┐    ┌─────────────────┐
│ usage_date      │    │ usage_date           │    │ usage_date      │
│ service_name    │    │ resource_group       │    │ tag_name        │
│ cost            │    │ cost                 │    │ tag_value       │
│ currency        │    │ currency             │    │ cost            │
│ ingested_at     │    │ ingested_at          │    │ currency        │
│ UNIQUE(date,svc)│    │ UNIQUE(date,rg)      │    │ ingested_at     │
└─────────────────┘    └─────────────────────┘    │ UNIQUE(date,    │
                                                   │   tag_name,val) │
                                                   └─────────────────┘

pipeline_runs
┌──────────────────┐
│ started_at       │
│ finished_at      │
│ status           │    running | success | failed
│ rows_service     │
│ rows_rg          │
│ rows_tag         │
│ error_message    │
│ duration_sec     │
└──────────────────┘
```

### Key design decisions

- **UPSERT** (`INSERT ... ON CONFLICT DO UPDATE`): Re-running the pipeline for the same dates overwrites old data instead of creating duplicates
- **Separate tables** per dimension: Simpler queries, better Grafana performance, independent indexes
- **`pipeline_runs` table**: Tracks every run for observability (see if pipeline is healthy)
- **Indexes** on `usage_date` and dimension columns for fast Grafana queries

---

## 7. Running the Pipeline

```bash
# Initialize database (first time only)
python pipeline.py --init-db

# Run with default lookback (7 days)
python pipeline.py

# Run with custom lookback
python pipeline.py --days 30

# Run extractor standalone (for testing)
python extract.py

# Run loader standalone (creates schema)
python load.py
```

### What happens during a run

```
Pipeline starting               lookback_days=7
STEP 1/3: Extracting...         → Calls Azure Cost Management API (3 queries)
STEP 2/3: Loading...             → UPSERTs into PostgreSQL (3 tables)
STEP 3/3: Verifying...           → Counts rows, checks date ranges
Pipeline completed successfully  duration_sec=12.4
```

---

## 8. Scheduling Daily Runs

### Option A: Python scheduler (simple)

```bash
# Runs daily at 06:00 UTC, plus immediately on start
python scheduler.py

# Custom time
python scheduler.py --time 08:30
```

Keep it running via `tmux`, `screen`, or `systemd`.

### Option B: Cron job (production)

```bash
# Edit crontab
crontab -e

# Add this line (runs daily at 6 AM UTC)
0 6 * * * cd /path/to/azure-finops-dashboard && /path/to/.venv/bin/python pipeline.py --days 7 >> /var/log/finops-pipeline.log 2>&1
```

### Option C: Systemd service (robust)

Create `/etc/systemd/system/finops-pipeline.service`:

```ini
[Unit]
Description=Azure FinOps Pipeline
After=network.target postgresql.service

[Service]
Type=oneshot
WorkingDirectory=/path/to/azure-finops-dashboard
EnvironmentFile=/path/to/azure-finops-dashboard/.env
ExecStart=/path/to/.venv/bin/python pipeline.py --days 7
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

Create `/etc/systemd/system/finops-pipeline.timer`:

```ini
[Unit]
Description=Run FinOps Pipeline Daily

[Timer]
OnCalendar=*-*-* 06:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

Enable it:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now finops-pipeline.timer
```

---

## 9. Grafana Setup

### Quick start (with Docker Compose)

```bash
docker compose up -d
```

Grafana starts at **http://localhost:3000** with:
- Username: `admin`
- Password: `admin`
- PostgreSQL datasource: **auto-configured** via provisioning
- Dashboard: **auto-loaded** from `grafana/dashboard.json`

### Manual Grafana → PostgreSQL connection

If you're not using Docker provisioning:

1. Open Grafana → **⚙️ Configuration → Data Sources → Add data source**
2. Select **PostgreSQL**
3. Fill in:

| Field | Value |
|-------|-------|
| Host | `localhost:5432` (or `postgres:5432` in Docker) |
| Database | `finops` |
| User | `finops_user` |
| Password | *(your PG_PASSWORD)* |
| TLS/SSL Mode | `disable` (or `require` for production) |
| Version | 15 |

4. Click **Save & test** — you should see ✅ "Database Connection OK"

### Import the dashboard manually

1. Go to **+ → Import**
2. Click **Upload JSON file**
3. Select `grafana/dashboard.json`
4. Select the PostgreSQL data source you just configured
5. Click **Import**

---

## 10. Grafana Dashboard Panels & SQL Queries

### Panel 1: 💰 MTD Total Spend (Stat)

```sql
SELECT SUM(cost) AS "Total MTD Spend"
FROM cost_by_service
WHERE usage_date >= date_trunc('month', CURRENT_DATE)
  AND usage_date <= CURRENT_DATE;
```

### Panel 2: 📅 Today's Spend (Stat)

```sql
SELECT SUM(cost) AS "Today's Spend"
FROM cost_by_service
WHERE usage_date = CURRENT_DATE;
```

### Panel 3: 📈 Day-over-Day Change % (Stat)

```sql
WITH daily AS (
  SELECT usage_date, SUM(cost) AS total
  FROM cost_by_service
  WHERE usage_date >= CURRENT_DATE - INTERVAL '2 days'
  GROUP BY usage_date
  ORDER BY usage_date DESC
  LIMIT 2
)
SELECT
  ROUND(
    ((SELECT total FROM daily LIMIT 1) -
     (SELECT total FROM daily OFFSET 1 LIMIT 1)) /
    NULLIF((SELECT total FROM daily OFFSET 1 LIMIT 1), 0) * 100,
    1
  ) AS "DoD Change %";
```

### Panel 4: 📊 Daily Spend Trend (Time Series)

```sql
SELECT
  usage_date AS time,
  SUM(cost)  AS "Daily Cost"
FROM cost_by_service
WHERE usage_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY usage_date
ORDER BY usage_date;
```

### Panel 5: 🏷️ Top 10 Services (Bar Chart)

```sql
SELECT
  service_name AS "Service",
  SUM(cost)    AS "Total Cost"
FROM cost_by_service
WHERE usage_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY service_name
ORDER BY "Total Cost" DESC
LIMIT 10;
```

### Panel 6: 🗂️ Cost by Resource Group (Pie Chart)

```sql
SELECT
  resource_group  AS "Resource Group",
  SUM(cost)       AS "Total Cost"
FROM cost_by_resource_group
WHERE usage_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY resource_group
ORDER BY "Total Cost" DESC
LIMIT 10;
```

### Panel 7: 👥 Cost by Team Tag (Bar Chart)

```sql
SELECT
  tag_value  AS "Team",
  SUM(cost)  AS "Total Cost"
FROM cost_by_tag
WHERE tag_name = 'team'
  AND usage_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY tag_value
ORDER BY "Total Cost" DESC;
```

### Panel 8: 📈 Day-over-Day by Service (Table)

```sql
WITH today AS (
  SELECT service_name, SUM(cost) AS cost_today
  FROM cost_by_service
  WHERE usage_date = CURRENT_DATE
  GROUP BY service_name
),
yesterday AS (
  SELECT service_name, SUM(cost) AS cost_yesterday
  FROM cost_by_service
  WHERE usage_date = CURRENT_DATE - 1
  GROUP BY service_name
)
SELECT
  COALESCE(t.service_name, y.service_name) AS "Service",
  ROUND(COALESCE(y.cost_yesterday, 0)::numeric, 2) AS "Yesterday",
  ROUND(COALESCE(t.cost_today, 0)::numeric, 2)     AS "Today",
  ROUND(
    (COALESCE(t.cost_today, 0) - COALESCE(y.cost_yesterday, 0))::numeric, 2
  ) AS "Change ($)",
  CASE
    WHEN COALESCE(y.cost_yesterday, 0) = 0 THEN NULL
    ELSE ROUND(
      ((t.cost_today - y.cost_yesterday) / y.cost_yesterday * 100)::numeric, 1
    )
  END AS "Change (%)"
FROM today t
FULL OUTER JOIN yesterday y ON t.service_name = y.service_name
ORDER BY COALESCE(t.cost_today, 0) DESC
LIMIT 15;
```

### Panel 9: 📊 Daily Spend by Top 5 Services (Time Series)

```sql
WITH top_services AS (
  SELECT service_name
  FROM cost_by_service
  WHERE usage_date >= CURRENT_DATE - INTERVAL '30 days'
  GROUP BY service_name
  ORDER BY SUM(cost) DESC
  LIMIT 5
)
SELECT
  c.usage_date  AS time,
  c.service_name AS metric,
  c.cost         AS value
FROM cost_by_service c
JOIN top_services t ON c.service_name = t.service_name
WHERE c.usage_date >= CURRENT_DATE - INTERVAL '30 days'
ORDER BY c.usage_date, c.service_name;
```

---

## 11. Troubleshooting

| Problem | Solution |
|---------|----------|
| `EnvironmentError: Missing Azure env vars` | Copy `.env.example` → `.env` and fill in values |
| `AuthenticationError` | Verify `AZURE_CLIENT_SECRET` hasn't expired (they expire!) |
| `HttpResponseError: (BillingAccountNotFound)` | Check `AZURE_SUBSCRIPTION_ID` is correct |
| `HttpResponseError: (401) Unauthorized` | Ask admin to verify the role assignment is active |
| `psycopg2.OperationalError: could not connect` | Check Docker is running: `docker compose ps` |
| Empty data in Grafana | Run `python pipeline.py --days 30` to backfill data |
| Pipeline shows 0 rows | Costs can take 24-48h to appear in Cost Management API |
| `Rate limit exceeded` | Reduce `LOOKBACK_DAYS` or wait and retry |
| Grafana shows "No data" | Check the datasource connection in Grafana settings |

### Check pipeline health

```sql
-- Last 5 pipeline runs
SELECT id, started_at, status, rows_service, rows_rg, rows_tag, duration_sec
FROM pipeline_runs
ORDER BY id DESC
LIMIT 5;
```

---

## License

MIT
