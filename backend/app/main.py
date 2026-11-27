from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.base import Base, SessionLocal, engine
from app.db.bootstrap import bootstrap_database
import app.models  # noqa: F401
from app.services.ingestion.mqtt_adapter import mqtt_adapter
from app.services.simulator.engine import simulator_manager
from app.services.ws_manager import ws_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("driftwise")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Initializing DRIFTWISE database tables and bootstrap state...")
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        bootstrap_database(db)
    finally:
        db.close()
    mqtt_adapter.start()
    yield
    mqtt_adapter.stop()
    simulator_manager.stop()
    logger.info("DRIFTWISE shutdown complete.")


app = FastAPI(
    title="DRIFTWISE API",
    description="Continual Multi-Sensor Edge Intelligence for ESP32 with Drift-Aware Model Governance",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health", tags=["Health"])
def health_check():
    db_ok = False
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    finally:
        db.close()
    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.APP_NAME,
        "database": "connected" if db_ok else "error",
    }


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
