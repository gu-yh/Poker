"""Administrator bootstrap uses deployment secrets and preserves existing accounts."""
import pytest
from argon2 import PasswordHasher
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.bootstrap import ensure_admin
from app.db import User
from app.game import RuleError


@pytest.fixture
def db():
    engine = create_engine('sqlite:///:memory:')
    User.__table__.create(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def hasher():
    return PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)


def test_missing_configuration_never_creates_a_default_admin(db, hasher, monkeypatch):
    monkeypatch.delenv('BOOTSTRAP_ADMIN_USERNAME')
    monkeypatch.delenv('BOOTSTRAP_ADMIN_PASSWORD')
    with pytest.raises(RuleError) as error:
        ensure_admin(db, hasher)
    assert error.value.code == 'CONFIG_ERROR'
    assert db.scalar(select(User)) is None


@pytest.mark.parametrize('username,password', [
    ('invalid name', 'SyntheticBootstrap!987'),
    ('a' * 33, 'SyntheticBootstrap!987'),
    ('test_owner', ''),
    ('test_owner', 'short'),
    ('test_owner', 'a' * 129),
])
def test_invalid_configuration_is_rejected_without_exposing_values(db, hasher, monkeypatch, username, password):
    monkeypatch.setenv('BOOTSTRAP_ADMIN_USERNAME', username)
    monkeypatch.setenv('BOOTSTRAP_ADMIN_PASSWORD', password)
    with pytest.raises(RuleError) as error:
        ensure_admin(db, hasher)
    assert error.value.code == 'CONFIG_ERROR'
    assert username not in error.value.message
    assert not password or password not in error.value.message
    assert db.scalar(select(User)) is None


def test_configured_credentials_are_hashed_and_require_first_change(db, hasher, monkeypatch):
    monkeypatch.setenv('BOOTSTRAP_ADMIN_USERNAME', 'Test_Owner')
    monkeypatch.setenv('BOOTSTRAP_ADMIN_PASSWORD', 'SyntheticBootstrap!987')
    ensure_admin(db, hasher)
    db.commit()
    user = db.scalar(select(User))
    assert user.username == 'Test_Owner'
    assert user.normalized_username == 'test_owner'
    assert user.role == 'admin' and user.must_change_password
    assert user.balance == 0
    assert user.password_hash.startswith('$argon2id$')
    assert hasher.verify(user.password_hash, 'SyntheticBootstrap!987')


@pytest.mark.parametrize('configured', [False, True])
def test_restart_keeps_existing_credentials_and_balance(db, hasher, monkeypatch, configured):
    original_hash = hasher.hash('ExistingSynthetic!987')
    original = User(username='existing_owner', normalized_username='existing_owner', nickname='Owner',
                    role='admin', password_hash=original_hash, balance=731, must_change_password=False)
    db.add(original)
    db.commit()
    if configured:
        monkeypatch.setenv('BOOTSTRAP_ADMIN_USERNAME', 'different_owner')
        monkeypatch.setenv('BOOTSTRAP_ADMIN_PASSWORD', 'DifferentSynthetic!987')
    else:
        monkeypatch.delenv('BOOTSTRAP_ADMIN_USERNAME')
        monkeypatch.delenv('BOOTSTRAP_ADMIN_PASSWORD')
    ensure_admin(db, hasher)
    db.commit()
    assert list(db.scalars(select(User))) == [original]
    assert original.password_hash == original_hash
    assert original.balance == 731 and not original.must_change_password


def test_existing_players_without_admin_do_not_trigger_account_creation(db, hasher):
    db.add(User(username='test_player', normalized_username='test_player', nickname='Player', password_hash='unused'))
    db.commit()
    with pytest.raises(RuleError) as error:
        ensure_admin(db, hasher)
    assert error.value.code == 'CONFIG_ERROR'
    assert len(list(db.scalars(select(User)))) == 1
