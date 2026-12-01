"""blood pressure readings

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "blood_pressure_readings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("measured_at", sa.DateTime(), nullable=False),
        sa.Column("systolic", sa.Integer(), nullable=False),
        sa.Column("diastolic", sa.Integer(), nullable=False),
        sa.Column("pulse", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_blood_pressure_readings"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE", name="fk_blood_pressure_readings_user_id_users"
        ),
        sa.CheckConstraint("systolic > diastolic", name="ck_blood_pressure_readings_systolic_above_diastolic"),
    )
    op.create_index("ix_blood_pressure_readings_user_id", "blood_pressure_readings", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_blood_pressure_readings_user_id", table_name="blood_pressure_readings")
    op.drop_table("blood_pressure_readings")
