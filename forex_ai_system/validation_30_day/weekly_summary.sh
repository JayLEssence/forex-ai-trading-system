#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# Weekly Summary Report Generator
# Creates a markdown report aggregating the past 7 days
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

PYTHON="$PROJECT_DIR/.venv/bin/python3"
WEEK_NUMBER=$(date +%V)
YEAR=$(date +%Y)
REPORT_DIR="$PROJECT_DIR/reports/weekly"
ARCHIVE_DIR="$PROJECT_DIR/reports/archives/daily"
LOG_DIR="$PROJECT_DIR/logs"
DATE=$(date +%Y-%m-%d)
LOG_FILE="$LOG_DIR/weekly_summary.log"

mkdir -p "$REPORT_DIR"
OUTPUT_FILE="$REPORT_DIR/week_${WEEK_NUMBER}_summary.md"

log() {
    local msg="$1"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $msg" >> "$LOG_FILE"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $msg"
}

log "Generating week $WEEK_NUMBER summary report"

# Collect daily snapshot JSON files for the past 7 days
SNAPSHOTS=()
for i in $(seq 0 7); do
    day=$(date -d "-$i day" +%Y-%m-%d 2>/dev/null || date -j -v-"$i"d +%Y-%m-%d 2>/dev/null)
    if [ -f "$ARCHIVE_DIR/session_snapshot_${day}.json" ]; then
        SNAPSHOTS+=("$ARCHIVE_DIR/session_snapshot_${day}.json")
    fi
done

READINESS_SNAPSHOTS=()
for i in $(seq 0 7); do
    day=$(date -d "-$i day" +%Y-%m-%d 2>/dev/null || date -j -v-"$i"d +%Y-%m-%d 2>/dev/null)
    if [ -f "$ARCHIVE_DIR/readiness_${day}.json" ]; then
        READINESS_SNAPSHOTS+=("$ARCHIVE_DIR/readiness_${day}.json")
    fi
done

# Fetch live data from API
SESSION_DATA=$(curl -sf http://localhost:8000/api/v1/validation/paper/status 2>/dev/null || echo '{}')
READINESS_DATA=$(curl -sf http://localhost:8000/api/v1/validation/readiness 2>/dev/null || echo '{}')
GONOGO_DATA=$(curl -sf http://localhost:8000/api/v1/validation/go-no-go 2>/dev/null || echo '{}')

# Build the report
cat > "$OUTPUT_FILE" << EOF
# Weekly Summary Report — Week $WEEK_NUMBER ($YEAR)

**Generated:** $DATE

---

## 1. Current Snapshot

### Session Status
- **Active:** $(echo "$SESSION_DATA" | $PYTHON -c "import sys,json; d=json.load(sys.stdin).get('data',{}); print('Yes' if d.get('active') else 'No')" 2>/dev/null || echo "Unknown")
- **Total PnL:** \$$(echo "$SESSION_DATA" | $PYTHON -c "import sys,json; d=json.load(sys.stdin).get('data',{}).get('session',{}); print(round(d.get('total_pnl',0),2))" 2>/dev/null || echo "0.00")
- **Win Rate:** $(echo "$SESSION_DATA" | $PYTHON -c "import sys,json; d=json.load(sys.stdin).get('data',{}).get('session',{}); print(round(d.get('win_rate',0),1))" 2>/dev/null || echo "0.0")%
- **Max Drawdown:** $(echo "$SESSION_DATA" | $PYTHON -c "import sys,json; d=json.load(sys.stdin).get('data',{}).get('session',{}); print(round(d.get('max_drawdown_pct',0),2))" 2>/dev/null || echo "0.00")%
- **Total Trades:** $(echo "$SESSION_DATA" | $PYTHON -c "import sys,json; d=json.load(sys.stdin).get('data',{}).get('session',{}); print(d.get('total_trades',0))" 2>/dev/null || echo "0")

### Readiness Score
- **Score:** $(echo "$READINESS_DATA" | $PYTHON -c "import sys,json; print(json.load(sys.stdin).get('data',{}).get('readiness_score','N/A'))" 2>/dev/null || echo "N/A")/100
- **Threshold:** $(echo "$READINESS_DATA" | $PYTHON -c "import sys,json; print(json.load(sys.stdin).get('data',{}).get('threshold_label','N/A'))" 2>/dev/null || echo "N/A")
- **Penalties:** $(echo "$READINESS_DATA" | $PYTHON -c "import sys,json; d=json.load(sys.stdin).get('data',{}).get('penalties',[]); print(len(d))" 2>/dev/null || echo "0")

### Go/No-Go Decision
- **Decision:** $(echo "$GONOGO_DATA" | $PYTHON -c "import sys,json; print(json.load(sys.stdin).get('data',{}).get('decision','N/A'))" 2>/dev/null || echo "N/A")

---

## 2. 7-Day Trend

### PnL by Day
EOF

# Generate PnL trend from snapshots
if [ ${#SNAPSHOTS[@]} -gt 0 ]; then
    echo "" >> "$OUTPUT_FILE"
    echo "| Date | PnL | Win Rate | Drawdown | Trades |" >> "$OUTPUT_FILE"
    echo "|------|-----|----------|----------|--------|" >> "$OUTPUT_FILE"
    for snap in "${SNAPSHOTS[@]}"; do
        snap_date=$(basename "$snap" | sed 's/session_snapshot_//;s/\.json//')
        pnl=$($PYTHON -c "import json; d=json.load(open('$snap')).get('data',{}).get('session',{}); print(round(d.get('total_pnl',0),2))" 2>/dev/null || echo "0")
        wr=$($PYTHON -c "import json; d=json.load(open('$snap')).get('data',{}).get('session',{}); print(round(d.get('win_rate',0),1))" 2>/dev/null || echo "0")
        dd=$($PYTHON -c "import json; d=json.load(open('$snap')).get('data',{}).get('session',{}); print(round(d.get('max_drawdown_pct',0),2))" 2>/dev/null || echo "0")
        tr=$($PYTHON -c "import json; d=json.load(open('$snap')).get('data',{}).get('session',{}); print(d.get('total_trades',0))" 2>/dev/null || echo "0")
        echo "| $snap_date | \$$pnl | ${wr}% | ${dd}% | $tr |" >> "$OUTPUT_FILE"
    done
else
    echo "No daily snapshots available for trend analysis." >> "$OUTPUT_FILE"
fi

cat >> "$OUTPUT_FILE" << EOF

### Readiness Score Trend
EOF

if [ ${#READINESS_SNAPSHOTS[@]} -gt 0 ]; then
    echo "" >> "$OUTPUT_FILE"
    echo "| Date | Score | Threshold |" >> "$OUTPUT_FILE"
    echo "|------|-------|-----------|" >> "$OUTPUT_FILE"
    for snap in "${READINESS_SNAPSHOTS[@]}"; do
        snap_date=$(basename "$snap" | sed 's/readiness_//;s/\.json//')
        score=$($PYTHON -c "import json; print(json.load(open('$snap')).get('data',{}).get('readiness_score','N/A'))" 2>/dev/null || echo "N/A")
        thresh=$($PYTHON -c "import json; print(json.load(open('$snap')).get('data',{}).get('threshold_label','N/A'))" 2>/dev/null || echo "N/A")
        echo "| $snap_date | $score | $thresh |" >> "$OUTPUT_FILE"
    done
else
    echo "No readiness snapshots available." >> "$OUTPUT_FILE"
fi

cat >> "$OUTPUT_FILE" << EOF

---

## 3. Weekly Aggregates

### Trade Statistics (from API)
$(echo "$SESSION_DATA" | $PYTHON -c "
import sys,json
d = json.load(sys.stdin).get('data',{}).get('session',{})
t = d.get('total_trades',0)
w = d.get('winning_trades',0)
l = d.get('losing_trades',0)
print(f'- **Total Trades:** {t}')
print(f'- **Wins:** {w}')
print(f'- **Losses:** {l}')
print(f'- **Win Rate:** {round(w/max(1,t)*100,1)}%')
print(f'- **Net PnL:** \${round(d.get(\"total_pnl\",0),2)}')
print(f'- **Return:** {round(d.get(\"return_pct\",0),2)}%')
print(f'- **Max Drawdown:** {round(d.get(\"max_drawdown_pct\",0),2)}%')
print(f'- **Current Balance:** \${round(d.get(\"current_balance\",0),2)}')
" 2>/dev/null || echo "  (Data unavailable)")

### System Health
- **Uptime:** $(ps -p "$(cat "$PROJECT_DIR/logs/uvicorn.pid" 2>/dev/null || echo 1)" -o etime= 2>/dev/null | tr -d ' ' || echo "Unknown")
- **Supervisor restarts:** $(grep -c "Restarting" "$LOG_DIR/supervisor.log" 2>/dev/null || echo "0") this week
- **Error count:** $(grep -c "ERROR" "$LOG_DIR/errors.log" 2>/dev/null || echo "0") total
- **Anomalies:** $(find "$PROJECT_DIR/reports/anomalies" -name "*.json" -newer "$PROJECT_DIR/reports/weekly/last_week.txt" 2>/dev/null | wc -l || echo "0")

---

## 4. Active Penalties & Risks

$(echo "$READINESS_DATA" | $PYTHON -c "
import sys,json
penalties = json.load(sys.stdin).get('data',{}).get('penalties',[])
if penalties:
    for p in penalties:
        print(f'- {p.replace(\"_\",\" \").title()}')
else:
    print('No active penalties.')
")

---

## 5. Anomaly Log (Past 7 Days)

$(find "$PROJECT_DIR/reports/anomalies" -name "*.json" -mtime -7 2>/dev/null | while read -r f; do
    echo "- $(basename "$f" .json): $($PYTHON -c "import json; d=json.load(open('$f')); print(d.get('reason','unknown'))" 2>/dev/null)"
done || echo "No anomalies recorded this week.")

---

## 6. Recommendations

$(echo "$GONOGO_DATA" | $PYTHON -c "
import sys,json
d = json.load(sys.stdin).get('data',{})
decision = d.get('decision','UNKNOWN')
score = d.get('readiness_score',0)
drawdown = d.get('details',{}).get('max_drawdown_pct',0)

lines = []
if decision == 'GO':
    lines.append('**GO**: System meets readiness criteria. Continue monitoring.')
elif decision == 'HOLD':
    lines.append('**HOLD**: System is not fully ready. Address highlighted issues.')
else:
    lines.append('**NO-GO**: System is not ready for live deployment. Review required.')

if score < 70:
    lines.append(f'- Readiness score ({score}/100) below target (70+)')
if drawdown > 15:
    lines.append(f'- Drawdown ({drawdown}%) exceeds safe threshold')

if not lines:
    lines.append('Continue monitoring per the daily checklist.')
print(chr(10).join(lines))
" 2>/dev/null || echo "Unable to generate recommendations.")

---

*Report auto-generated by weekly_summary.sh*
EOF

log "Weekly summary saved to $OUTPUT_FILE"

# Save marker for next week's comparison
date +%Y-%m-%d > "$PROJECT_DIR/reports/weekly/last_week.txt"

echo ""
echo "=============================================="
echo "  Week $WEEK_NUMBER Summary Report Generated"
echo "  $OUTPUT_FILE"
echo "=============================================="
