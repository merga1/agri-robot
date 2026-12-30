from datetime import datetime
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.database import Base, get_db
from app.main import app
from app.services import mqtt_service


@pytest.fixture()
def alerts_env(monkeypatch):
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

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(mqtt_service, "start", lambda: None)
    monkeypatch.setattr(mqtt_service, "stop", lambda: None)

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _register(client: TestClient, email: str, name: str = "Farmer") -> tuple[dict, int]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": "password123"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    return headers, email


def test_unread_count_and_ack(alerts_env):
    client, TestingSessionLocal = alerts_env
    headers_a, email_a = _register(client, "a@example.com")
    headers_b, email_b = _register(client, "b@example.com")

    db = TestingSessionLocal()
    try:
        user_a = db.query(models.User).filter_by(email=email_a).first()
        user_b = db.query(models.User).filter_by(email=email_b).first()
        a1 = models.Alert(
            owner_id=user_a.id,
            device_id="node-a",
            message="moisture < 25",
            value=18.0,
            created_at=datetime.utcnow(),
            acknowledged=False,
        )
        a2 = models.Alert(
            owner_id=user_a.id,
            device_id="node-a",
            message="temp > 35",
            value=37.0,
            created_at=datetime.utcnow(),
            acknowledged=True,
        )
        b1 = models.Alert(
            owner_id=user_b.id,
            device_id="node-b",
            message="moisture < 25",
            value=12.0,
            created_at=datetime.utcnow(),
            acknowledged=False,
        )
        db.add_all([a1, a2, b1])
        db.commit()
        db.refresh(a1)
        a1_id = a1.id
    finally:
        db.close()

    res = client.get("/api/v1/alerts/unread-count", headers=headers_a)
    assert res.status_code == 200
    assert res.json() == {"count": 1}

    ack_res = client.post(f"/api/v1/alerts/{a1_id}/ack", headers=headers_a)
    assert ack_res.status_code == 200

    res_after = client.get("/api/v1/alerts/unread-count", headers=headers_a)
    assert res_after.status_code == 200
    assert res_after.json() == {"count": 0}

    # User B's unacknowledged alert stays untouched
    res_b = client.get("/api/v1/alerts/unread-count", headers=headers_b)
    assert res_b.json() == {"count": 1}


def test_alert_rule_validation_ownership_and_duplicates(alerts_env):
    client, _ = alerts_env
    headers_a, _ = _register(client, "owner@example.com")
    headers_b, _ = _register(client, "other@example.com")

    client.post(
        "/api/v1/devices",
        headers=headers_a,
        json={"device_id": "node-1", "name": "Node 1", "kind": "soil_node"},
    )

    # Reject unknown/unowned device
    r_unowned = client.post(
        "/api/v1/alert-rules",
        headers=headers_b,
        json={"device_id": "node-1", "metric": "moisture", "operator": "<", "threshold": 25},
    )
    assert r_unowned.status_code == 404

    # Reject invalid operator
    r_bad_op = client.post(
        "/api/v1/alert-rules",
        headers=headers_a,
        json={"device_id": "node-1", "metric": "moisture", "operator": "==", "threshold": 25},
    )
    assert r_bad_op.status_code == 400

    # Create valid rule
    r_ok = client.post(
        "/api/v1/alert-rules",
        headers=headers_a,
        json={"device_id": "node-1", "metric": "moisture", "operator": "<", "threshold": 25},
    )
    assert r_ok.status_code == 200
    rule_id = r_ok.json()["id"]

    # Reject duplicate rule (same owner, device_id, metric, operator)
    r_dup = client.post(
        "/api/v1/alert-rules",
        headers=headers_a,
        json={"device_id": "node-1", "metric": "moisture", "operator": "<", "threshold": 20},
    )
    assert r_dup.status_code == 400

    # Different operator is allowed
    r_gt = client.post(
        "/api/v1/alert-rules",
        headers=headers_a,
        json={"device_id": "node-1", "metric": "moisture", "operator": ">", "threshold": 80},
    )
    assert r_gt.status_code == 200

    # PATCH and DELETE enforce owner-only access
    assert (
        client.patch(
            f"/api/v1/alert-rules/{rule_id}",
            headers=headers_b,
            json={"enabled": False},
        ).status_code
        == 404
    )
    patch_ok = client.patch(
        f"/api/v1/alert-rules/{rule_id}",
        headers=headers_a,
        json={"enabled": False, "threshold": 22.0},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["enabled"] is False
    assert patch_ok.json()["threshold"] == 22.0

    assert client.delete(f"/api/v1/alert-rules/{rule_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/alert-rules/{rule_id}", headers=headers_a).status_code == 200
