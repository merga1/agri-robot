from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys

import sqlalchemy as sa
from influxdb_client import WritePrecision

from app.services import influx_service


class _FakeWriteApi:
    def __init__(self):
        self.records = []

    def write(self, bucket, record):
        self.records.append((bucket, record))


def test_write_soil_uses_explicit_and_payload_timestamp(monkeypatch):
    fake = _FakeWriteApi()
    monkeypatch.setattr(influx_service, "_write", fake)
    monkeypatch.setattr(influx_service.settings, "influx_token", "test-token")

    sample_ts = 1735000000
    assert influx_service.write_soil("soil-1", {"moisture": 42.5}, ts=sample_ts) is True
    assert influx_service.write_soil("soil-1", {"moisture": 41.0, "ts": sample_ts + 60}) is True

    p1 = fake.records[0][1]
    p2 = fake.records[1][1]
    assert p1._time == datetime.fromtimestamp(sample_ts, tz=timezone.utc)
    assert p1._write_precision == WritePrecision.S
    assert p2._time == datetime.fromtimestamp(sample_ts + 60, tz=timezone.utc)


def test_write_crop_uses_explicit_and_payload_timestamp(monkeypatch):
    fake = _FakeWriteApi()
    monkeypatch.setattr(influx_service, "_write", fake)
    monkeypatch.setattr(influx_service.settings, "influx_token", "test-token")

    sample_ts = 1735001000
    assert influx_service.write_crop("robot-1", {"ndvi": 0.72}, ts=sample_ts) is True
    assert influx_service.write_crop("robot-1", {"ndvi": 0.75, "ts": sample_ts + 30}) is True

    assert fake.records[0][1]._time == datetime.fromtimestamp(sample_ts, tz=timezone.utc)
    assert fake.records[1][1]._time == datetime.fromtimestamp(sample_ts + 30, tz=timezone.utc)


def test_write_soil_ignores_invalid_timestamp(monkeypatch):
    fake = _FakeWriteApi()
    monkeypatch.setattr(influx_service, "_write", fake)
    monkeypatch.setattr(influx_service.settings, "influx_token", "test-token")

    assert influx_service.write_soil("soil-1", {"moisture": 40.0}, ts=-5) is True
    assert fake.records[0][1]._time is None


def test_alembic_0007_adds_and_removes_missing_indexes(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "mig_test.db"
    db_url = f"sqlite:///{db_path}"
    env = {**os.environ, "DATABASE_URL": db_url}

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        check=True,
    )

    engine = sa.create_engine(db_url)
    inspector = sa.inspect(engine)
    push_indexes = {i["name"]: i for i in inspector.get_indexes("push_tokens")}
    sched_indexes = {i["name"]: i for i in inspector.get_indexes("schedules")}
    assert "ix_push_tokens_user_id" in push_indexes
    assert "ix_push_tokens_token" in push_indexes
    assert bool(push_indexes["ix_push_tokens_token"]["unique"]) is True
    assert "ix_schedules_mission_id" in sched_indexes

    subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0006"],
        cwd=backend_dir,
        env=env,
        check=True,
    )
    engine.dispose()
