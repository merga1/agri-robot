from datetime import datetime, timedelta, timezone
import logging
import math
import time
import math
import time
import math
import time
from typing import Optional
from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import SYNCHRONOUS
from sqlalchemy.orm import Session
from .. import models
from ..config import settings

logger = logging.getLogger(__name__)

_RANGE_DELTAS = {
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}

_RANGE_WINDOWS = {
    "1h": "1m",
    "24h": "10m",
    "7d": "1h",
    "30d": "6h",
}

_METRICS = ("moisture", "ph", "temp", "humidity", "n", "p", "k", "battery", "ndvi")

_client = InfluxDBClient(
    url=settings.influx_url,
    token=settings.influx_token,
    org=settings.influx_org,
)
_write = _client.write_api(write_options=SYNCHRONOUS)
_query = _client.query_api()


_MAX_FUTURE_SKEW_SECONDS = 300


def _apply_timestamp(p: Point, ts: Optional[float] = None) -> Point:
    if ts is None or isinstance(ts, bool):
        return p
    try:
        val = float(ts)
    except (TypeError, ValueError):
        return p
    if not math.isfinite(val) or val <= 0:
        return p
    if val > 1e11:
        val /= 1000.0
    if val > time.time() + _MAX_FUTURE_SKEW_SECONDS:
        return p
    return p.time(round(val * 1000), WritePrecision.MS)


def write_soil(device_id: str, data: dict, ts: Optional[float] = None) -> bool:
    if not settings.influx_token:
        return False
    try:
        p = Point("soil").tag("device_id", device_id)
        wrote_field = False
        for k in ("moisture", "ph", "temp", "humidity", "n", "p", "k", "battery"):
            if k in data and data[k] is not None:
                p = p.field(k, float(data[k]))
                wrote_field = True
        if not wrote_field:
            return False
        p = _apply_timestamp(p, ts if ts is not None else data.get("ts"))
        _write.write(bucket=settings.influx_bucket, record=p)
        return True
    except Exception as exc:
        logger.warning("InfluxDB write_soil failed for %s: %s", device_id, exc)
        return False


def write_crop(device_id: str, data: dict, ts: Optional[float] = None) -> bool:
    if not settings.influx_token:
        return False
    if "ndvi" not in data or data["ndvi"] is None:
        return False
    try:
        p = Point("crop").tag("device_id", device_id).field("ndvi", float(data["ndvi"]))
        p = _apply_timestamp(p, ts if ts is not None else data.get("ts"))
        _write.write(bucket=settings.influx_bucket, record=p)
        return True
    except Exception as exc:
        logger.warning("InfluxDB write_crop failed for %s: %s", device_id, exc)
        return False


def latest(device_id: str, db: Optional[Session] = None) -> dict[str, float]:
    if settings.influx_token:
        try:
            q = (
                f'from(bucket:"{settings.influx_bucket}") |> range(start:-24h) '
                f'|> filter(fn:(r)=> r._measurement=="soil" and r.device_id=="{device_id}") |> last()'
            )
            res = {r.get_field(): r.get_value() for t in _query.query(q) for r in t.records}
            if res:
                return res
        except Exception as exc:
            logger.warning("InfluxDB latest query failed for %s: %s", device_id, exc)

    if db is None:
        return {}

    rows = (
        db.query(models.TelemetrySample)
        .filter_by(device_id=device_id)
        .order_by(models.TelemetrySample.ts.desc(), models.TelemetrySample.id.desc())
        .limit(20)
        .all()
    )
    if not rows:
        return {}

    merged: dict[str, float] = {}
    for row in rows:
        for k in ("moisture", "ph", "temp", "humidity", "n", "p", "k", "battery"):
            if k not in merged:
                val = getattr(row, k, None)
                if val is not None:
                    merged[k] = float(val)
    return merged


def series(
    device_id: str,
    metric: str,
    rng: str = "24h",
    db: Optional[Session] = None,
) -> list[dict]:
    safe_range = rng if rng in _RANGE_DELTAS else "24h"
    safe_metric = metric if metric in _METRICS else "moisture"

    if settings.influx_token:
        try:
            measurement = "crop" if safe_metric == "ndvi" else "soil"
            window = _RANGE_WINDOWS[safe_range]
            q = (
                f'from(bucket:"{settings.influx_bucket}") |> range(start:-{safe_range}) '
                f'|> filter(fn:(r)=> r._measurement=="{measurement}" and r.device_id=="{device_id}" and r._field=="{safe_metric}") '
                f'|> aggregateWindow(every: {window}, fn: mean, createEmpty:false)'
            )
            res = [{"t": r.get_time().isoformat(), "v": r.get_value()} for t in _query.query(q) for r in t.records]
            if res:
                return res
        except Exception as exc:
            logger.warning("InfluxDB series query failed for %s (%s): %s", device_id, safe_metric, exc)

    if db is None:
        return []

    cutoff = datetime.utcnow() - _RANGE_DELTAS[safe_range]
    col = getattr(models.TelemetrySample, safe_metric)
    rows = (
        db.query(models.TelemetrySample.ts, col)
        .filter(
            models.TelemetrySample.device_id == device_id,
            models.TelemetrySample.ts >= cutoff,
            col.isnot(None),
        )
        .order_by(models.TelemetrySample.ts.asc(), models.TelemetrySample.id.asc())
        .limit(2000)
        .all()
    )
    return [
        {"t": ts.replace(tzinfo=timezone.utc).isoformat(), "v": float(val)}
        for ts, val in rows
    ]
