-- ============================================================
-- Azure FinOps Dashboard — PostgreSQL Schema
-- Run once:  psql -U finops_user -d finops -f db/schema.sql
-- ============================================================

-- Daily cost broken down by Azure service (MeterCategory)
CREATE TABLE IF NOT EXISTS cost_by_service (
    id              SERIAL PRIMARY KEY,
    usage_date      DATE         NOT NULL,
    service_name    VARCHAR(255) NOT NULL,
    cost            NUMERIC(18, 6) NOT NULL DEFAULT 0,
    currency        VARCHAR(10)  NOT NULL DEFAULT 'USD',
    ingested_at     TIMESTAMP    NOT NULL DEFAULT NOW(),

    -- Prevent duplicate rows for the same date+service
    CONSTRAINT uq_service_date UNIQUE (usage_date, service_name)
);

-- Daily cost broken down by resource group
CREATE TABLE IF NOT EXISTS cost_by_resource_group (
    id              SERIAL PRIMARY KEY,
    usage_date      DATE         NOT NULL,
    resource_group  VARCHAR(255) NOT NULL,
    cost            NUMERIC(18, 6) NOT NULL DEFAULT 0,
    currency        VARCHAR(10)  NOT NULL DEFAULT 'USD',
    ingested_at     TIMESTAMP    NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_rg_date UNIQUE (usage_date, resource_group)
);

-- Daily cost broken down by tag (e.g. team, project, environment)
CREATE TABLE IF NOT EXISTS cost_by_tag (
    id              SERIAL PRIMARY KEY,
    usage_date      DATE         NOT NULL,
    tag_name        VARCHAR(128) NOT NULL DEFAULT 'team',
    tag_value       VARCHAR(255) NOT NULL,
    cost            NUMERIC(18, 6) NOT NULL DEFAULT 0,
    currency        VARCHAR(10)  NOT NULL DEFAULT 'USD',
    ingested_at     TIMESTAMP    NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_tag_date UNIQUE (usage_date, tag_name, tag_value)
);

-- Pipeline run log for observability
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id              SERIAL PRIMARY KEY,
    started_at      TIMESTAMP NOT NULL,
    finished_at     TIMESTAMP,
    status          VARCHAR(20) NOT NULL DEFAULT 'running',  -- running | success | failed
    rows_service    INTEGER DEFAULT 0,
    rows_rg         INTEGER DEFAULT 0,
    rows_tag        INTEGER DEFAULT 0,
    error_message   TEXT,
    duration_sec    NUMERIC(10, 2)
);

-- ============================================================
-- Indexes for Grafana query performance
-- ============================================================
CREATE INDEX IF NOT EXISTS idx_service_date    ON cost_by_service (usage_date);
CREATE INDEX IF NOT EXISTS idx_rg_date         ON cost_by_resource_group (usage_date);
CREATE INDEX IF NOT EXISTS idx_tag_date        ON cost_by_tag (usage_date);
CREATE INDEX IF NOT EXISTS idx_service_name    ON cost_by_service (service_name);
CREATE INDEX IF NOT EXISTS idx_rg_name         ON cost_by_resource_group (resource_group);
CREATE INDEX IF NOT EXISTS idx_tag_value       ON cost_by_tag (tag_value);
