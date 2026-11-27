from fastapi import APIRouter

from app.api.v1 import (
    auth,
    dashboard,
    datasets,
    devices,
    drift,
    edge_simulator,
    governance,
    models,
    qr_reports_admin,
    replay_adaptation,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(devices.router)
api_router.include_router(datasets.router)
api_router.include_router(models.router)
api_router.include_router(drift.router)
api_router.include_router(replay_adaptation.router)
api_router.include_router(governance.router)
api_router.include_router(edge_simulator.router)
api_router.include_router(qr_reports_admin.router)
