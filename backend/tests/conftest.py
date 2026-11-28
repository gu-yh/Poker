"""Credentials below belong exclusively to disposable test databases."""
import pytest


@pytest.fixture(scope='session', autouse=True)
def bootstrap_credentials():
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv('BOOTSTRAP_ADMIN_USERNAME', 'test_admin')
        monkeypatch.setenv('BOOTSTRAP_ADMIN_PASSWORD', 'BootstrapTest!987')
        yield
