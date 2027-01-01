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


def _existing_index_names(bind, table_name: str) -> set[str]:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return set()
    return {idx["name"] for idx in inspector.get_indexes(table_name) if idx.get("name")}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for index_name, table_name, columns, unique in _MISSING_INDEXES:
        if not inspector.has_table(table_name):
            continue
        if index_name not in _existing_index_names(bind, table_name):
            op.create_index(index_name, table_name, columns, unique=unique)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for index_name, table_name, _columns, _unique in reversed(_MISSING_INDEXES):
        if not inspector.has_table(table_name):
            continue
        if index_name in _existing_index_names(bind, table_name):
            op.drop_index(index_name, table_name=table_name)
