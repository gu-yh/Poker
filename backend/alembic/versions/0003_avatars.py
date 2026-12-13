"""Optional avatar and thumbnail for existing players."""
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

def upgrade():
    op.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar VARCHAR(64)')
    op.execute('ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_png BYTEA')

def downgrade():
    op.drop_column('users', 'avatar_png')
    op.drop_column('users', 'avatar')
