"""Phase 4: crawl job statuses, per-page crawl records, website discovery status.

Revision ID: 54a56722817d
Revises: 35966ec72f68
Create Date: 2026-12-10 06:27:33.887910
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '54a56722817d'
down_revision: str | None = '35966ec72f68'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('crawl_pages',
    sa.Column('crawl_job_id', sa.Uuid(), nullable=False),
    sa.Column('url', sa.String(length=2048), nullable=False),
    sa.Column('category', sa.Enum('homepage', 'about', 'products', 'services', 'solutions', 'industries', 'careers', 'news', 'contact', name='page_category', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('depth', sa.Integer(), nullable=False),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('queued', 'fetched', 'duplicate', 'failed', 'blocked', 'skipped', name='crawl_page_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('http_status', sa.Integer(), nullable=True),
    sa.Column('final_url', sa.String(length=2048), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('source_document_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['crawl_job_id'], ['crawl_jobs.id'], name=op.f('fk_crawl_pages_crawl_job_id_crawl_jobs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['source_document_id'], ['source_documents.id'], name=op.f('fk_crawl_pages_source_document_id_source_documents'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_crawl_pages'))
    )
    op.create_index('ix_crawl_pages_job_status', 'crawl_pages', ['crawl_job_id', 'status'], unique=False)
    op.create_index('ix_crawl_pages_job_url', 'crawl_pages', ['crawl_job_id', 'url'], unique=True)
    op.create_index(op.f('ix_crawl_pages_source_document_id'), 'crawl_pages', ['source_document_id'], unique=False)
    # Companies without a website need discovery; the rest do not.
    op.add_column('companies', sa.Column('website_discovery_status', sa.String(length=32), server_default='required', nullable=False))
    op.execute("UPDATE companies SET website_discovery_status = 'not_required' WHERE website IS NOT NULL")
    op.alter_column('companies', 'website_discovery_status', server_default=None)
    op.create_check_constraint(
        'website_discovery_status', 'companies', "website_discovery_status IN ('not_required', 'required')"
    )
    op.create_index('ix_companies_website_discovery_status', 'companies', ['website_discovery_status'], unique=False)
    op.add_column('crawl_jobs', sa.Column('scope_domains', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('crawl_jobs', sa.Column('pages_blocked', sa.Integer(), server_default='0', nullable=False))
    op.alter_column('crawl_jobs', 'pages_blocked', server_default=None)
    op.create_check_constraint('pages_blocked_non_negative', 'crawl_jobs', 'pages_blocked >= 0')
    # Crawl jobs get the Phase 4 status set (adds "partial").
    op.drop_constraint(op.f('ck_crawl_jobs_job_status'), 'crawl_jobs', type_='check')
    op.create_check_constraint(
        'crawl_job_status', 'crawl_jobs',
        "status IN ('pending', 'running', 'completed', 'partial', 'failed', 'cancelled')",
    )
    op.add_column('crawl_jobs', sa.Column('requested_by', sa.String(length=255), nullable=True))
    op.add_column('crawl_jobs', sa.Column('cancel_requested_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_crawl_jobs_created_at', 'crawl_jobs', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_constraint(op.f('ck_crawl_jobs_crawl_job_status'), 'crawl_jobs', type_='check')
    op.execute("UPDATE crawl_jobs SET status = 'completed' WHERE status = 'partial'")
    op.create_check_constraint(
        'job_status', 'crawl_jobs', "status IN ('pending', 'running', 'completed', 'failed', 'cancelled')"
    )
    op.drop_constraint(op.f('ck_crawl_jobs_pages_blocked_non_negative'), 'crawl_jobs', type_='check')
    op.drop_constraint(op.f('ck_companies_website_discovery_status'), 'companies', type_='check')
    op.drop_index('ix_crawl_jobs_created_at', table_name='crawl_jobs')
    op.drop_column('crawl_jobs', 'cancel_requested_at')
    op.drop_column('crawl_jobs', 'requested_by')
    op.drop_column('crawl_jobs', 'pages_blocked')
    op.drop_column('crawl_jobs', 'scope_domains')
    op.drop_index('ix_companies_website_discovery_status', table_name='companies')
    op.drop_column('companies', 'website_discovery_status')
    op.drop_index(op.f('ix_crawl_pages_source_document_id'), table_name='crawl_pages')
    op.drop_index('ix_crawl_pages_job_url', table_name='crawl_pages')
    op.drop_index('ix_crawl_pages_job_status', table_name='crawl_pages')
    op.drop_table('crawl_pages')
