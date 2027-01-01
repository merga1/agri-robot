"""add missing indexes for push_tokens and schedules

Revision ID: 0007
Revises: 0006
Create Date: 2027-01-01
"""

from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

_MISSING_INDEXES = (
    ("ix_push_tokens_user_id", "push_tokens", ["user_id"], False),
    ("ix_push_tokens_token", "push_tokens", ["token"], True),
    ("ix_schedules_mission_id", "schedules", ["mission_id"], False),
)
_OWNERSHIP_TABLE = "_alembic_0007_indexes"


def _existing_indexes(bind, table_name: str) -> dict[str, dict]:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return {}
    return {idx["name"]: idx for idx in inspector.get_indexes(table_name) if idx.get("name")}


def _verify_index(table_name: str, index_name: str, existing: dict, columns: list[str], unique: bool) -> None:
    got_cols = list(existing.get("column_names") or [])
    got_unique = bool(existing.get("unique"))
    if got_cols != columns or got_unique != unique:
        raise RuntimeError(
            f"Schema drift on {table_name}.{index_name}: "
            f"expected columns={columns} unique={unique}, found columns={got_cols} unique={got_unique}"
        )


def upgrade() -> None:
    if op.get_context().as_sql:
        # Offline DDL assumes the standard Alembic-managed baseline (0001..0006).
        for index_name, table_name, columns, unique in _MISSING_INDEXES:
            op.create_index(index_name, table_name, columns, unique=unique)
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    created: list[tuple[str, str]] = []
    for index_name, table_name, columns, unique in _MISSING_INDEXES:
        if not inspector.has_table(table_name):
            continue
        existing = _existing_indexes(bind, table_name)
        if index_name in existing:
            _verify_index(table_name, index_name, existing[index_name], columns, unique)
            continue
        op.create_index(index_name, table_name, columns, unique=unique)
        created.append((index_name, table_name))

    if created:
        if not inspector.has_table(_OWNERSHIP_TABLE):
            op.create_table(
                _OWNERSHIP_TABLE,
                sa.Column("index_name", sa.String(128), primary_key=True),
                sa.Column("table_name", sa.String(128), nullable=False),
            )
        meta = sa.table(
            _OWNERSHIP_TABLE,
            sa.column("index_name", sa.String),
            sa.column("table_name", sa.String),
        )
        bind.execute(meta.insert(), [{"index_name": i, "table_name": t} for i, t in created])


def downgrade() -> None:
    if op.get_context().as_sql:
        for index_name, table_name, _columns, _unique in reversed(_MISSING_INDEXES):
            op.drop_index(index_name, table_name=table_name)
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(_OWNERSHIP_TABLE):
        # Nothing owned by 0007 (e.g. database bootstrapped from models.Base.metadata.create_all).
        return

    rows = bind.execute(sa.text(f"SELECT index_name, table_name FROM {_OWNERSHIP_TABLE}")).fetchall()
    owned = {(r[0], r[1]) for r in rows}
    for index_name, table_name, _columns, _unique in reversed(_MISSING_INDEXES):
        if (index_name, table_name) not in owned:
            continue
        if index_name in _existing_indexes(bind, table_name):
            op.drop_index(index_name, table_name=table_name)
    op.drop_table(_OWNERSHIP_TABLE)
