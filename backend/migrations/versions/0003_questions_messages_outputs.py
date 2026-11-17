"""run questions, run messages, run outputs, proposal package order and superseded status

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

ID_COLS = lambda: [  # noqa: E731
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
]


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE proposal_status ADD VALUE IF NOT EXISTS 'superseded'")
    op.add_column('proposed_actions', sa.Column('package_run_id', sa.UUID(), nullable=True))
    op.add_column('proposed_actions', sa.Column('position', sa.Integer(), nullable=True))
    op.add_column('proposed_actions', sa.Column('depends_on', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_proposals_package_run', 'proposed_actions', 'runs', ['package_run_id'], ['id'])
    op.create_foreign_key('fk_proposals_depends_on', 'proposed_actions', 'proposed_actions', ['depends_on'], ['id'])
    op.create_index('ix_proposals_package_position', 'proposed_actions', ['package_run_id', 'position'])

    op.create_table('run_questions',
        sa.Column('run_id', sa.UUID(), nullable=False),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(), nullable=True),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('options', postgresql.JSONB(astext_type=sa.Text(), none_as_null=True), nullable=True),
        sa.Column('allow_free_text', sa.Boolean(), nullable=False),
        sa.Column('status', sa.Enum('open', 'answered', 'expired', name='question_status'), nullable=False),
        sa.Column('answer', sa.Text(), nullable=True),
        sa.Column('answer_value', sa.Text(), nullable=True),
        sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        *ID_COLS(),
        sa.ForeignKeyConstraint(['run_id'], ['runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_id', 'seq'),
    )
    op.create_index('ix_run_questions_run_status', 'run_questions', ['run_id', 'status'])
    op.create_table('run_messages',
        sa.Column('run_id', sa.UUID(), nullable=False),
        sa.Column('role', sa.Enum('user', 'agent', name='message_role'), nullable=False),
        sa.Column('kind', sa.Enum('message', 'correction', 'question', 'answer', name='message_kind'), nullable=False),
        sa.Column('content', sa.Text(), nullable=True),
        sa.Column('output_version', sa.Integer(), nullable=True),
        *ID_COLS(),
        sa.ForeignKeyConstraint(['run_id'], ['runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table('run_outputs',
        sa.Column('run_id', sa.UUID(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('output', postgresql.JSONB(astext_type=sa.Text(), none_as_null=True), nullable=True),
        sa.Column('reason', sa.Enum('first', 'correction', 'answer', 'edit', name='output_reason'), nullable=False),
        *ID_COLS(),
        sa.ForeignKeyConstraint(['run_id'], ['runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_id', 'version'),
    )


def downgrade() -> None:
    op.drop_table('run_outputs')
    op.drop_table('run_messages')
    op.drop_index('ix_run_questions_run_status', table_name='run_questions')
    op.drop_table('run_questions')
    for enum in ('output_reason', 'message_kind', 'message_role', 'question_status'):
        op.execute(f'DROP TYPE IF EXISTS {enum}')
    op.drop_index('ix_proposals_package_position', table_name='proposed_actions')
    op.drop_constraint('fk_proposals_depends_on', 'proposed_actions', type_='foreignkey')
    op.drop_constraint('fk_proposals_package_run', 'proposed_actions', type_='foreignkey')
    op.drop_column('proposed_actions', 'depends_on')
    op.drop_column('proposed_actions', 'position')
    op.drop_column('proposed_actions', 'package_run_id')
    # the 'superseded' value of proposal_status stays: PostgreSQL cannot drop an enum value
