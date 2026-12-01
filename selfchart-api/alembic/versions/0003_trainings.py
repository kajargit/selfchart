"""trainings

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trainings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("garmin_activity_id", sa.BigInteger(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("activity_type", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=False),
        sa.Column("moving_duration_seconds", sa.Float(), nullable=True),
        sa.Column("distance_m", sa.Float(), nullable=True),
        sa.Column("average_hr", sa.Integer(), nullable=True),
        sa.Column("max_hr", sa.Integer(), nullable=True),
        sa.Column("average_speed", sa.Float(), nullable=True),
        sa.Column("elevation_gain", sa.Float(), nullable=True),
        sa.Column("calories", sa.Integer(), nullable=True),
        sa.Column("hr_zone_1_seconds", sa.Float(), nullable=True),
        sa.Column("hr_zone_2_seconds", sa.Float(), nullable=True),
        sa.Column("hr_zone_3_seconds", sa.Float(), nullable=True),
        sa.Column("hr_zone_4_seconds", sa.Float(), nullable=True),
        sa.Column("hr_zone_5_seconds", sa.Float(), nullable=True),
        sa.Column("raw", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_trainings"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE", name="fk_trainings_user_id_users"),
        sa.UniqueConstraint("user_id", "garmin_activity_id", name="uq_trainings_user_id_garmin_activity_id"),
    )
    op.create_index("ix_trainings_user_id", "trainings", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_trainings_user_id", table_name="trainings")
    op.drop_table("trainings")
