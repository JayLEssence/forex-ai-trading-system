#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# Install Crontab Entries for 30-Day Paper Trading
# Sets up scheduled jobs for monitoring, archiving, and reporting
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# Create a temporary crontab file
TMP_FILE=$(mktemp)
trap 'rm -f "$TMP_FILE"' EXIT

# Backup existing crontab
crontab -l > "$TMP_FILE" 2>/dev/null || true

# Remove any existing entries from our suite (marked with #paper30)
grep -v "#paper30" "$TMP_FILE" > "${TMP_FILE}.clean" || true
mv "${TMP_FILE}.clean" "$TMP_FILE"

# Add new entries
cat >> "$TMP_FILE" << EOF

# === 30-Day Paper Trading Suite #paper30 ===

# Anomaly detector - every 15 minutes
*/15 * * * * cd $PROJECT_DIR && .venv/bin/python3 validation_30_day/anomaly_detector.py >> logs/anomaly_detector.log 2>&1

# Daily archive - every day at 23:45 UTC
45 23 * * * cd $PROJECT_DIR && bash validation_30_day/daily_archive.sh >> logs/daily_archive.log 2>&1

# Weekly summary - every Monday at 06:00 UTC
0 6 * * 1 cd $PROJECT_DIR && bash validation_30_day/weekly_summary.sh >> logs/weekly_summary.log 2>&1

# === End Paper Trading Suite #paper30 ===
EOF

# Install the new crontab
crontab "$TMP_FILE"

echo "Crontab installed successfully."
echo ""
echo "Installed jobs:"
echo "  */15 * * * *  anomaly_detector.py   (every 15 min)"
echo "  45 23 * * *   daily_archive.sh      (daily at 23:45 UTC)"
echo "  0 6 * * 1     weekly_summary.sh     (Monday at 06:00 UTC)"
echo ""
echo "To verify: crontab -l | grep paper30"
echo "To remove: crontab -l | grep -v paper30 | crontab -"
