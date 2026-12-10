"""Phase 5: AI research tracking (model, prompt, input hash, duration, tokens) and research fields.

Revision ID: b350aa9a4861
Revises: 54a56722817d
Create Date: 2026-12-10 08:02:49.116236
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'b350aa9a4861'
down_revision: str | None = '54a56722817d'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('company_research', sa.Column('customer_segments', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('company_research', sa.Column('expansion_signals', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('company_research', sa.Column('hiring_signals', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('company_research', sa.Column('digital_transformation_signals', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('company_research', sa.Column('potential_challenges', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('company_research', sa.Column('unknown_information', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('company_research', sa.Column('confidence_score', sa.Float(), nullable=True))
    op.add_column('company_research', sa.Column('source_document_ids', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('company_research', sa.Column('input_hash', sa.String(length=64), nullable=True))
    op.add_column('company_research', sa.Column('ai_provider', sa.String(length=50), nullable=True))
    op.add_column('company_research', sa.Column('duration_ms', sa.Integer(), nullable=True))
    op.add_column('company_research', sa.Column('prompt_tokens', sa.Integer(), nullable=True))
    op.add_column('company_research', sa.Column('completion_tokens', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_company_research_input_hash'), 'company_research', ['input_hash'], unique=False)
    op.add_column('research_jobs', sa.Column('trigger', sa.String(length=20), server_default='manual', nullable=False))
    op.alter_column('research_jobs', 'trigger', server_default=None)
    op.add_column('research_jobs', sa.Column('crawl_job_id', sa.Uuid(), nullable=True))
    op.add_column('research_jobs', sa.Column('ai_provider', sa.String(length=50), nullable=True))
    op.add_column('research_jobs', sa.Column('model_name', sa.String(length=255), nullable=True))
    op.add_column('research_jobs', sa.Column('prompt_version', sa.String(length=50), nullable=True))
    op.add_column('research_jobs', sa.Column('input_hash', sa.String(length=64), nullable=True))
    op.add_column('research_jobs', sa.Column('source_count', sa.Integer(), nullable=True))
    op.add_column('research_jobs', sa.Column('input_chars', sa.Integer(), nullable=True))
    op.add_column('research_jobs', sa.Column('attempts', sa.Integer(), server_default='0', nullable=False))
    op.alter_column('research_jobs', 'attempts', server_default=None)
    op.add_column('research_jobs', sa.Column('duration_ms', sa.Integer(), nullable=True))
    op.add_column('research_jobs', sa.Column('prompt_tokens', sa.Integer(), nullable=True))
    op.add_column('research_jobs', sa.Column('completion_tokens', sa.Integer(), nullable=True))
    op.add_column('research_jobs', sa.Column('reused_result', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.alter_column('research_jobs', 'reused_result', server_default=None)
    op.add_column('research_jobs', sa.Column('warnings', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.create_index(op.f('ix_research_jobs_crawl_job_id'), 'research_jobs', ['crawl_job_id'], unique=False)
    op.create_index(op.f('ix_research_jobs_input_hash'), 'research_jobs', ['input_hash'], unique=False)
    op.create_foreign_key(op.f('fk_research_jobs_crawl_job_id_crawl_jobs'), 'research_jobs', 'crawl_jobs', ['crawl_job_id'], ['id'], ondelete='SET NULL', use_alter=True)


def downgrade() -> None:
    op.drop_constraint(op.f('fk_research_jobs_crawl_job_id_crawl_jobs'), 'research_jobs', type_='foreignkey')
    op.drop_index(op.f('ix_research_jobs_input_hash'), table_name='research_jobs')
    op.drop_index(op.f('ix_research_jobs_crawl_job_id'), table_name='research_jobs')
    op.drop_column('research_jobs', 'warnings')
    op.drop_column('research_jobs', 'reused_result')
    op.drop_column('research_jobs', 'completion_tokens')
    op.drop_column('research_jobs', 'prompt_tokens')
    op.drop_column('research_jobs', 'duration_ms')
    op.drop_column('research_jobs', 'attempts')
    op.drop_column('research_jobs', 'input_chars')
    op.drop_column('research_jobs', 'source_count')
    op.drop_column('research_jobs', 'input_hash')
    op.drop_column('research_jobs', 'prompt_version')
    op.drop_column('research_jobs', 'model_name')
    op.drop_column('research_jobs', 'ai_provider')
    op.drop_column('research_jobs', 'crawl_job_id')
    op.drop_column('research_jobs', 'trigger')
    op.drop_index(op.f('ix_company_research_input_hash'), table_name='company_research')
    op.drop_column('company_research', 'completion_tokens')
    op.drop_column('company_research', 'prompt_tokens')
    op.drop_column('company_research', 'duration_ms')
    op.drop_column('company_research', 'ai_provider')
    op.drop_column('company_research', 'input_hash')
    op.drop_column('company_research', 'source_document_ids')
    op.drop_column('company_research', 'confidence_score')
    op.drop_column('company_research', 'unknown_information')
    op.drop_column('company_research', 'potential_challenges')
    op.drop_column('company_research', 'digital_transformation_signals')
    op.drop_column('company_research', 'hiring_signals')
    op.drop_column('company_research', 'expansion_signals')
    op.drop_column('company_research', 'customer_segments')
