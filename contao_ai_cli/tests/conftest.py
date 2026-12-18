import pytest


@pytest.fixture(autouse=True)
def _no_update_notice(monkeypatch):
    monkeypatch.setenv("CONTAO_AI_CLI_NO_UPDATE_CHECK", "1")


@pytest.fixture(autouse=True)
def _no_release_lookups(monkeypatch):
    """`health` asks Packagist for Contao's releases (v1.21.0). A test that does not
    patch it on purpose gets "could not look" instead of a network call."""
    monkeypatch.setattr("contao_ai_cli.core.status.get_package_releases", lambda package: None)
