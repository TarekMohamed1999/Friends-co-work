"""learning events, learned mappings and the model cache (M-77, FR-LRN-01..03, FR-LRN-07)

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def _row():
    return [sa.Column('id', sa.UUID(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False)]


def _json(name, nullable=True):
    return sa.Column(name, postgresql.JSONB(astext_type=sa.Text(), none_as_null=True), nullable=nullable)


def upgrade() -> None:
    op.create_table('learning_events', *_row(),
        sa.Column('department_id', sa.UUID(), nullable=True), sa.Column('run_id', sa.UUID(), nullable=True), sa.Column('user_id', sa.UUID(), nullable=True),
        sa.Column('agent_slug', sa.String(), nullable=True), sa.Column('item_no', sa.String(), nullable=True),
        sa.Column('kind', sa.String(), nullable=False), sa.Column('key', sa.String(), nullable=True), _json('data'),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id']), sa.ForeignKeyConstraint(['run_id'], ['runs.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']), sa.PrimaryKeyConstraint('id'))
    op.create_index('ix_learning_events_kind_key', 'learning_events', ['kind', 'key'])
    op.create_index('ix_learning_events_run', 'learning_events', ['run_id'])
    op.create_table('learned_mappings', *_row(),
        sa.Column('department_id', sa.UUID(), nullable=False), sa.Column('kind', sa.String(), nullable=False), sa.Column('key', sa.String(), nullable=False),
        sa.Column('part', sa.String(), nullable=False, server_default=''), _json('value'), sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('status', sa.String(), nullable=False, server_default='proposed'), sa.Column('source_event_id', sa.UUID(), nullable=True),
        sa.Column('approved_by', sa.UUID(), nullable=True), sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id']), sa.ForeignKeyConstraint(['source_event_id'], ['learning_events.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['approved_by'], ['users.id']), sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('department_id', 'kind', 'key', 'part', 'version'))
    op.create_table('model_cache', *_row(),
        sa.Column('cache_key', sa.String(), nullable=False), sa.Column('prompt_version', sa.String(), nullable=False), sa.Column('model_id', sa.String(), nullable=False),
        _json('answer'), sa.Column('input_tokens', sa.Integer(), nullable=False, server_default='0'), sa.Column('output_tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('hits', sa.Integer(), nullable=False, server_default='0'), sa.Column('last_hit_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'), sa.UniqueConstraint('cache_key'))


def downgrade() -> None:
    op.drop_table('model_cache')
    op.drop_table('learned_mappings')
    op.drop_index('ix_learning_events_run', table_name='learning_events')
    op.drop_index('ix_learning_events_kind_key', table_name='learning_events')
    op.drop_table('learning_events')
