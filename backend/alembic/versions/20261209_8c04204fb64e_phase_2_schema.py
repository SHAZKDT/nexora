"""Phase 2 schema: users, imports, jobs, evidence, research, qualification, opportunities,
contacts, ICP and products; company fields renamed to the Phase 2 spec (data preserved).

Revision ID: 8c04204fb64e
Revises: c89b34379ffc
Create Date: 2026-12-09 12:22:29.653384
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '8c04204fb64e'
down_revision: str | None = 'c89b34379ffc'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('products_and_services',
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('category', sa.String(length=100), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('target_industries', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('problems_solved', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('keywords', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_products_and_services')),
    sa.UniqueConstraint('name', name=op.f('uq_products_and_services_name'))
    )
    op.create_index(op.f('ix_products_and_services_category'), 'products_and_services', ['category'], unique=False)
    op.create_table('users',
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('full_name', sa.String(length=255), nullable=False),
    sa.Column('role', sa.Enum('admin', 'manager', 'sales', name='user_role', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table('icp_configurations',
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('criteria', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('created_by_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_icp_configurations_created_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_icp_configurations')),
    sa.UniqueConstraint('name', 'version', name='uq_icp_configurations_name_version')
    )
    op.create_index(op.f('ix_icp_configurations_created_by_id'), 'icp_configurations', ['created_by_id'], unique=False)
    op.create_index('uq_icp_configurations_single_active', 'icp_configurations', ['is_active'], unique=True, postgresql_where=sa.text('is_active'), sqlite_where=sa.text('is_active'))
    op.create_table('research_jobs',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.Enum('pending', 'running', 'completed', 'failed', 'cancelled', name='job_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('requested_by_id', sa.Uuid(), nullable=True),
    sa.Column('celery_task_id', sa.String(length=64), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_research_jobs_company_id_companies'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name=op.f('fk_research_jobs_requested_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_research_jobs'))
    )
    op.create_index(op.f('ix_research_jobs_company_id'), 'research_jobs', ['company_id'], unique=False)
    op.create_index(op.f('ix_research_jobs_requested_by_id'), 'research_jobs', ['requested_by_id'], unique=False)
    op.create_index(op.f('ix_research_jobs_status'), 'research_jobs', ['status'], unique=False)
    op.create_table('uploaded_files',
    sa.Column('original_filename', sa.String(length=255), nullable=False),
    sa.Column('stored_path', sa.String(length=1024), nullable=False),
    sa.Column('content_type', sa.String(length=255), nullable=True),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('uploaded_by_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('size_bytes >= 0', name=op.f('ck_uploaded_files_size_non_negative')),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], name=op.f('fk_uploaded_files_uploaded_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_uploaded_files')),
    sa.UniqueConstraint('stored_path', name=op.f('uq_uploaded_files_stored_path'))
    )
    op.create_index(op.f('ix_uploaded_files_sha256'), 'uploaded_files', ['sha256'], unique=False)
    op.create_index(op.f('ix_uploaded_files_uploaded_by_id'), 'uploaded_files', ['uploaded_by_id'], unique=False)
    op.create_table('company_research',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('research_job_id', sa.Uuid(), nullable=True),
    sa.Column('research_summary', sa.Text(), nullable=True),
    sa.Column('business_model', sa.Text(), nullable=True),
    sa.Column('products_and_services', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('industries_served', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('locations', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('technologies', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('operational_signals', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('growth_signals', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('research_confidence', sa.Enum('high', 'medium', 'low', 'unknown', name='confidence_level', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('evidence_references', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('model_name', sa.String(length=255), nullable=True),
    sa.Column('prompt_version', sa.String(length=50), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_company_research_company_id_companies'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['research_job_id'], ['research_jobs.id'], name=op.f('fk_company_research_research_job_id_research_jobs'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_company_research'))
    )
    op.create_index('ix_company_research_company_id_created_at', 'company_research', ['company_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_company_research_research_job_id'), 'company_research', ['research_job_id'], unique=False)
    op.create_table('crawl_jobs',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('research_job_id', sa.Uuid(), nullable=True),
    sa.Column('company_website_id', sa.Uuid(), nullable=True),
    sa.Column('start_url', sa.String(length=2048), nullable=False),
    sa.Column('status', sa.Enum('pending', 'running', 'completed', 'failed', 'cancelled', name='job_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('robots_allowed', sa.Boolean(), nullable=True),
    sa.Column('pages_discovered', sa.Integer(), nullable=False),
    sa.Column('pages_fetched', sa.Integer(), nullable=False),
    sa.Column('pages_failed', sa.Integer(), nullable=False),
    sa.Column('celery_task_id', sa.String(length=64), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('pages_discovered >= 0 AND pages_fetched >= 0 AND pages_failed >= 0', name=op.f('ck_crawl_jobs_page_counts_non_negative')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_crawl_jobs_company_id_companies'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['company_website_id'], ['company_websites.id'], name=op.f('fk_crawl_jobs_company_website_id_company_websites'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['research_job_id'], ['research_jobs.id'], name=op.f('fk_crawl_jobs_research_job_id_research_jobs'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_crawl_jobs'))
    )
    op.create_index(op.f('ix_crawl_jobs_company_id'), 'crawl_jobs', ['company_id'], unique=False)
    op.create_index(op.f('ix_crawl_jobs_company_website_id'), 'crawl_jobs', ['company_website_id'], unique=False)
    op.create_index(op.f('ix_crawl_jobs_research_job_id'), 'crawl_jobs', ['research_job_id'], unique=False)
    op.create_index(op.f('ix_crawl_jobs_status'), 'crawl_jobs', ['status'], unique=False)
    op.create_table('import_jobs',
    sa.Column('uploaded_file_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.Enum('pending', 'running', 'completed', 'failed', 'cancelled', name='job_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('column_mapping', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('total_rows', sa.Integer(), nullable=False),
    sa.Column('created_rows', sa.Integer(), nullable=False),
    sa.Column('duplicate_rows', sa.Integer(), nullable=False),
    sa.Column('possible_duplicate_rows', sa.Integer(), nullable=False),
    sa.Column('error_rows', sa.Integer(), nullable=False),
    sa.Column('row_errors', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('celery_task_id', sa.String(length=64), nullable=True),
    sa.Column('created_by_id', sa.Uuid(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_import_jobs_created_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['uploaded_file_id'], ['uploaded_files.id'], name=op.f('fk_import_jobs_uploaded_file_id_uploaded_files'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_import_jobs'))
    )
    op.create_index(op.f('ix_import_jobs_created_by_id'), 'import_jobs', ['created_by_id'], unique=False)
    op.create_index(op.f('ix_import_jobs_status'), 'import_jobs', ['status'], unique=False)
    op.create_index(op.f('ix_import_jobs_uploaded_file_id'), 'import_jobs', ['uploaded_file_id'], unique=False)
    op.create_table('lead_qualifications',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('icp_configuration_id', sa.Uuid(), nullable=True),
    sa.Column('company_research_id', sa.Uuid(), nullable=True),
    sa.Column('icp_score', sa.Float(), nullable=True),
    sa.Column('icp_version', sa.Integer(), nullable=True),
    sa.Column('qualification_status', sa.Enum('qualified', 'partially_qualified', 'not_qualified', 'needs_review', name='qualification_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('positive_signals', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('negative_signals', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('missing_information', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('explanation', sa.Text(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('icp_score IS NULL OR (icp_score >= 0 AND icp_score <= 100)', name=op.f('ck_lead_qualifications_icp_score_range')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_lead_qualifications_company_id_companies'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['company_research_id'], ['company_research.id'], name=op.f('fk_lead_qualifications_company_research_id_company_research'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['icp_configuration_id'], ['icp_configurations.id'], name=op.f('fk_lead_qualifications_icp_configuration_id_icp_configurations'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_lead_qualifications'))
    )
    op.create_index('ix_lead_qualifications_company_id_created_at', 'lead_qualifications', ['company_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_lead_qualifications_company_research_id'), 'lead_qualifications', ['company_research_id'], unique=False)
    op.create_index(op.f('ix_lead_qualifications_icp_configuration_id'), 'lead_qualifications', ['icp_configuration_id'], unique=False)
    op.create_index('ix_lead_qualifications_icp_score', 'lead_qualifications', ['icp_score'], unique=False)
    op.create_index('ix_lead_qualifications_qualification_status', 'lead_qualifications', ['qualification_status'], unique=False)
    op.create_table('opportunities',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('company_research_id', sa.Uuid(), nullable=True),
    sa.Column('product_and_service_id', sa.Uuid(), nullable=True),
    sa.Column('opportunity_title', sa.String(length=255), nullable=False),
    sa.Column('opportunity_description', sa.Text(), nullable=True),
    sa.Column('opportunity_category', sa.String(length=100), nullable=True),
    sa.Column('business_problem', sa.Text(), nullable=True),
    sa.Column('suggested_solution', sa.Text(), nullable=True),
    sa.Column('evidence', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('confidence', sa.Enum('high', 'medium', 'low', 'unknown', name='confidence_level', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('priority', sa.Enum('high', 'medium', 'low', name='priority', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('review_status', sa.Enum('pending_review', 'accepted', 'rejected', 'needs_more_info', name='review_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('reviewed_by_id', sa.Uuid(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('review_notes', sa.Text(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_opportunities_company_id_companies'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['company_research_id'], ['company_research.id'], name=op.f('fk_opportunities_company_research_id_company_research'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['product_and_service_id'], ['products_and_services.id'], name=op.f('fk_opportunities_product_and_service_id_products_and_services'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['reviewed_by_id'], ['users.id'], name=op.f('fk_opportunities_reviewed_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_opportunities'))
    )
    op.create_index(op.f('ix_opportunities_company_id'), 'opportunities', ['company_id'], unique=False)
    op.create_index(op.f('ix_opportunities_company_research_id'), 'opportunities', ['company_research_id'], unique=False)
    op.create_index('ix_opportunities_opportunity_category', 'opportunities', ['opportunity_category'], unique=False)
    op.create_index('ix_opportunities_priority', 'opportunities', ['priority'], unique=False)
    op.create_index(op.f('ix_opportunities_product_and_service_id'), 'opportunities', ['product_and_service_id'], unique=False)
    op.create_index('ix_opportunities_review_status', 'opportunities', ['review_status'], unique=False)
    op.create_index(op.f('ix_opportunities_reviewed_by_id'), 'opportunities', ['reviewed_by_id'], unique=False)
    op.create_table('source_documents',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('crawl_job_id', sa.Uuid(), nullable=True),
    sa.Column('source_url', sa.String(length=2048), nullable=True),
    sa.Column('source_type', sa.Enum('website_page', 'uploaded_file', 'search_result', 'manual_note', name='source_type', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('page_title', sa.String(length=1024), nullable=True),
    sa.Column('extracted_text', sa.Text(), nullable=True),
    sa.Column('content_hash', sa.String(length=64), nullable=True),
    sa.Column('http_status', sa.Integer(), nullable=True),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('crawl_status', sa.Enum('fetched', 'failed', 'blocked_by_robots', 'skipped', name='crawl_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('evidence_metadata', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_source_documents_company_id_companies'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['crawl_job_id'], ['crawl_jobs.id'], name=op.f('fk_source_documents_crawl_job_id_crawl_jobs'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_source_documents'))
    )
    op.create_index(op.f('ix_source_documents_company_id'), 'source_documents', ['company_id'], unique=False)
    op.create_index('ix_source_documents_company_id_content_hash', 'source_documents', ['company_id', 'content_hash'], unique=False)
    op.create_index(op.f('ix_source_documents_crawl_job_id'), 'source_documents', ['crawl_job_id'], unique=False)
    op.create_index('ix_source_documents_crawl_status', 'source_documents', ['crawl_status'], unique=False)
    op.create_index('ix_source_documents_source_url', 'source_documents', ['source_url'], unique=False)
    op.create_table('contacts',
    sa.Column('company_id', sa.Uuid(), nullable=False),
    sa.Column('full_name', sa.String(length=255), nullable=False),
    sa.Column('job_title', sa.String(length=255), nullable=True),
    sa.Column('email', sa.String(length=320), nullable=True),
    sa.Column('phone', sa.String(length=50), nullable=True),
    sa.Column('linkedin_url', sa.String(length=2048), nullable=True),
    sa.Column('source', sa.Enum('uploaded', 'manual', 'website', name='contact_source', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('source_document_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("source <> 'website' OR source_document_id IS NOT NULL", name=op.f('ck_contacts_website_contact_needs_source')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_contacts_company_id_companies'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['source_document_id'], ['source_documents.id'], name=op.f('fk_contacts_source_document_id_source_documents'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_contacts'))
    )
    op.create_index(op.f('ix_contacts_company_id'), 'contacts', ['company_id'], unique=False)
    op.create_index('ix_contacts_email', 'contacts', ['email'], unique=False)
    op.create_index(op.f('ix_contacts_source_document_id'), 'contacts', ['source_document_id'], unique=False)
    # --- audit_logs: link to users; json -> jsonb ---
    op.add_column('audit_logs', sa.Column('actor_user_id', sa.Uuid(), nullable=True))
    op.alter_column('audit_logs', 'details',
               existing_type=postgresql.JSON(astext_type=sa.Text()),
               type_=postgresql.JSONB(astext_type=sa.Text()),
               existing_nullable=True,
               postgresql_using='details::jsonb')
    op.create_index(op.f('ix_audit_logs_actor_user_id'), 'audit_logs', ['actor_user_id'], unique=False)
    op.create_foreign_key(op.f('fk_audit_logs_actor_user_id_users'), 'audit_logs', 'users', ['actor_user_id'], ['id'], ondelete='SET NULL')

    # --- companies: renames keep existing data ---
    op.alter_column('companies', 'name', new_column_name='company_name')
    op.alter_column('companies', 'industry_input', new_column_name='industry')
    # The CHECK constraint ck_companies_company_status follows the renamed column automatically.
    op.alter_column('companies', 'status', new_column_name='company_status')
    op.add_column('companies', sa.Column('website', sa.String(length=2048), nullable=True))
    op.add_column('companies', sa.Column('company_description', sa.Text(), nullable=True))
    op.add_column('companies', sa.Column('employee_range', sa.String(length=50), nullable=True))
    op.add_column('companies', sa.Column('revenue_range', sa.String(length=50), nullable=True))
    op.add_column('companies', sa.Column('linkedin_url', sa.String(length=2048), nullable=True))
    op.add_column('companies', sa.Column('duplicate_status', sa.String(length=32), server_default='none', nullable=False))
    op.alter_column('companies', 'duplicate_status', server_default=None)
    op.create_check_constraint('duplicate_status', 'companies',
                               "duplicate_status IN ('none', 'possible_duplicate', 'reviewed_distinct')")
    op.add_column('companies', sa.Column('possible_duplicate_of_id', sa.Uuid(), nullable=True))
    op.add_column('companies', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "UPDATE companies c SET website = w.url FROM company_websites w "
        "WHERE w.company_id = c.id AND w.is_primary"
    )
    op.drop_index(op.f('ix_companies_normalized_name'), table_name='companies')
    op.drop_constraint(op.f('uq_companies_primary_domain'), 'companies', type_='unique')
    op.create_index('ix_companies_company_status', 'companies', ['company_status'], unique=False)
    op.create_index('ix_companies_country', 'companies', ['country'], unique=False)
    op.create_index('ix_companies_created_at', 'companies', ['created_at'], unique=False)
    op.create_index('ix_companies_deleted_at', 'companies', ['deleted_at'], unique=False)
    op.create_index('ix_companies_duplicate_status', 'companies', ['duplicate_status'], unique=False)
    op.create_index('ix_companies_industry', 'companies', ['industry'], unique=False)
    op.create_index('ix_companies_possible_duplicate_of_id', 'companies', ['possible_duplicate_of_id'], unique=False)
    op.create_index('uq_companies_primary_domain_active', 'companies', ['primary_domain'], unique=True, postgresql_where=sa.text('deleted_at IS NULL'), sqlite_where=sa.text('deleted_at IS NULL'))
    op.create_foreign_key(op.f('fk_companies_possible_duplicate_of_id_companies'), 'companies', 'companies', ['possible_duplicate_of_id'], ['id'], ondelete='SET NULL')

    # --- company_websites: url -> website_url, is_primary -> website_type, verified -> verification_status ---
    op.alter_column('company_websites', 'url', new_column_name='website_url')
    op.add_column('company_websites', sa.Column('website_type', sa.String(length=32), server_default='secondary', nullable=False))
    op.add_column('company_websites', sa.Column('verification_status', sa.String(length=32), server_default='unverified', nullable=False))
    op.execute("UPDATE company_websites SET website_type = 'primary' WHERE is_primary")
    op.execute("UPDATE company_websites SET verification_status = 'verified' WHERE verified")
    op.alter_column('company_websites', 'website_type', server_default=None)
    op.alter_column('company_websites', 'verification_status', server_default=None)
    op.create_check_constraint('website_type', 'company_websites',
                               "website_type IN ('primary', 'secondary', 'regional', 'product', 'other')")
    op.create_check_constraint('verification_status', 'company_websites',
                               "verification_status IN ('unverified', 'verified', 'rejected')")
    op.drop_column('company_websites', 'verified')
    op.drop_column('company_websites', 'is_primary')


def downgrade() -> None:
    # --- company_websites ---
    op.add_column('company_websites', sa.Column('is_primary', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column('company_websites', sa.Column('verified', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.execute("UPDATE company_websites SET is_primary = (website_type = 'primary'), verified = (verification_status = 'verified')")
    op.alter_column('company_websites', 'is_primary', server_default=None)
    op.alter_column('company_websites', 'verified', server_default=None)
    op.drop_constraint(op.f('ck_company_websites_verification_status'), 'company_websites', type_='check')
    op.drop_constraint(op.f('ck_company_websites_website_type'), 'company_websites', type_='check')
    op.drop_column('company_websites', 'verification_status')
    op.drop_column('company_websites', 'website_type')
    op.alter_column('company_websites', 'website_url', new_column_name='url')

    # --- companies (soft-deleted rows are removed: the old schema cannot represent them) ---
    op.drop_constraint(op.f('fk_companies_possible_duplicate_of_id_companies'), 'companies', type_='foreignkey')
    op.drop_index('uq_companies_primary_domain_active', table_name='companies', postgresql_where=sa.text('deleted_at IS NULL'), sqlite_where=sa.text('deleted_at IS NULL'))
    op.drop_index('ix_companies_possible_duplicate_of_id', table_name='companies')
    op.drop_index('ix_companies_industry', table_name='companies')
    op.drop_index('ix_companies_duplicate_status', table_name='companies')
    op.drop_index('ix_companies_deleted_at', table_name='companies')
    op.drop_index('ix_companies_created_at', table_name='companies')
    op.drop_index('ix_companies_country', table_name='companies')
    op.drop_index('ix_companies_company_status', table_name='companies')
    op.execute("DELETE FROM companies WHERE deleted_at IS NOT NULL")
    op.create_unique_constraint(op.f('uq_companies_primary_domain'), 'companies', ['primary_domain'])
    op.create_index(op.f('ix_companies_normalized_name'), 'companies', ['normalized_name'], unique=False)
    op.drop_constraint(op.f('ck_companies_duplicate_status'), 'companies', type_='check')
    op.drop_column('companies', 'deleted_at')
    op.drop_column('companies', 'possible_duplicate_of_id')
    op.drop_column('companies', 'duplicate_status')
    op.drop_column('companies', 'linkedin_url')
    op.drop_column('companies', 'revenue_range')
    op.drop_column('companies', 'employee_range')
    op.drop_column('companies', 'company_description')
    op.drop_column('companies', 'website')
    op.alter_column('companies', 'company_status', new_column_name='status')
    op.alter_column('companies', 'industry', new_column_name='industry_input')
    op.alter_column('companies', 'company_name', new_column_name='name')

    # --- audit_logs ---
    op.drop_constraint(op.f('fk_audit_logs_actor_user_id_users'), 'audit_logs', type_='foreignkey')
    op.drop_index(op.f('ix_audit_logs_actor_user_id'), table_name='audit_logs')
    op.alter_column('audit_logs', 'details',
               existing_type=postgresql.JSONB(astext_type=sa.Text()),
               type_=postgresql.JSON(astext_type=sa.Text()),
               existing_nullable=True,
               postgresql_using='details::json')
    op.drop_column('audit_logs', 'actor_user_id')

    # --- new tables ---
    op.drop_index(op.f('ix_contacts_source_document_id'), table_name='contacts')
    op.drop_index('ix_contacts_email', table_name='contacts')
    op.drop_index(op.f('ix_contacts_company_id'), table_name='contacts')
    op.drop_table('contacts')
    op.drop_index('ix_source_documents_source_url', table_name='source_documents')
    op.drop_index('ix_source_documents_crawl_status', table_name='source_documents')
    op.drop_index(op.f('ix_source_documents_crawl_job_id'), table_name='source_documents')
    op.drop_index('ix_source_documents_company_id_content_hash', table_name='source_documents')
    op.drop_index(op.f('ix_source_documents_company_id'), table_name='source_documents')
    op.drop_table('source_documents')
    op.drop_index(op.f('ix_opportunities_reviewed_by_id'), table_name='opportunities')
    op.drop_index('ix_opportunities_review_status', table_name='opportunities')
    op.drop_index(op.f('ix_opportunities_product_and_service_id'), table_name='opportunities')
    op.drop_index('ix_opportunities_priority', table_name='opportunities')
    op.drop_index('ix_opportunities_opportunity_category', table_name='opportunities')
    op.drop_index(op.f('ix_opportunities_company_research_id'), table_name='opportunities')
    op.drop_index(op.f('ix_opportunities_company_id'), table_name='opportunities')
    op.drop_table('opportunities')
    op.drop_index('ix_lead_qualifications_qualification_status', table_name='lead_qualifications')
    op.drop_index('ix_lead_qualifications_icp_score', table_name='lead_qualifications')
    op.drop_index(op.f('ix_lead_qualifications_icp_configuration_id'), table_name='lead_qualifications')
    op.drop_index(op.f('ix_lead_qualifications_company_research_id'), table_name='lead_qualifications')
    op.drop_index('ix_lead_qualifications_company_id_created_at', table_name='lead_qualifications')
    op.drop_table('lead_qualifications')
    op.drop_index(op.f('ix_import_jobs_uploaded_file_id'), table_name='import_jobs')
    op.drop_index(op.f('ix_import_jobs_status'), table_name='import_jobs')
    op.drop_index(op.f('ix_import_jobs_created_by_id'), table_name='import_jobs')
    op.drop_table('import_jobs')
    op.drop_index(op.f('ix_crawl_jobs_status'), table_name='crawl_jobs')
    op.drop_index(op.f('ix_crawl_jobs_research_job_id'), table_name='crawl_jobs')
    op.drop_index(op.f('ix_crawl_jobs_company_website_id'), table_name='crawl_jobs')
    op.drop_index(op.f('ix_crawl_jobs_company_id'), table_name='crawl_jobs')
    op.drop_table('crawl_jobs')
    op.drop_index(op.f('ix_company_research_research_job_id'), table_name='company_research')
    op.drop_index('ix_company_research_company_id_created_at', table_name='company_research')
    op.drop_table('company_research')
    op.drop_index(op.f('ix_uploaded_files_uploaded_by_id'), table_name='uploaded_files')
    op.drop_index(op.f('ix_uploaded_files_sha256'), table_name='uploaded_files')
    op.drop_table('uploaded_files')
    op.drop_index(op.f('ix_research_jobs_status'), table_name='research_jobs')
    op.drop_index(op.f('ix_research_jobs_requested_by_id'), table_name='research_jobs')
    op.drop_index(op.f('ix_research_jobs_company_id'), table_name='research_jobs')
    op.drop_table('research_jobs')
    op.drop_index('uq_icp_configurations_single_active', table_name='icp_configurations', postgresql_where=sa.text('is_active'), sqlite_where=sa.text('is_active'))
    op.drop_index(op.f('ix_icp_configurations_created_by_id'), table_name='icp_configurations')
    op.drop_table('icp_configurations')
    op.drop_table('users')
    op.drop_index(op.f('ix_products_and_services_category'), table_name='products_and_services')
    op.drop_table('products_and_services')
