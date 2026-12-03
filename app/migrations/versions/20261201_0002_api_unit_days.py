"""per-user daily YouTube Data API units (yt_api_unit_days)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01

The app creates this table by itself on startup (create_all). This migration does the same
for deployments that run `alembic upgrade head`, and can be run twice (checkfirst).
"""
from importlib import import_module
from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    from app.models.base import Base

    import_module("app.models")
    table = Base.metadata.tables["yt_api_unit_days"]
    table.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS yt_api_unit_days")
