import os
import uuid
from datetime import datetime, timezone
from sqlalchemy import create_engine, String, BigInteger, Integer, Boolean, DateTime, JSON, ForeignKey, CheckConstraint, UniqueConstraint, Text, LargeBinary
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

def utcnow(): return datetime.now(timezone.utc)
class Base(DeclarativeBase): pass
class User(Base):
    __tablename__='users'
    id: Mapped[str]=mapped_column(String,primary_key=True,default=lambda:str(uuid.uuid4()))
    username: Mapped[str]=mapped_column(String(32))
    normalized_username: Mapped[str]=mapped_column(String(32),unique=True)
    nickname: Mapped[str]=mapped_column(String(20))
    avatar: Mapped[str|None]=mapped_column(String(64))
    avatar_png: Mapped[bytes|None]=mapped_column(LargeBinary,deferred=True)
    password_hash: Mapped[str]=mapped_column(Text)
    role: Mapped[str]=mapped_column(String,default='player')
    balance: Mapped[int]=mapped_column(BigInteger,default=0)
    balance_version: Mapped[int]=mapped_column(BigInteger,default=0)
    profit: Mapped[int]=mapped_column(BigInteger,default=0,server_default="0")
    must_change_password: Mapped[bool]=mapped_column(Boolean,default=False)
    disabled: Mapped[bool]=mapped_column(Boolean,default=False)
    deleted: Mapped[bool]=mapped_column(Boolean,default=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    __table_args__=(CheckConstraint('balance >= 0'),)
class Session(Base):
    __tablename__='sessions'
    id_hash: Mapped[str]=mapped_column(String,primary_key=True)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'))
    csrf: Mapped[str]=mapped_column(String)
    expires_at: Mapped[datetime]=mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool]=mapped_column(Boolean,default=False)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
class Room(Base):
    __tablename__='room'
    id: Mapped[int]=mapped_column(Integer,primary_key=True)
    version: Mapped[int]=mapped_column(BigInteger,default=0)
    snapshot: Mapped[dict]=mapped_column(JSON)
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
class Seat(Base):
    __tablename__='seats'
    seat_no: Mapped[int]=mapped_column(Integer,primary_key=True)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'),unique=True)
    data: Mapped[dict]=mapped_column(JSON)
    __table_args__=(CheckConstraint('seat_no BETWEEN 1 AND 12'),)
class Hand(Base):
    __tablename__='hands'
    id: Mapped[str]=mapped_column(String,primary_key=True)
    sequence_no: Mapped[int]=mapped_column(Integer,unique=True)
    status: Mapped[str]=mapped_column(String)
    snapshot: Mapped[dict]=mapped_column(JSON)
    settled_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
class Action(Base):
    __tablename__='hand_actions'
    id: Mapped[int]=mapped_column(BigInteger,primary_key=True,autoincrement=True)
    hand_id: Mapped[str]=mapped_column(ForeignKey('hands.id'))
    action_index: Mapped[int]=mapped_column(Integer)
    data: Mapped[dict]=mapped_column(JSON)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    __table_args__=(UniqueConstraint('hand_id','action_index'),)
class Account(Base):
    __tablename__='accounts'
    id: Mapped[str]=mapped_column(String,primary_key=True)
    balance: Mapped[int]=mapped_column(BigInteger,default=0)
class Ledger(Base):
    __tablename__='ledger_entries'
    id: Mapped[int]=mapped_column(BigInteger,primary_key=True,autoincrement=True)
    transfer_group_id: Mapped[str]=mapped_column(String,index=True)
    account: Mapped[str]=mapped_column(String,index=True)
    user_id: Mapped[str|None]=mapped_column(String,nullable=True,index=True)
    hand_id: Mapped[str|None]=mapped_column(String,nullable=True,index=True)
    type: Mapped[str]=mapped_column(String)
    delta: Mapped[int]=mapped_column(BigInteger)
    before: Mapped[int]=mapped_column(BigInteger)
    after: Mapped[int]=mapped_column(BigInteger)
    actor_id: Mapped[str|None]=mapped_column(String,nullable=True)
    reason: Mapped[str]=mapped_column(String(500))
    request_id: Mapped[str|None]=mapped_column(String,nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
class Command(Base):
    __tablename__='processed_commands'
    id: Mapped[int]=mapped_column(BigInteger,primary_key=True,autoincrement=True)
    user_id: Mapped[str]=mapped_column(String)
    request_id: Mapped[str]=mapped_column(String(100))
    payload_hash: Mapped[str]=mapped_column(String)
    response: Mapped[dict]=mapped_column(JSON)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    __table_args__=(UniqueConstraint('user_id','request_id'),)
class Outbox(Base):
    __tablename__='outbox_events'
    id: Mapped[int]=mapped_column(BigInteger,primary_key=True,autoincrement=True)
    room_version: Mapped[int]=mapped_column(BigInteger,index=True)
    event_type: Mapped[str]=mapped_column(String)
    # Version-only outbox: delivery always reads a fresh authorized, filtered snapshot.
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
    published_at: Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
class Audit(Base):
    __tablename__='admin_audit'
    id: Mapped[int]=mapped_column(BigInteger,primary_key=True,autoincrement=True)
    actor_id: Mapped[str]=mapped_column(String)
    operation: Mapped[str]=mapped_column(String)
    target_id: Mapped[str|None]=mapped_column(String,nullable=True)
    data: Mapped[dict]=mapped_column(JSON)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=utcnow)
engine=create_engine(os.environ['DATABASE_URL'],pool_pre_ping=True,pool_size=5,max_overflow=2,connect_args={'connect_timeout':3})
DB=sessionmaker(engine,expire_on_commit=False)
