"""Add candidate storage and candidate-job match records.

Revision ID: 0002_candidate_storage
Revises: 0001_baseline_jobs
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_candidate_storage"
down_revision = "0001_baseline_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidates",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("file_ext", sa.String(length=10), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("profile_json", sa.JSON(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sha256"),
    )
    op.create_index("ix_candidates_status", "candidates", ["status"], unique=False)
    op.create_index(
        "ix_candidates_expires_at",
        "candidates",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_candidates_status_expires",
        "candidates",
        ["status", "expires_at"],
        unique=False,
    )

    op.create_table(
        "candidate_matches",
        sa.Column("candidate_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("job_version", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("confidence", sa.String(length=20), nullable=True),
        sa.Column("profile_hash", sa.String(length=64), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("candidate_id", "job_id", "job_version"),
    )
    op.create_index(
        "ix_candidate_matches_job_version",
        "candidate_matches",
        ["job_id", "job_version"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_candidate_matches_job_version",
        table_name="candidate_matches",
    )
    op.drop_table("candidate_matches")

    op.drop_index("ix_candidates_status_expires", table_name="candidates")
    op.drop_index("ix_candidates_expires_at", table_name="candidates")
    op.drop_index("ix_candidates_status", table_name="candidates")
    op.drop_table("candidates")
