"""Phase 6: ICP versions with notes, qualification breakdowns, coverage, input hash and new statuses.

Revision ID: df94b3dd4cda
Revises: b350aa9a4861
Create Date: 2026-12-10 09:40:52.639416
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'df94b3dd4cda'
down_revision: str | None = 'b350aa9a4861'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('icp_configurations', sa.Column('created_by', sa.String(length=255), nullable=True))
    op.add_column('icp_configurations', sa.Column('change_note', sa.Text(), nullable=True))
    op.add_column('lead_qualifications', sa.Column('score_breakdown', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('lead_qualifications', sa.Column('disqualification_reasons', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('lead_qualifications', sa.Column('signal_adjustments', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True))
    op.add_column('lead_qualifications', sa.Column('coverage', sa.Float(), nullable=True))
    op.add_column('lead_qualifications', sa.Column('input_hash', sa.String(length=64), nullable=True))
    op.add_column('lead_qualifications', sa.Column('engine_version', sa.String(length=50), nullable=True))
    op.add_column('lead_qualifications', sa.Column('is_current', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.alter_column('lead_qualifications', 'is_current', server_default=None)
    op.create_check_constraint('coverage_range', 'lead_qualifications', 'coverage IS NULL OR (coverage >= 0 AND coverage <= 1)')
    # Phase 6 statuses: strong/potential/weak fit, disqualified, needs review.
    op.drop_constraint(op.f('ck_lead_qualifications_qualification_status'), 'lead_qualifications', type_='check')
    op.execute(
        "UPDATE lead_qualifications SET qualification_status = CASE qualification_status "
        "WHEN 'qualified' THEN 'strong_fit' WHEN 'partially_qualified' THEN 'potential_fit' "
        "WHEN 'not_qualified' THEN 'weak_fit' ELSE qualification_status END"
    )
    op.create_check_constraint(
        'qualification_status', 'lead_qualifications',
        "qualification_status IN ('strong_fit', 'potential_fit', 'weak_fit', 'disqualified', 'needs_review')",
    )
    op.create_index('ix_lead_qualifications_current', 'lead_qualifications', ['is_current', 'icp_configuration_id'], unique=False)
    op.create_index(op.f('ix_lead_qualifications_input_hash'), 'lead_qualifications', ['input_hash'], unique=False)


def downgrade() -> None:
    op.drop_constraint(op.f('ck_lead_qualifications_qualification_status'), 'lead_qualifications', type_='check')
    op.execute(
        "UPDATE lead_qualifications SET qualification_status = CASE qualification_status "
        "WHEN 'strong_fit' THEN 'qualified' WHEN 'potential_fit' THEN 'partially_qualified' "
        "WHEN 'weak_fit' THEN 'not_qualified' WHEN 'disqualified' THEN 'not_qualified' ELSE qualification_status END"
    )
    op.create_check_constraint(
        'qualification_status', 'lead_qualifications',
        "qualification_status IN ('qualified', 'partially_qualified', 'not_qualified', 'needs_review')",
    )
    op.drop_constraint(op.f('ck_lead_qualifications_coverage_range'), 'lead_qualifications', type_='check')
    op.drop_index(op.f('ix_lead_qualifications_input_hash'), table_name='lead_qualifications')
    op.drop_index('ix_lead_qualifications_current', table_name='lead_qualifications')
    op.drop_column('lead_qualifications', 'is_current')
    op.drop_column('lead_qualifications', 'engine_version')
    op.drop_column('lead_qualifications', 'input_hash')
    op.drop_column('lead_qualifications', 'coverage')
    op.drop_column('lead_qualifications', 'signal_adjustments')
    op.drop_column('lead_qualifications', 'disqualification_reasons')
    op.drop_column('lead_qualifications', 'score_breakdown')
    op.drop_column('icp_configurations', 'change_note')
    op.drop_column('icp_configurations', 'created_by')
