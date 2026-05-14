from __future__ import annotations

import sys
from pathlib import Path

import uvicorn
from loguru import logger

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forex_ai_system.api.app import create_application
from forex_ai_system.config import get_settings
from forex_ai_system.logging.setup import setup_logging

settings = get_settings()
setup_logging()

app = create_application()


def main():
    host = "0.0.0.0"
    port = 8000

    logger.info(f"Starting {settings.app_name} on {host}:{port}")

    uvicorn.run(
        "forex_ai_system.main:app",
        host=host,
        port=port,
        reload=settings.is_development,
        log_level=settings.log_level.lower(),
        ws_max_size=10485760,
    )


if __name__ == "__main__":
    main()
