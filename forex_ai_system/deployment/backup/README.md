# Database Backup Strategy

## Overview
Three-tier backup strategy for PostgreSQL database in the Forex AI System.

## Backup Types

### 1. Continuous Archiving (WAL)
- **Method**: pg_basebackup + WAL archiving
- **Frequency**: Continuous
- **Retention**: 7 days
- **Command**:
  ```bash
  pg_basebackup -h postgres -U forex_user -D /backup/base/$(date +%Y%m%d) -Ft -z
  ```

### 2. Daily Full Backups
- **Method**: pg_dump
- **Frequency**: Daily at 02:00 UTC
- **Retention**: 30 days
- **Cron**: `0 2 * * *`
- **Command**:
  ```bash
  pg_dump -h postgres -U forex_user -d forex_ai_db -Fc -f /backup/daily/forex_ai_db_$(date +%Y%m%d).dump
  ```

### 3. Weekly Off-Site Backups
- **Method**: pg_dump with compression
- **Frequency**: Weekly on Sunday at 03:00 UTC
- **Retention**: 90 days
- **Destination**: S3-compatible storage
- **Command**:
  ```bash
  pg_dump -h postgres -U forex_user -d forex_ai_db -Fc | gzip | aws s3 cp - s3://forex-ai-backups/weekly/forex_ai_db_$(date +%Y%m%d).dump.gz
  ```

## Backup Verification
```bash
pg_restore -l /backup/daily/forex_ai_db_*.dump | head -20
```

## Restoration Procedure
```bash
# Restore from daily backup
pg_restore -h new-postgres -U forex_user -d forex_ai_db -v /backup/daily/forex_ai_db_YYYYMMDD.dump

# Or with kubectl for K8s deployment
kubectl exec -it postgres-0 -n forex-ai-system -- pg_restore -U forex_user -d forex_ai_db -v < /backup/daily/forex_ai_db_YYYYMMDD.dump
```

## Redis Backup
- RDB snapshots every 5 minutes (configurable in redis.conf)
- AOF append-only file for durability
- Backup RDB/AOF files daily
- Retention: 7 days
