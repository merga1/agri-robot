import os
from pathlib import Path
import subprocess
import sys
import time

import pytest
import sqlalchemy as sa

from app import models
from app.services import influx_service


class _FakeWriteApi:
    def __init__(self):
        self.records = []

    def write(self, bucket, record):
        self.records.append((bucket, record))


def _line_ts(point) -> int | None:
    line = point.to_line_protocol()
    parts = line.split(" ")
    if len(parts) < 3:
        return None
    return int(parts[2])


def test_write_soil_preserves_subsecond_and_ms_timestamps(monkeypatch):
    fake = _FakeWriteApi()
    monkeypatch.setattr(influx_service, "_write", fake)
    monkeypatch.setattr(influx_service.settings, "influx_token", "test-token")

    assert influx_service.write_soil("soil-1", {"moisture": 42.5}, ts=1735000000.25) is True
    assert influx_service.write_soil("soil-1", {"moisture": 41.0}, ts=1735000000.75) is True
    assert influx_service.write_soil("soil-1", {"moisture": 39.0, "ts": 1735000060000}) is True

    t1 = _line_ts(fake.records[0][1])
    t2 = _line_ts(fake.records[1][1])
    t3 = _line_ts(fake.records[2][1])
    assert t1 == 1735000000250
    assert t2 == 1735000000750
    assert t1 != t2
    assert t3 == 1735000060000


def test_write_crop_uses_explicit_and_payload_timestamp(monkeypatch):
    fake = _FakeWriteApi()
    monkeypatch.setattr(influx_service, "_write", fake)
    monkeypatch.setattr(influx_service.settings, "influx_token", "test-token")

    assert influx_service.write_crop("robot-1", {"ndvi": 0.72}, ts=1735001000) is True
    assert influx_service.write_crop("robot-1", {"ndvi": 0.75, "ts": 1735001030}) is True

    assert _line_ts(fake.records[0][1]) == 1735001000000
    assert _line_ts(fake.records[1][1]) == 1735001030000


def test_write_soil_falls_back_on_invalid_future_or_overflow_ts(monkeypatch):
    fake = _FakeWriteApi()
    monkeypatch.setattr(influx_service, "_write", fake)
    monkeypatch.setattr(influx_service.settings, "influx_token", "test-token")

    for bad_ts in (-5, 0, float("nan"), float("inf"), True, time.time() + 3600, 1e30):
        assert influx_service.write_soil("soil-1", {"moisture": 40.0}, ts=bad_ts) is True
    for _, rec in fake.records:
        assert _line_ts(rec) is None


def test_alembic_0007_upgrade_downgrade_and_offline_sql(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "mig_test.db"
    db_url = f"sqlite:///{db_path}"
    env = {**os.environ, "DATABASE_URL": db_url}

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=backend_dir, env=env, check=True)
    engine = sa.create_engine(db_url)
    insp = sa.inspect(engine)
    push_idx = {i["name"]: i for i in insp.get_indexes("push_tokens")}
    sched_idx = {i["name"]: i for i in insp.get_indexes("schedules")}
    assert "ix_push_tokens_user_id" in push_idx
    assert "ix_push_tokens_token" in push_idx and bool(push_idx["ix_push_tokens_token"]["unique"])
    assert "ix_schedules_mission_id" in sched_idx

    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0006"], cwd=backend_dir, env=env, check=True)
    insp = sa.inspect(engine)
    assert "ix_push_tokens_user_id" not in {i["name"] for i in insp.get_indexes("push_tokens")}
    assert "ix_push_tokens_token" not in {i["name"] for i in insp.get_indexes("push_tokens")}
    assert "ix_schedules_mission_id" not in {i["name"] for i in insp.get_indexes("schedules")}
    engine.dispose()

    # Offline SQL generation for both directions
    up_sql = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0006:0007", "--sql"], cwd=backend_dir, env=env, check=True, capture_output=True, text=True).stdout
    dn_sql = subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0007:0006", "--sql"], cwd=backend_dir, env=env, check=True, capture_output=True, text=True).stdout
    assert "ix_push_tokens_token" in up_sql and "CREATE UNIQUE INDEX" in up_sql.upper()
    assert "DROP INDEX" in dn_sql.upper() and "ix_push_tokens_token" in dn_sql


def test_alembic_0007_preserves_model_created_indexes_on_downgrade(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "model_base.db"
    db_url = f"sqlite:///{db_path}"
    engine = sa.create_engine(db_url)
    models.Base.metadata.create_all(engine)
    engine.dispose()

    env = {**os.environ, "DATABASE_URL": db_url}
    subprocess.run([sys.executable, "-m", "alembic", "stamp", "0006"], cwd=backend_dir, env=env, check=True)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=backend_dir, env=env, check=True)
    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0006"], cwd=backend_dir, env=env, check=True)

    engine = sa.create_engine(db_url)
    push_idx = {i["name"]: i for i in sa.inspect(engine).get_indexes("push_tokens")}
    assert "ix_push_tokens_token" in push_idx and bool(push_idx["ix_push_tokens_token"]["unique"])
    engine.dispose()


def test_alembic_0007_raises_on_index_drift(tmp_path):
    backend_dir = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "drift.db"
    db_url = f"sqlite:///{db_path}"
    env = {**os.environ, "DATABASE_URL": db_url}

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0006"], cwd=backend_dir, env=env, check=True)
    engine = sa.create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE INDEX ix_push_tokens_token ON push_tokens (user_id)"))
    engine.dispose()

    res = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert res.returncode != 0
    assert "Schema drift" in (res.stderr + res.stdout)
