"""Add recruitment report metadata.

Revision ID: 0004_reports
Revises: 0003_auth_and_audit_schema
"""

from alembic import op
import sqlalchemy as sa

revision = "0004_reports"
down_revision = "0003_auth_and_audit_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("report_type", sa.String(length=40), nullable=False),
        sa.Column("format", sa.String(length=10), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_path", sa.String(length=500), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column(
            "include_contact",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_reports_report_type",
        "reports",
        ["report_type"],
    )
    op.create_index(
        "ix_reports_job_id",
        "reports",
        ["job_id"],
    )
    op.create_index(
        "ix_reports_created_at",
        "reports",
        ["created_at"],
    )
    op.create_index(
        "ix_reports_job_created",
        "reports",
        ["job_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_reports_job_created", table_name="reports")
    op.drop_index("ix_reports_created_at", table_name="reports")
    op.drop_index("ix_reports_job_id", table_name="reports")
    op.drop_index("ix_reports_report_type", table_name="reports")
    op.drop_table("reports")
