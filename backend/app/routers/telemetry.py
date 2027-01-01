from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from .. import models
from ..database import get_db
from ..security import current_user
from ..services import influx_service

router = APIRouter(prefix="/telemetry", tags=["telemetry"])

ALLOWED_RANGES = {"1h", "24h", "7d", "30d"}
ALLOWED_METRICS = {"moisture", "ph", "temp", "humidity", "n", "p", "k", "battery", "ndvi"}

def _owned(db, user, device_id):
    d = db.query(models.Device).filter_by(device_id=device_id, owner_id=user.id).first()
    if not d: raise HTTPException(404, "Device not found")

@router.get("/{device_id}/latest")
def latest(device_id: str, db: Session = Depends(get_db), user=Depends(current_user)):
    _owned(db, user, device_id)
    return influx_service.latest(device_id, db=db)

@router.get("/{device_id}")
def history(device_id: str, metric: str = "moisture", range: str = "24h",
            db: Session = Depends(get_db), user=Depends(current_user)):
    _owned(db, user, device_id)
    if metric not in ALLOWED_METRICS:
        raise HTTPException(400, "Unsupported telemetry metric")
    if range not in ALLOWED_RANGES:
        raise HTTPException(400, "range must be one of 1h, 24h, 7d, 30d")
    return influx_service.series(device_id, metric, range, db=db)
