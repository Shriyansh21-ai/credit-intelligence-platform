"""Add explicit tenant attribution and scope to audit events.

Revision ID: e4f5a6b7c8d9
Revises: d2e3f4a5b6c7
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "e4f5a6b7c8d9"
down_revision: Union[str, Sequence[str], None] = "d2e3f4a5b6c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.add_column(
            sa.Column(
                "scope",
                sa.String(length=16),
                nullable=False,
                server_default="unknown",
            )
        )
        batch_op.add_column(sa.Column("tenant_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_audit_logs_tenant_id_tenants",
            "tenants",
            ["tenant_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_check_constraint(
            "ck_audit_logs_scope_values",
            "scope IN ('tenant', 'platform', 'unknown')",
        )
        batch_op.create_check_constraint(
            "ck_audit_logs_scope_tenant",
            "(scope = 'tenant' AND tenant_id IS NOT NULL) OR "
            "(scope IN ('platform', 'unknown') AND tenant_id IS NULL)",
        )

    op.create_index("ix_audit_logs_scope", "audit_logs", ["scope"])
    op.create_index("ix_audit_logs_tenant_id", "audit_logs", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_logs_tenant_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_scope", table_name="audit_logs")
    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.drop_constraint("ck_audit_logs_scope_tenant", type_="check")
        batch_op.drop_constraint("ck_audit_logs_scope_values", type_="check")
        batch_op.drop_constraint("fk_audit_logs_tenant_id_tenants", type_="foreignkey")
        batch_op.drop_column("tenant_id")
        batch_op.drop_column("scope")
