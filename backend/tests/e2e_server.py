"""Disposable browser-test process only. Never imported by production app.main."""
import os
if os.getenv('TEST_DATABASE')!='1' or not os.environ['DATABASE_URL'].endswith('/holdem_e2e'):
    raise RuntimeError('This fixture requires a disposable e2e database')
# Fixed credentials for this guarded disposable test fixture only.
os.environ['BOOTSTRAP_ADMIN_USERNAME']='test_admin'
os.environ['BOOTSTRAP_ADMIN_PASSWORD']='BootstrapTest!987'
from app import game,room
# Fixed cards: seat 1 AA, seat 2 KK, seat 3 QQ for the first three-seat hand.
fixed='Kc Qc Ac Kd Qd Ad 4h 2h 3s 7d 5h 8c 6h 9h'.split()
def deck():return fixed+[r+s for r in game.RANKS for s in game.SUITS if r+s not in fixed]
game.shuffled=deck
room.secrets.choice=lambda seq:seq[0]
from app.main import app
