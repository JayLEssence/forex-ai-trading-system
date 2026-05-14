-- Forex AI System - Database Initialization
-- This script runs on first PostgreSQL container start

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "pg_stat_statements";

-- Create schemas
CREATE SCHEMA IF NOT EXISTS forex;
CREATE SCHEMA IF NOT EXISTS audit;

-- Set search path
ALTER DATABASE forex_ai_db SET search_path TO forex, public, audit;

-- Create audit function for table changes
CREATE OR REPLACE FUNCTION audit.audit_trigger()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO audit.table_changes (
        table_name,
        action,
        old_data,
        new_data,
        changed_by,
        changed_at
    ) VALUES (
        TG_TABLE_NAME,
        TG_OP,
        CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN row_to_json(OLD) ELSE NULL END,
        CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN row_to_json(NEW) ELSE NULL END,
        current_user,
        NOW()
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- Create audit table
CREATE TABLE IF NOT EXISTS audit.table_changes (
    id BIGSERIAL PRIMARY KEY,
    table_name TEXT NOT NULL,
    action TEXT NOT NULL,
    old_data JSONB,
    new_data JSONB,
    changed_by TEXT NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_table_changes_table_name ON audit.table_changes(table_name);
CREATE INDEX IF NOT EXISTS idx_audit_table_changes_changed_at ON audit.table_changes(changed_at);

-- Create performance monitoring views
CREATE OR REPLACE VIEW forex.performance_metrics AS
SELECT
    (SELECT COUNT(*) FROM trades WHERE status = 'open') as open_positions,
    (SELECT COALESCE(SUM(profit_loss), 0) FROM trades WHERE status = 'closed' AND created_at >= NOW() - INTERVAL '1 day') as daily_pnl,
    (SELECT COALESCE(SUM(profit_loss), 0) FROM trades WHERE status = 'closed' AND created_at >= NOW() - INTERVAL '7 days') as weekly_pnl,
    (SELECT COALESCE(SUM(profit_loss), 0) FROM trades WHERE status = 'closed' AND created_at >= NOW() - INTERVAL '30 days') as monthly_pnl;

-- Create cleanup job for old data
CREATE OR REPLACE FUNCTION audit.cleanup_old_audit_logs()
RETURNS void AS $$
BEGIN
    DELETE FROM audit.table_changes WHERE changed_at < NOW() - INTERVAL '90 days';
END;
$$ LANGUAGE plpgsql;
