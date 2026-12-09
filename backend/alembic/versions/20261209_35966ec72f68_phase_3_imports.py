"""Phase 3: import statuses, progress and per-row import issues.

Revision ID: 35966ec72f68
Revises: 8c04204fb64e
Create Date: 2026-12-09 12:38:03.617476
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '35966ec72f68'
down_revision: str | None = '8c04204fb64e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('import_row_issues',
    sa.Column('import_job_id', sa.Uuid(), nullable=False),
    sa.Column('row_number', sa.Integer(), nullable=False),
    sa.Column('issue_type', sa.Enum('invalid_row', 'duplicate', 'possible_duplicate', name='import_issue_type', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('field', sa.String(length=100), nullable=True),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('row_data', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('company_id', sa.Uuid(), nullable=True),
    sa.Column('related_company_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_import_row_issues_company_id_companies'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['import_job_id'], ['import_jobs.id'], name=op.f('fk_import_row_issues_import_job_id_import_jobs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['related_company_id'], ['companies.id'], name=op.f('fk_import_row_issues_related_company_id_companies'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_import_row_issues'))
    )
    op.create_index(op.f('ix_import_row_issues_company_id'), 'import_row_issues', ['company_id'], unique=False)
    op.create_index('ix_import_row_issues_job_row', 'import_row_issues', ['import_job_id', 'row_number'], unique=False)
    op.create_index('ix_import_row_issues_job_type_row', 'import_row_issues', ['import_job_id', 'issue_type', 'row_number'], unique=False)
    op.create_index(op.f('ix_import_row_issues_related_company_id'), 'import_row_issues', ['related_company_id'], unique=False)
    # Existing rows (none in practice) get "csv"; new rows always set the format.
    op.add_column('import_jobs', sa.Column('file_format', sa.String(length=10), server_default='csv', nullable=False))
    op.alter_column('import_jobs', 'file_format', server_default=None)
    op.add_column('import_jobs', sa.Column('sheet_name', sa.String(length=255), nullable=True))
    op.add_column('import_jobs', sa.Column('detected_columns', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('import_jobs', sa.Column('processed_rows', sa.Integer(), server_default='0', nullable=False))
    op.alter_column('import_jobs', 'processed_rows', server_default=None)
    op.create_index('ix_import_jobs_created_at', 'import_jobs', ['created_at'], unique=False)
    op.drop_column('import_jobs', 'row_errors')

    # Import jobs get their own status values (awaiting_confirmation, queued, ...).
    op.drop_constraint(op.f('ck_import_jobs_job_status'), 'import_jobs', type_='check')
    op.execute("UPDATE import_jobs SET status = CASE status WHEN 'pending' THEN 'awaiting_confirmation' ELSE status END")
    op.alter_column('import_jobs', 'status', server_default=None)
    op.create_check_constraint(
        'import_status', 'import_jobs',
        "status IN ('awaiting_confirmation', 'queued', 'running', 'completed', 'failed', 'cancelled')",
    )
    op.create_check_constraint(
        'counts_non_negative', 'import_jobs',
        "processed_rows >= 0 AND created_rows >= 0 AND duplicate_rows >= 0 "
        "AND possible_duplicate_rows >= 0 AND error_rows >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(op.f('ck_import_jobs_counts_non_negative'), 'import_jobs', type_='check')
    op.drop_constraint(op.f('ck_import_jobs_import_status'), 'import_jobs', type_='check')
    op.execute(
        "UPDATE import_jobs SET status = CASE status WHEN 'awaiting_confirmation' THEN 'pending' "
        "WHEN 'queued' THEN 'pending' ELSE status END"
    )
    op.create_check_constraint(
        'job_status', 'import_jobs', "status IN ('pending', 'running', 'completed', 'failed', 'cancelled')"
    )
    op.add_column('import_jobs', sa.Column('row_errors', postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=True))
    op.drop_index('ix_import_jobs_created_at', table_name='import_jobs')
    op.drop_column('import_jobs', 'processed_rows')
    op.drop_column('import_jobs', 'detected_columns')
    op.drop_column('import_jobs', 'sheet_name')
    op.drop_column('import_jobs', 'file_format')
    op.drop_index(op.f('ix_import_row_issues_related_company_id'), table_name='import_row_issues')
    op.drop_index('ix_import_row_issues_job_type_row', table_name='import_row_issues')
    op.drop_index('ix_import_row_issues_job_row', table_name='import_row_issues')
    op.drop_index(op.f('ix_import_row_issues_company_id'), table_name='import_row_issues')
    op.drop_table('import_row_issues')
