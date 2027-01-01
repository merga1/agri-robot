"""add telemetry_samples table for SQL fallback storage

Revision ID: 0006
Revises: 0005
Create Date: 2027-01-01
"""

from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telemetry_samples",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("device_id", sa.String(64)),
        sa.Column("ts", sa.DateTime()),
        sa.Column("moisture", sa.Float(), nullable=True),
        sa.Column("ph", sa.Float(), nullable=True),
        sa.Column("temp", sa.Float(), nullable=True),
        sa.Column("humidity", sa.Float(), nullable=True),
        sa.Column("n", sa.Float(), nullable=True),
        sa.Column("p", sa.Float(), nullable=True),
        sa.Column("k", sa.Float(), nullable=True),
        sa.Column("battery", sa.Float(), nullable=True),
        sa.Column("ndvi", sa.Float(), nullable=True),
    )
    op.create_index("ix_telemetry_samples_device_id", "telemetry_samples", ["device_id"])
    op.create_index("ix_telemetry_samples_ts", "telemetry_samples", ["ts"])


def downgrade() -> None:
    op.drop_index("ix_telemetry_samples_ts", table_name="telemetry_samples")
    op.drop_index("ix_telemetry_samples_device_id", table_name="telemetry_samples")
    op.drop_table("telemetry_samples")
