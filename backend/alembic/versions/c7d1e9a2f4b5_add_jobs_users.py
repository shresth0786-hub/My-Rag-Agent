"""add jobs + users tables (roadmap: queue, auth, RBAC)

Revision ID: c7d1e9a2f4b5
Revises: b35f99144db8
Create Date: 2026-11-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

revision: str = 'c7d1e9a2f4b5'
down_revision: Union[str, None] = 'b35f99144db8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE TYPE jobstatus AS ENUM ('queued','running','completed','failed')")
    op.execute("CREATE TYPE userrole AS ENUM ('admin','user','viewer')")
    op.create_table(
        'jobs',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('job_type', sa.String(32), nullable=False, server_default='ingest'),
        sa.Column('status', sa.Enum('queued', 'running', 'completed', 'failed', name='jobstatus'), nullable=False, server_default='queued'),
        sa.Column('total_files', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('done_files', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('results', JSONB(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('owner_email', sa.String(320), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_jobs_status', 'jobs', ['status'])
    op.create_index('ix_jobs_owner_email', 'jobs', ['owner_email'])
    op.create_table(
        'users',
        sa.Column('id', UUID(as_uuid=True), primary_key=True),
        sa.Column('email', sa.String(320), nullable=False, unique=True),
        sa.Column('password_hash', sa.String(256), nullable=False),
        sa.Column('role', sa.Enum('admin', 'user', 'viewer', name='userrole'), nullable=False, server_default='user'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_users_email', 'users', ['email'])


def downgrade() -> None:
    op.drop_table('users')
    op.drop_table('jobs')
    op.execute("DROP TYPE userrole")
    op.execute("DROP TYPE jobstatus")
