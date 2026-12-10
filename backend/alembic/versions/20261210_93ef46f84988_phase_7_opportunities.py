"""Phase 7: opportunity fields (evidence, scores, review), product details, discovery jobs.

Revision ID: 93ef46f84988
Revises: df94b3dd4cda
Create Date: 2026-12-10 11:22:42.185963
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '93ef46f84988'
down_revision: str | None = 'df94b3dd4cda'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('opportunities', sa.Column('discovery_job_id', sa.Uuid(), nullable=True))
    op.add_column('opportunities', sa.Column('product_name', sa.String(length=255), nullable=True))
    op.add_column('opportunities', sa.Column('problem_basis', sa.String(length=32), server_default='hypothesis', nullable=False))
    op.alter_column('opportunities', 'problem_basis', server_default=None)
    op.create_check_constraint('problem_basis', 'opportunities', "problem_basis IN ('verified_fact', 'inference', 'hypothesis')")
    op.add_column('opportunities', sa.Column('supporting_source_urls', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.alter_column('opportunities', 'suggested_solution', new_column_name='proposed_solution')  # spec name, data kept
    op.add_column('opportunities', sa.Column('expected_business_outcome', sa.Text(), nullable=True))
    op.add_column('opportunities', sa.Column('assumptions', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('opportunities', sa.Column('missing_information', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('opportunities', sa.Column('suggested_sales_questions', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('opportunities', sa.Column('confidence_score', sa.Float(), nullable=True))
    op.add_column('opportunities', sa.Column('priority_score', sa.Float(), nullable=True))
    op.add_column('opportunities', sa.Column('score_details', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('opportunities', sa.Column('dedup_key', sa.String(length=255), nullable=True))
    op.add_column('opportunities', sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.alter_column('opportunities', 'is_active', server_default=None)
    op.add_column('opportunities', sa.Column('ai_original', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('opportunities', sa.Column('edited_by', sa.String(length=255), nullable=True))
    op.add_column('opportunities', sa.Column('edited_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('opportunities', sa.Column('rejection_reason', sa.String(length=32), nullable=True))
    op.create_check_constraint(
        'rejection_reason', 'opportunities',
        "rejection_reason IS NULL OR rejection_reason IN ('not_relevant', 'wrong_product', 'insufficient_evidence', "
        "'incorrect_facts', 'already_customer', 'bad_timing', 'other')",
    )
    op.create_check_constraint('confidence_score_range', 'opportunities', 'confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)')
    op.create_check_constraint('priority_score_range', 'opportunities', 'priority_score IS NULL OR (priority_score >= 0 AND priority_score <= 100)')
    op.add_column('opportunities', sa.Column('reviewed_by', sa.String(length=255), nullable=True))
    op.create_index('ix_opportunities_active_priority', 'opportunities', ['is_active', 'priority_score'], unique=False)
    op.create_index(op.f('ix_opportunities_dedup_key'), 'opportunities', ['dedup_key'], unique=False)
    op.create_index(op.f('ix_opportunities_discovery_job_id'), 'opportunities', ['discovery_job_id'], unique=False)
    op.create_foreign_key(op.f('fk_opportunities_discovery_job_id_research_jobs'), 'opportunities', 'research_jobs', ['discovery_job_id'], ['id'], ondelete='SET NULL')
    op.add_column('products_and_services', sa.Column('target_company_types', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('products_and_services', sa.Column('business_outcomes', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('products_and_services', sa.Column('operational_challenges', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('products_and_services', sa.Column('disqualifying_conditions', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('research_jobs', sa.Column('kind', sa.String(length=30), server_default='company_research', nullable=False))
    op.alter_column('research_jobs', 'kind', server_default=None)
    op.create_index(op.f('ix_research_jobs_kind'), 'research_jobs', ['kind'], unique=False)


def downgrade() -> None:
    op.execute("DELETE FROM research_jobs WHERE kind = 'opportunity_discovery'")
    for name in ('problem_basis', 'rejection_reason', 'confidence_score_range', 'priority_score_range'):
        op.drop_constraint(op.f(f'ck_opportunities_{name}'), 'opportunities', type_='check')
    op.alter_column('opportunities', 'proposed_solution', new_column_name='suggested_solution')
    op.drop_index(op.f('ix_research_jobs_kind'), table_name='research_jobs')
    op.drop_column('research_jobs', 'kind')
    op.drop_column('products_and_services', 'disqualifying_conditions')
    op.drop_column('products_and_services', 'operational_challenges')
    op.drop_column('products_and_services', 'business_outcomes')
    op.drop_column('products_and_services', 'target_company_types')
    op.drop_constraint(op.f('fk_opportunities_discovery_job_id_research_jobs'), 'opportunities', type_='foreignkey')
    op.drop_index(op.f('ix_opportunities_discovery_job_id'), table_name='opportunities')
    op.drop_index(op.f('ix_opportunities_dedup_key'), table_name='opportunities')
    op.drop_index('ix_opportunities_active_priority', table_name='opportunities')
    op.drop_column('opportunities', 'reviewed_by')
    op.drop_column('opportunities', 'rejection_reason')
    op.drop_column('opportunities', 'edited_at')
    op.drop_column('opportunities', 'edited_by')
    op.drop_column('opportunities', 'ai_original')
    op.drop_column('opportunities', 'is_active')
    op.drop_column('opportunities', 'dedup_key')
    op.drop_column('opportunities', 'score_details')
    op.drop_column('opportunities', 'priority_score')
    op.drop_column('opportunities', 'confidence_score')
    op.drop_column('opportunities', 'suggested_sales_questions')
    op.drop_column('opportunities', 'missing_information')
    op.drop_column('opportunities', 'assumptions')
    op.drop_column('opportunities', 'expected_business_outcome')
    op.drop_column('opportunities', 'supporting_source_urls')
    op.drop_column('opportunities', 'problem_basis')
    op.drop_column('opportunities', 'product_name')
    op.drop_column('opportunities', 'discovery_job_id')
