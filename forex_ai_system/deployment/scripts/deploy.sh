#!/usr/bin/env bash
set -euo pipefail

# =============================================================================
# Forex AI System - Production Deployment Script
# =============================================================================
# Usage: ./deploy.sh [environment]
#   environment: production | staging (default: production)
# =============================================================================

ENVIRONMENT="${1:-production}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "============================================"
echo "  Forex AI System Deployment"
echo "  Environment: ${ENVIRONMENT}"
echo "============================================"

check_prerequisites() {
    echo "[1/6] Checking prerequisites..."
    command -v docker >/dev/null 2>&1 || { echo "ERROR: Docker is required"; exit 1; }
    command -v docker-compose >/dev/null 2>&1 || { echo "ERROR: Docker Compose is required"; exit 1; }
    command -v git >/dev/null 2>&1 || { echo "ERROR: Git is required"; exit 1; }
    echo "  All prerequisites satisfied."
}

load_environment() {
    echo "[2/6] Loading environment configuration..."
    ENV_FILE="${PROJECT_DIR}/.env"
    if [ ! -f "$ENV_FILE" ]; then
        echo "ERROR: .env file not found at ${ENV_FILE}"
        echo "  Copy .env.example to .env and configure your settings."
        exit 1
    fi
    set -a
    source "$ENV_FILE"
    set +a
    echo "  Environment loaded from ${ENV_FILE}"
}

setup_directories() {
    echo "[3/6] Setting up directories..."
    mkdir -p "${PROJECT_DIR}/data/postgres"
    mkdir -p "${PROJECT_DIR}/data/redis"
    mkdir -p "${PROJECT_DIR}/logs/nginx"
    mkdir -p "${PROJECT_DIR}/logs/app"
    mkdir -p "${PROJECT_DIR}/models"
    mkdir -p "${PROJECT_DIR}/deployment/ssl"
    echo "  Directories created."
}

build_images() {
    echo "[4/6] Building Docker images..."
    cd "$PROJECT_DIR"
    
    docker-compose build --pull --no-cache
    
    echo "  Images built successfully."
}

run_migrations() {
    echo "[5/6] Running database migrations..."
    cd "$PROJECT_DIR"
    docker-compose run --rm app alembic upgrade head
    echo "  Migrations complete."
}

start_services() {
    echo "[6/6] Starting services..."
    cd "$PROJECT_DIR"

    if [ "${ENVIRONMENT}" = "production" ]; then
        docker-compose -f docker-compose.yml -f docker-compose.prod.yml up -d
    else
        docker-compose up -d
    fi

    echo "============================================"
    echo "  Deployment Complete!"
    echo ""
    echo "  API:      http://localhost:8000"
    echo "  Docs:     http://localhost:8000/docs"
    echo "  Dashboard: http://localhost:3000"
    echo "  Metrics:  http://localhost:9090/metrics"
    echo ""
    echo "  Monitor logs: docker-compose logs -f"
    echo "============================================"
}

rollback() {
    echo "Rolling back to previous version..."
    cd "$PROJECT_DIR"
    docker-compose down
    docker-compose -f docker-compose.yml -f docker-compose.rollback.yml up -d
    echo "Rollback complete."
}

health_check() {
    echo "Running health check..."
    for i in {1..30}; do
        if curl -sf http://localhost:8000/health > /dev/null 2>&1; then
            echo "  System is healthy!"
            return 0
        fi
        echo "  Waiting for service... ($i/30)"
        sleep 2
    done
    echo "  WARNING: Health check timed out"
    return 1
}

# Main
check_prerequisites
load_environment
setup_directories
build_images
run_migrations
start_services
health_check

echo "Done."
