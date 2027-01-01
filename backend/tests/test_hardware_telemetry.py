from datetime import datetime, timedelta
import json
import time
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.services import alert_engine, device_status, mqtt_service
from app.services.ws_manager import manager


@pytest.fixture()
def telemetry_env(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    manager.clients.clear()
    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(mqtt_service, "start", lambda: None)
    monkeypatch.setattr(mqtt_service, "stop", lambda: None)
    monkeypatch.setattr(mqtt_service, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(alert_engine, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(settings, "influx_token", "")

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    manager.clients.clear()
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _auth_and_node(client: TestClient, email: str = "lora@example.com") -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={"name": "Farmer", "email": email, "password": "password123"},
    )
    assert r.status_code == 200
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    d = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"device_id": "node-1", "name": "LoRa Node 1", "kind": "soil_node"},
    )
    assert d.status_code == 200
    return headers


def test_soil_telemetry_bounds_and_sql_fallback(telemetry_env):
    client, _ = telemetry_env
    headers = _auth_and_node(client)

    ts_now = int(time.time())
    # Out-of-bounds pH=99.0 and temp=200.0 stripped; moisture=39.4 and n=15.2 saved
    mqtt_service._on_message(
        None,
        None,
        SimpleNamespace(
            topic="agri/node-1/telemetry/soil",
            payload=json.dumps(
                {
                    "ts": ts_now,
                    "moisture": 39.4,
                    "ph": 99.0,
                    "temp": 200.0,
                    "n": 15.2,
                    "battery": 3.88,
                }
            ).encode("utf-8"),
        ),
    )

    # Crop telemetry (NDVI) persisted as well
    mqtt_service._on_message(
        None,
        None,
        SimpleNamespace(
            topic="agri/node-1/telemetry/crop",
            payload=json.dumps({"ts": ts_now, "ndvi": 0.67}).encode("utf-8"),
        ),
    )

    latest_res = client.get("/api/v1/telemetry/node-1/latest", headers=headers)
    assert latest_res.status_code == 200
    latest = latest_res.json()
    assert latest["moisture"] == 39.4
    assert latest["n"] == 15.2
    assert latest["battery"] == 3.88
    assert "ph" not in latest
    assert "temp" not in latest

    series_res = client.get(
        "/api/v1/telemetry/node-1?metric=moisture&range=24h",
        headers=headers,
    )
    assert series_res.status_code == 200
    assert len(series_res.json()) == 1
    assert series_res.json()[0]["v"] == 39.4

    ndvi_res = client.get(
        "/api/v1/telemetry/node-1?metric=ndvi&range=1h",
        headers=headers,
    )
    assert ndvi_res.status_code == 200
    assert len(ndvi_res.json()) == 1
    assert ndvi_res.json()[0]["v"] == 0.67

    # Invalid range or metric rejected cleanly
    assert (
        client.get("/api/v1/telemetry/node-1?metric=moisture&range=99y", headers=headers).status_code
        == 400
    )
    assert (
        client.get("/api/v1/telemetry/node-1?metric=bad&range=24h", headers=headers).status_code
        == 400
    )


def test_soil_node_staleness_marks_offline(telemetry_env):
    client, TestingSessionLocal = telemetry_env
    _auth_and_node(client, email="stale@example.com")

    now = datetime.utcnow()
    db = TestingSessionLocal()
    try:
        node = db.query(models.Device).filter_by(device_id="node-1").first()
        node.online = True
        node.last_seen = now - timedelta(seconds=1000)
        db.commit()

        marked = device_status.check_offline_soil_nodes(db=db, now=now, offline_seconds=900)
        assert marked == 1
        db.refresh(node)
        assert node.online is False
    finally:
        db.close()
