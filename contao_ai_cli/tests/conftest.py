import pytest


@pytest.fixture(autouse=True)
def _no_update_notice(monkeypatch):
    monkeypatch.setenv("CONTAO_AI_CLI_NO_UPDATE_CHECK", "1")


@pytest.fixture(autouse=True)
def _no_release_lookups(monkeypatch):
    """`health` asks Packagist for Contao's releases and download.contao.org for the
    manager's (v1.21.0). A test that does not patch them on purpose gets "could not
    look" instead of a network call."""
    monkeypatch.setattr("contao_ai_cli.core.status.get_package_releases", lambda package: None)
    monkeypatch.setattr("contao_ai_cli.core.status.manager_latest_version", lambda: None)
