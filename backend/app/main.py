"""FastAPI uygulaması: REST API + WebSocket + (varsa) React arayüzü."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import __version__
from .api import alarms, auth, furnaces, gateways, reports, users, ws
from .config import settings
from .db import SessionLocal, engine, get_session, init_db
from .models import Alarm, Furnace, Gateway, TelemetrySample, User, utcnow
from .mqtt import ingestor
from .realtime import hub
from .seed import seed_demo_data

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)

RETENTION_INTERVAL_SECONDS = 6 * 3600


async def _retention_loop() -> None:
    """Ham veriyi saklama süresinden sonra siler; kopmuş gateway'leri çevrimdışı yapar."""
    while True:
        try:
            cutoff = utcnow() - timedelta(days=settings.retention_days)
            stale_gateways = utcnow() - timedelta(minutes=5)
            async with SessionLocal() as session:
                result = await session.execute(
                    delete(TelemetrySample).where(TelemetrySample.ts < cutoff)
                )
                await session.execute(
                    Gateway.__table__.update()
                    .where(Gateway.last_seen < stale_gateways)
                    .values(online=False)
                )
                await session.commit()
                deleted = result.rowcount or 0
                if deleted:
                    log.info("Saklama süresi temizliği: %d örnek silindi", deleted)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Saklama süresi temizliği başarısız")
        await asyncio.sleep(RETENTION_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await seed_demo_data()
    ingestor.start()
    retention_task = asyncio.create_task(_retention_loop(), name="retention")
    log.info("%s v%s hazır (env=%s)", settings.app_name, __version__, settings.env)
    try:
        yield
    finally:
        retention_task.cancel()
        await ingestor.stop()
        await engine.dispose()


app = FastAPI(
    title="Fırın İzleme ERP API",
    version=__version__,
    description=(
        "Fabrika fırınlarından MQTT ile gelen telemetriyi toplayan, "
        "PostgreSQL'e yazan ve WebSocket ile canlı yayınlayan ERP backend'i. "
        "Sistem **salt-okunur** çalışır: ERP üzerinden PLC'ye komut gönderilmez."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(furnaces.router)
app.include_router(alarms.router)
app.include_router(gateways.router)
app.include_router(reports.router)
app.include_router(ws.router)


@app.get("/api/health", tags=["system"])
async def health(session: AsyncSession = Depends(get_session)) -> dict:
    db_ok = True
    counts = {"furnaces": 0, "users": 0, "open_alarms": 0}
    try:
        counts["furnaces"] = int(await session.scalar(select(func.count(Furnace.id))) or 0)
        counts["users"] = int(await session.scalar(select(func.count(User.id))) or 0)
        counts["open_alarms"] = int(
            await session.scalar(select(func.count(Alarm.id)).where(Alarm.ended_at.is_(None)))
            or 0
        )
    except Exception:
        log.exception("Sağlık kontrolünde veritabanı hatası")
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "version": __version__,
        "env": settings.env,
        "database": {"ok": db_ok, "driver": settings.database_url.split("://")[0]},
        "mqtt": {
            "connected": ingestor.connected,
            "host": settings.mqtt_host,
            "port": settings.mqtt_port,
            "topic_prefix": settings.mqtt_topic_prefix,
            "messages_total": ingestor.messages_total,
            "samples_total": ingestor.samples_total,
            "last_error": ingestor.last_error,
        },
        "websocket_clients": hub.client_count,
        "counts": counts,
        "time": utcnow().isoformat() + "Z",
    }


@app.get("/api/version", tags=["system"])
async def version() -> dict:
    return {"version": __version__, "app": settings.app_name}


# --------------------------------------------------------------------------- #
# React arayüzü (web/dist varsa tek porttan sunulur)
# --------------------------------------------------------------------------- #
web_dist = Path(settings.web_dist)
if (web_dist / "index.html").exists():
    assets_dir = web_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        candidate = (web_dist / full_path).resolve()
        if full_path and candidate.is_file() and web_dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        if full_path.startswith(("api/", "ws/")):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        return FileResponse(web_dist / "index.html")

else:

    @app.get("/", include_in_schema=False)
    async def root() -> dict:
        return {
            "message": "ERP API çalışıyor. Arayüz için web/dist üretin (npm run build).",
            "docs": "/docs",
            "health": "/api/health",
        }
