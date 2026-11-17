"""inventory: documents, chunks with embeddings (pgvector) and price-list rows

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def _row():
    return [sa.Column('id', sa.UUID(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False)]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table('inventory_documents',
        sa.Column('department_id', sa.UUID(), nullable=False), sa.Column('user_id', sa.UUID(), nullable=True),
        sa.Column('doc_type', sa.String(), nullable=False), sa.Column('title', sa.String(), nullable=False), sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('source', sa.String(), nullable=False, server_default='upload'), sa.Column('status', sa.String(), nullable=False, server_default='queued'),
        sa.Column('error', sa.Text(), nullable=True), sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('filename', sa.String(), nullable=True), sa.Column('storage_path', sa.String(), nullable=True),
        sa.Column('chunk_count', sa.Integer(), nullable=False, server_default='0'), sa.Column('price_rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('index_model', sa.String(), nullable=True), sa.Column('meta', postgresql.JSONB(astext_type=sa.Text(), none_as_null=True), nullable=True),
        *_row(),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id']), sa.ForeignKeyConstraint(['user_id'], ['users.id']), sa.PrimaryKeyConstraint('id'))
    op.create_index('ix_inventory_documents_dept', 'inventory_documents', ['department_id', 'doc_type'])
    op.create_table('inventory_chunks',
        sa.Column('document_id', sa.UUID(), nullable=False), sa.Column('seq', sa.Integer(), nullable=False), sa.Column('text', sa.Text(), nullable=False), sa.Column('model', sa.String(), nullable=True),
        *_row(), sa.ForeignKeyConstraint(['document_id'], ['inventory_documents.id'], ondelete='CASCADE'), sa.PrimaryKeyConstraint('id'))
    op.execute("ALTER TABLE inventory_chunks ADD COLUMN embedding vector(1536)")
    op.execute("CREATE INDEX ix_inventory_chunks_embedding ON inventory_chunks USING hnsw (embedding vector_cosine_ops)")
    op.create_table('inventory_prices',
        sa.Column('document_id', sa.UUID(), nullable=False), sa.Column('item_name', sa.String(), nullable=False), sa.Column('unit', sa.String(), nullable=True),
        sa.Column('rate', sa.Numeric(18, 4), nullable=False), sa.Column('currency', sa.String(), nullable=True), sa.Column('supplier', sa.String(), nullable=True),
        sa.Column('list_date', sa.String(), nullable=True), sa.Column('model', sa.String(), nullable=True),
        *_row(), sa.ForeignKeyConstraint(['document_id'], ['inventory_documents.id'], ondelete='CASCADE'), sa.PrimaryKeyConstraint('id'))
    op.execute("ALTER TABLE inventory_prices ADD COLUMN embedding vector(1536)")
    op.execute("CREATE INDEX ix_inventory_prices_embedding ON inventory_prices USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.drop_table('inventory_prices')
    op.drop_table('inventory_chunks')
    op.drop_table('inventory_documents')
