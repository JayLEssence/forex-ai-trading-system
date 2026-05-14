#!/usr/bin/env bash
set -euo pipefail

# Forex AI System - Disaster Recovery Script
# Restores the system from backup with minimal RPO/RTO

BACKUP_DIR=${BACKUP_DIR:-/data/backups}
PG_HOST=${PG_HOST:-postgres}
PG_USER=${PG_USER:-forex_user}
PG_DB=${PG_DB:-forex_ai_db}
NAMESPACE=${NAMESPACE:-forex-ai-system}
RESTORE_TYPE=${RESTORE_TYPE:-latest}

log() { echo "[$(date +%H:%M:%S)] $*"; }
error() { echo "[$(date +%H:%M:%S)] ERROR: $*" >&2; }

check_deps() {
    command -v pg_restore >/dev/null 2>&1 || { error "pg_restore not found"; exit 1; }
    command -v kubectl >/dev/null 2>&1 || { error "kubectl not found, falling back to local restore"; }
}

# List available backups
list_backups() {
    log "Available daily backups:"
    ls -lh "${BACKUP_DIR}/daily/"*.dump 2>/dev/null || echo "  No daily backups found"
    log "Available weekly backups:"
    ls -lh "${BACKUP_DIR}/weekly/"*.dump.gz 2>/dev/null || echo "  No weekly backups found"
}

# Find the latest valid backup
find_latest_backup() {
    local latest
    latest=$(find "${BACKUP_DIR}/daily" -name "*.dump" -type f 2>/dev/null | sort -r | head -1)
    if [ -z "$latest" ]; then
        latest=$(find "${BACKUP_DIR}/weekly" -name "*.dump.gz" -type f 2>/dev/null | sort -r | head -1)
        if [ -n "$latest" ]; then
            gunzip -c "$latest" > "${BACKUP_DIR}/restore_temp.dump"
            echo "${BACKUP_DIR}/restore_temp.dump"
        fi
    fi
    echo "$latest"
}

# Verify backup integrity
verify_backup() {
    local backup_file=$1
    log "Verifying backup integrity: ${backup_file}"

    # Check checksum
    if [ -f "${backup_file}.sha256" ]; then
        if ! sha256sum -c "${backup_file}.sha256" > /dev/null 2>&1; then
            error "Checksum verification FAILED"
            return 1
        fi
        log "Checksum verification passed"
    fi

    # Verify archive format
    if ! pg_restore -l "$backup_file" > /dev/null 2>&1; then
        error "Backup archive is corrupt"
        return 1
    fi
    log "Backup archive format verified"

    # Sample the backup contents
    local table_count
    table_count=$(pg_restore -l "$backup_file" | grep -c "TABLE DATA" || true)
    log "Backup contains $table_count tables"
    return 0
}

# Stop all trading services
stop_trading() {
    log "Stopping all trading services..."
    kubectl scale deployment/forex-ai-app -n "$NAMESPACE" --replicas=0 2>/dev/null || true
    kubectl scale deployment/celery-worker -n "$NAMESPACE" --replicas=0 2>/dev/null || true
    log "Trading services stopped"
}

# Restore PostgreSQL database
restore_postgres() {
    local backup_file=$1
    log "Starting PostgreSQL restore from: ${backup_file}"

    if ! verify_backup "$backup_file"; then
        error "Backup verification failed, trying next available backup"
        return 1
    fi

    # Drop and recreate connections
    PGPASSWORD="${PG_PASSWORD}" psql -h "$PG_HOST" -U "$PG_USER" -d postgres <<-EOSQL
        SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${PG_DB}';
        DROP DATABASE IF EXISTS ${PG_DB};
        CREATE DATABASE ${PG_DB};
EOSQL

    # Restore
    PGPASSWORD="${PG_PASSWORD}" pg_restore -h "$PG_HOST" -U "$PG_USER" -d "$PG_DB" \
        --clean \
        --if-exists \
        --verbose \
        "$backup_file" 2>&1 | tail -10

    log "PostgreSQL restore complete"
    return 0
}

# Restore Redis from snapshot
restore_redis() {
    local snapshot_file
    snapshot_file=$(find "${BACKUP_DIR}/archive" -name "redis_*.rdb.gz" -type f 2>/dev/null | sort -r | head -1)
    if [ -z "$snapshot_file" ]; then
        log "No Redis snapshot found, skipping Redis restore"
        return 0
    fi

    log "Restoring Redis from: ${snapshot_file}"
    gunzip -c "$snapshot_file" > /tmp/redis_dump.rdb
    kubectl cp /tmp/redis_dump.rdb "${NAMESPACE}/redis-0:/data/dump.rdb" 2>/dev/null || \
        cp /tmp/redis_dump.rdb /data/redis/dump.rdb
    kubectl exec redis-0 -n "$NAMESPACE" -- redis-cli FLUSHALL 2>/dev/null || true
    kubectl exec redis-0 -n "$NAMESPACE" -- redis-cli SHUTDOWN SAVE 2>/dev/null || true
    log "Redis restore complete"
}

# Restart all services
restart_services() {
    log "Restarting all services..."
    kubectl scale deployment/forex-ai-app -n "$NAMESPACE" --replicas=2 2>/dev/null || true
    kubectl scale deployment/celery-worker -n "$NAMESPACE" --replicas=1 2>/dev/null || true
    sleep 10
    log "Services restarted"
}

# Verify system health
verify_health() {
    log "Verifying system health..."
    for i in {1..30}; do
        if curl -sf http://localhost:8000/health > /dev/null 2>&1; then
            log "System is healthy!"
            return 0
        fi
        log "Waiting for services... ($i/30)"
        sleep 5
    done
    error "Health check timed out after 150 seconds"
    return 1
}

# Main recovery orchestration
main() {
    local backup_file=""

    case "${1:-auto}" in
        list)
            list_backups
            exit 0
            ;;
        auto)
            backup_file=$(find_latest_backup)
            if [ -z "$backup_file" ]; then
                error "No backup found for auto-restore"
                exit 1
            fi
            log "Auto-restore selected: ${backup_file}"
            ;;
        file)
            backup_file="$2"
            if [ ! -f "$backup_file" ]; then
                error "Backup file not found: ${backup_file}"
                exit 1
            fi
            ;;
        *)
            echo "Usage: $0 {auto|list|file <path>}"
            echo ""
            echo "Commands:"
            echo "  auto       - Restore from latest valid backup"
            echo "  list       - List available backups"
            echo "  file <path> - Restore from specific backup file"
            exit 1
            ;;
    esac

    log "============================================"
    log "  DISASTER RECOVERY INITIATED"
    log "============================================"
    log "  Backup: ${backup_file}"
    log "  Target: ${PG_HOST}/${PG_DB}"
    log "============================================"

    stop_trading
    restore_postgres "$backup_file"
    restore_redis
    restart_services
    verify_health

    log "============================================"
    log "  DISASTER RECOVERY COMPLETE"
    log "============================================"
    log "  System is operational. Review recent trades."
    log "============================================"
}

main "$@"
