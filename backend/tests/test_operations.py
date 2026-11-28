"""Disposable database tests for real corrupted state, void and instance ownership."""
import os,copy,subprocess,sys,uuid
import pytest
from sqlalchemy import select,func
pytestmark=pytest.mark.skipif(os.getenv('TEST_DATABASE')!='1',reason='requires disposable database')

def test_corrupt_snapshot_enters_maintenance_then_trusted_void():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.db import DB,User,Room,Hand
    from app.persistence import load,move,save,audit_ledger
    from app.game import new_room,start_hand,DEFAULT_CONFIG
    with DB.begin() as db:
        users=list(db.scalars(select(User).where(User.deleted==False).limit(3)))
        assert len(users)==3
        for u in users:move(db,u.id,500-u.balance,'system','ADMIN_ADJUST',actor='test',reason='maintenance fixture')
        row,old=load(db);r=new_room();r['sequence']=(db.scalar(select(func.max(Hand.sequence_no))) or 0)+1
        h=start_hand([(u.id,i+1,500) for i,u in enumerate(users)],1,DEFAULT_CONFIG,0)
        hid=h['id'];r.update(phase='PLAYING',hand=h)
        save(db,row,r)
    with DB.begin() as db:
        row,r=load(db);r['hand']['deck'][0]=r['hand']['deck'][1];row.snapshot=r
    with TestClient(app) as c:
        assert c.get('/health/ready').status_code==503
        assert c.get('/health/live').status_code==200
        res=c.post('/api/v1/auth/login',headers={'Origin':'http://testserver'},json={'username':'test_admin','password':'TestAdmin!987'})
        assert res.status_code==200
        r=c.get('/api/v1/room/state').json()['data'];assert r['maintenance'] and r['hand'] is None
        # A real second application process must reject ownership before accepting traffic.
        proc=subprocess.run([sys.executable,'-c','import asyncio; from app.main import lifespan,app;\nasync def f():\n async with lifespan(app): pass\nasyncio.run(f())'],capture_output=True,text=True,timeout=20)
        assert proc.returncode!=0 and '已有运行实例' in proc.stderr
    # CLI resolves only trusted persisted inputs; no active app owns the database now.
    res=subprocess.run([sys.executable,'-m','app.cli','void-hand','--hand-id',hid,'--reason','test corrupted room snapshot'],capture_output=True,text=True,timeout=20)
    assert res.returncode==0,res.stderr
    with DB() as db:
        r=db.get(Room,1).snapshot
        assert r['hand']['status']=='VOID' and r['paused'] and not r['maintenance']
        assert r['hand']['pot']==0
        for u in users:assert db.get(User,u.id).balance==500
        audit_ledger(db)
    # Repeated terminal command must never issue a second refund.
    again=subprocess.run([sys.executable,'-m','app.cli','void-hand','--hand-id',hid,'--reason','retry'],capture_output=True,text=True,timeout=20)
    assert again.returncode!=0 and 'ALREADY_SETTLED' in again.stderr
