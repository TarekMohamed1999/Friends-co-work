"""run steps, plan items, awaiting_input/superseded run states, runs.state

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

ID_COLS = lambda: [  # noqa: E731
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
]


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE run_status ADD VALUE IF NOT EXISTS 'awaiting_input'")
        op.execute("ALTER TYPE run_status ADD VALUE IF NOT EXISTS 'superseded'")
    op.add_column('runs', sa.Column('state', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_table('run_steps',
        sa.Column('run_id', sa.UUID(), nullable=False),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('kind', sa.Enum('file_read', 'model_call', 'tool_call', 'evidence_check', 'other', name='step_kind'), nullable=False),
        sa.Column('label', sa.String(), nullable=False),
        sa.Column('state', sa.Enum('running', 'done', 'failed', name='step_state'), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        *ID_COLS(),
        sa.ForeignKeyConstraint(['run_id'], ['runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_id', 'seq'),
    )
    op.create_table('run_plan_items',
        sa.Column('run_id', sa.UUID(), nullable=False),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('state', sa.Enum('todo', 'doing', 'done', 'skipped', name='plan_state'), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        *ID_COLS(),
        sa.ForeignKeyConstraint(['run_id'], ['runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_id', 'seq'),
    )


def downgrade() -> None:
    op.drop_table('run_plan_items')
    op.drop_table('run_steps')
    op.drop_column('runs', 'state')
    sa.Enum(name='plan_state').drop(op.get_bind(), checkfirst=True)
    sa.Enum(name='step_state').drop(op.get_bind(), checkfirst=True)
    sa.Enum(name='step_kind').drop(op.get_bind(), checkfirst=True)
    # enum values added to run_status cannot be removed in PostgreSQL; they stay unused
