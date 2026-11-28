"""Persist cumulative game profit; backfill completed hands without changing chips."""
from alembic import op
from sqlalchemy import inspect, text
revision='0002'
down_revision='0001'
branch_labels=None
depends_on=None

def upgrade():
    bind=op.get_bind()
    if 'profit' not in {c['name'] for c in inspect(bind).get_columns('users')}:
        op.execute('ALTER TABLE users ADD COLUMN profit BIGINT NOT NULL DEFAULT 0')
    bind.execute(text("""UPDATE users u SET profit = COALESCE((
        SELECT SUM((p.value->>'net')::bigint)
        FROM hands h CROSS JOIN LATERAL json_each(h.snapshot->'players') p
        WHERE h.status='SETTLED' AND p.key=u.id
    ),0)"""))

def downgrade():
    op.drop_column('users','profit')
