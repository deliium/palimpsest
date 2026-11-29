"""Add the optional scheduler decision receipt to tick commits.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29

The column is nullable, has no default, and is never backfilled. Legacy
commits remain byte-identical and decode through the old journal tag.
Downgrade refuses while any scheduler receipt exists, so a physical commit
cannot be separated from its scheduling decision.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LOG = logging.getLogger("alembic.scheduler_tick_decision")

_TABLE = "tick_commits"
_COLUMN = "scheduler_decision"
_CHECK = "scheduler_decision_size"
_MAX_BYTES = 1_048_576


def upgrade() -> None:
    _LOG.info(
        "scheduler_tick_decision_migration_start revision=%s operation=upgrade",
        revision,
    )
    op.add_column(
        _TABLE,
        sa.Column(_COLUMN, sa.LargeBinary(), nullable=True),
    )
    op.create_check_constraint(
        _CHECK,
        _TABLE,
        (
            f"{_COLUMN} IS NULL OR ("
            f"octet_length({_COLUMN}) >= 1 AND "
            f"octet_length({_COLUMN}) <= {_MAX_BYTES})"
        ),
    )
    _LOG.info(
        "scheduler_tick_decision_migration_complete revision=%s",
        revision,
    )


def downgrade() -> None:
    bind = op.get_bind()
    op.execute(f"LOCK TABLE {_TABLE} IN ACCESS EXCLUSIVE MODE")
    populated = bind.execute(
        sa.text(f"SELECT count(*) FROM {_TABLE} WHERE {_COLUMN} IS NOT NULL")
    ).scalar_one()
    if populated:
        _LOG.error(
            "scheduler_tick_decision_downgrade_refused revision=%s "
            "reason_code=scheduler_decision_rows_present",
            revision,
        )
        raise RuntimeError("scheduler_decision_rows_present")
    op.drop_constraint(_CHECK, _TABLE, type_="check")
    op.drop_column(_TABLE, _COLUMN)
    _LOG.info(
        "scheduler_tick_decision_migration_downgrade revision=%s",
        revision,
    )
