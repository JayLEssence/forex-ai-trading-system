#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# Daily Archive Script
# Archives logs and reports at end of each trading day (23:45 UTC)
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

ARCHIVE_BASE="$PROJECT_DIR/reports/archives"
DAILY_ARCHIVE_DIR="$ARCHIVE_BASE/daily"
LOG_DIR="$PROJECT_DIR/logs"
REPORT_DIR="$PROJECT_DIR/reports"
DATE=$(date +%Y-%m-%d)
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOG_FILE="$LOG_DIR/daily_archive.log"

mkdir -p "$DAILY_ARCHIVE_DIR"

log() {
    local msg="$1"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $msg" >> "$LOG_FILE"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $msg"
}

log "Starting daily archive for $DATE"

# 1. Generate today's validation report via API
log "Generating validation report..."
curl -sf http://localhost:8000/api/v1/validation/report/today > /dev/null 2>&1 && \
    log "Report generated" || \
    log "WARN: Report generation failed (API may be down)"

# 2. Archive daily reports
if [ -d "$REPORT_DIR/daily" ] && [ "$(ls -A "$REPORT_DIR/daily" 2>/dev/null)" ]; then
    ARCHIVE_FILE="$DAILY_ARCHIVE_DIR/reports_${DATE}.tar.gz"
    tar -czf "$ARCHIVE_FILE" -C "$REPORT_DIR" daily/ 2>/dev/null && \
        log "Daily reports archived: $ARCHIVE_FILE" || \
        log "WARN: No daily reports to archive"
else
    log "INFO: No daily reports yet"
fi

# 3. Archive paper sessions
if [ -d "$REPORT_DIR/paper_sessions" ] && [ "$(ls -A "$REPORT_DIR/paper_sessions" 2>/dev/null)" ]; then
    SESSIONS_ARCHIVE="$DAILY_ARCHIVE_DIR/sessions_${DATE}.tar.gz"
    tar -czf "$SESSIONS_ARCHIVE" -C "$REPORT_DIR" paper_sessions/ 2>/dev/null && \
        log "Paper sessions archived: $SESSIONS_ARCHIVE"
fi

# 4. Rotate logs (loguru handles rotation, this is a safety backup)
if [ -f "$LOG_DIR/system.log" ]; then
    cp "$LOG_DIR/system.log" "$DAILY_ARCHIVE_DIR/system_${DATE}.log" 2>/dev/null || true
    gzip -f "$DAILY_ARCHIVE_DIR/system_${DATE}.log" 2>/dev/null || true
    log "System log backed up"
fi

if [ -f "$LOG_DIR/errors.log" ]; then
    cp "$LOG_DIR/errors.log" "$DAILY_ARCHIVE_DIR/errors_${DATE}.log" 2>/dev/null || true
    gzip -f "$DAILY_ARCHIVE_DIR/errors_${DATE}.log" 2>/dev/null || true
    log "Error log backed up"
fi

# 5. Archive supervisor log
if [ -f "$LOG_DIR/supervisor.log" ]; then
    cp "$LOG_DIR/supervisor.log" "$DAILY_ARCHIVE_DIR/supervisor_${DATE}.log" 2>/dev/null || true
    # Truncate supervisor log to avoid unbounded growth
    tail -1000 "$LOG_DIR/supervisor.log" > "$LOG_DIR/supervisor.log.tmp" && \
        mv "$LOG_DIR/supervisor.log.tmp" "$LOG_DIR/supervisor.log"
fi

# 6. Save session status snapshot
SNAPSHOT_FILE="$DAILY_ARCHIVE_DIR/session_snapshot_${DATE}.json"
curl -sf http://localhost:8000/api/v1/validation/paper/status > "$SNAPSHOT_FILE" 2>/dev/null && \
    log "Session snapshot saved" || \
    log "WARN: Could not save session snapshot"

# 7. Save readiness snapshot
READINESS_FILE="$DAILY_ARCHIVE_DIR/readiness_${DATE}.json"
curl -sf http://localhost:8000/api/v1/validation/readiness > "$READINESS_FILE" 2>/dev/null && \
    log "Readiness snapshot saved" || \
    log "WARN: Could not save readiness snapshot"

# 8. Cleanup old archives (keep 45 days)
find "$DAILY_ARCHIVE_DIR" -name "*.tar.gz" -mtime +45 -delete 2>/dev/null || true
find "$DAILY_ARCHIVE_DIR" -name "*.gz" -mtime +45 -delete 2>/dev/null || true
find "$DAILY_ARCHIVE_DIR" -name "*.json" -mtime +45 -delete 2>/dev/null || true

log "Daily archive complete: $DATE"
echo "$DATE" > "$ARCHIVE_BASE/last_archive_date.txt"
