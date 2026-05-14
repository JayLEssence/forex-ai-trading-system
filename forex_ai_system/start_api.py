import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from forex_ai_system.config import get_settings
from forex_ai_system.api.routes import router as api_router
from forex_ai_system.database.session import init_db, close_db
from forex_ai_system.logging.setup import setup_logging
from forex_ai_system.monitoring.setup import setup_monitoring
from forex_ai_system.websocket.manager import WebSocketManager

settings = get_settings()
setup_logging()

app = FastAPI(title=settings.app_name, version=settings.app_version, docs_url="/docs", redoc_url="/redoc")

app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.add_middleware(GZipMiddleware, minimum_size=1000)

app.include_router(api_router, prefix=settings.api_v1_prefix)

if settings.prometheus_enabled:
    setup_monitoring(app)

@app.get("/")
async def root():
    return HTMLResponse("""
    <html>
    <head><title>Forex AI Trading System</title>
    <style>
      body { font-family: sans-serif; background: #111; color: #eee; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }
      .card { background: #1a1a2e; padding: 3rem; border-radius: 1rem; text-align: center; border: 1px solid #333; }
      h1 { color: #60a5fa; }
      a { display: inline-block; margin: 0.5rem; padding: 0.75rem 1.5rem; background: #2563eb; color: #fff; text-decoration: none; border-radius: 0.5rem; }
      a:hover { background: #1d4ed8; }
      p { color: #999; }
    </style>
    </head>
    <body>
    <div class="card">
      <h1>Forex AI Trading System</h1>
      <p>API server is running</p>
      <a href="/docs">API Documentation</a>
      <a href="http://localhost:3000">Dashboard</a>
    </div>
    </body>
    </html>
    """)

@app.on_event("startup")
async def startup():
    await init_db()
    print(f"Server started on :8000")

@app.on_event("shutdown")
async def shutdown():
    await close_db()

@app.get("/health")
async def health():
    return {"status": "healthy", "version": settings.app_version, "environment": settings.environment.value}

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"detail": "Internal server error", "path": request.url.path})

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
