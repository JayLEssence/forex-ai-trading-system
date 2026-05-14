#!/usr/bin/env bash
set -euo pipefail

# Forex AI System - Automated Backup Script
# Performs three-tier backup: hourly WAL, daily full, weekly off-site

BACKUP_DIR=${BACKUP_DIR:-/data/backups}
PG_HOST=${PG_HOST:-postgres}
PG_USER=${PG_USER:-forex_user}
PG_DB=${PG_DB:-forex_ai_db}
RETENTION_DAYS=${RETENTION_DAYS:-30}
RETENTION_WEEKLY_DAYS=${RETENTION_WEEKLY_DAYS:-90}
S3_BUCKET=${S3_BUCKET:-s3://forex-ai-backups}
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
DATE_STR=$(date +%Y%m%d)

log() { echo "[$(date +%H:%M:%S)] $*"; }
error() { log "ERROR: $*" >&2; }

check_deps() {
    command -v pg_dump >/dev/null 2>&1 || { error "pg_dump not found"; exit 1; }
    command -v pg_isready >/dev/null 2>&1 || { error "pg_isready not found"; exit 1; }
}

ensure_dirs() {
    mkdir -p "${BACKUP_DIR}"/{daily,weekly,wal,archive}
}

check_db_connectivity() {
    if ! pg_isready -h "$PG_HOST" -U "$PG_USER" > /dev/null 2>&1; then
        error "Cannot connect to PostgreSQL at $PG_HOST"
        exit 1
    fi
    log "Database connection OK"
}

# Hourly: Archive WAL segments (called by archive_command)
archive_wal() {
    local wal_path="$1"
    local wal_file="$2"
    cp "$wal_path" "${BACKUP_DIR}/wal/${wal_file}"
    gzip "${BACKUP_DIR}/wal/${wal_file}"
    log "WAL archived: ${wal_file}.gz"

    # Clean old WALs (keep 48 hours)
    find "${BACKUP_DIR}/wal" -name "*.gz" -mtime +2 -delete
}

# Daily: Full database backup
backup_daily() {
    local dump_file="${BACKUP_DIR}/daily/${PG_DB}_${DATE_STR}.dump"
    log "Starting daily backup..."

    pg_dump -h "$PG_HOST" -U "$PG_USER" -d "$PG_DB" \
        -Fc \
        -v \
        -f "$dump_file" 2>&1 | tail -5

    local size
    size=$(du -h "$dump_file" | cut -f1)
    log "Daily backup complete: ${dump_file} (${size})"

    # Create checksum
    sha256sum "$dump_file" > "${dump_file}.sha256"

    # Verify backup integrity
    if ! pg_restore -l "$dump_file" > /dev/null 2>&1; then
        error "Backup integrity check FAILED for ${dump_file}"
        return 1
    fi
    log "Backup integrity verified"

    # Clean old daily backups
    find "${BACKUP_DIR}/daily" -name "*.dump" -mtime "+${RETENTION_DAYS}" -delete
    find "${BACKUP_DIR}/daily" -name "*.sha256" -mtime "+${RETENTION_DAYS}" -delete
}

# Weekly: Off-site backup to S3
backup_weekly() {
    if [ "$(date +%u)" != "7" ]; then
        return 0
    fi

    local archive_file="${BACKUP_DIR}/weekly/${PG_DB}_${DATE_STR}.dump.gz"
    log "Starting weekly off-site backup..."

    pg_dump -h "$PG_HOST" -U "$PG_USER" -d "$PG_DB" -Fc | gzip > "$archive_file"
    sha256sum "$archive_file" > "${archive_file}.sha256"

    # Upload to S3
    if command -v aws >/dev/null 2>&1; then
        aws s3 cp "$archive_file" "${S3_BUCKET}/weekly/" --only-show-errors
        aws s3 cp "${archive_file}.sha256" "${S3_BUCKET}/weekly/" --only-show-errors
        log "Off-site backup uploaded to S3"
    else
        log "AWS CLI not found. Weekly backup stored locally only."
    fi

    # Clean old weekly backups
    find "${BACKUP_DIR}/weekly" -name "*.gz" -mtime "+${RETENTION_WEEKLY_DAYS}" -delete
}

# Redis snapshot backup
backup_redis() {
    log "Backing up Redis RDB..."
    if command -v redis-cli >/dev/null 2>&1; then
        redis-cli -h redis SAVE
        cp /data/redis/dump.rdb "${BACKUP_DIR}/archive/redis_${DATE_STR}.rdb"
        gzip "${BACKUP_DIR}/archive/redis_${DATE_STR}.rdb"
        find "${BACKUP_DIR}/archive" -name "redis_*.rdb.gz" -mtime "+${RETENTION_DAYS}" -delete
        log "Redis backup complete"
    fi
}

# Main
main() {
    local action="${1:-daily}"

    case "$action" in
        wal)
            archive_wal "$2" "$3"
            ;;
        daily)
            check_deps
            ensure_dirs
            check_db_connectivity
            backup_daily
            backup_redis
            ;;
        weekly)
            check_deps
            ensure_dirs
            check_db_connectivity
            backup_weekly
            ;;
        all)
            check_deps
            ensure_dirs
            check_db_connectivity
            backup_daily
            backup_weekly
            backup_redis
            ;;
        *)
            echo "Usage: $0 {daily|weekly|all|wal <path> <file>}"
            exit 1
            ;;
    esac
}

main "$@"
