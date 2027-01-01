"""Record which deployment and runtime each worker instance ran.

Revision ID: 20270101_0007
Revises: 20260717_0006
Create Date: 2027-01-01 00:00:00

T-703: RF-703, RNF-001, RNF-009. Sin esta identidad no se puede separar la
cohorte de un despliegue de la del anterior.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20270101_0007"
down_revision: str | None = "20260717_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("worker_instances", sa.Column("deployment_version", sa.Text(), nullable=True))
    op.add_column("worker_instances", sa.Column("agent_runtime", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("worker_instances", "agent_runtime")
    op.drop_column("worker_instances", "deployment_version")
