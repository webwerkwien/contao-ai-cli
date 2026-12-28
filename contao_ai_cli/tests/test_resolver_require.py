"""Reading `composer require` (core/resolver.py, v1.24.0)."""
import pytest

from contao_ai_cli.core import resolver

OLD_CONTAO = """Your requirements could not be resolved to an installable set of packages.
  Problem 1
    - Root composer.json requires acme/leads * -> satisfiable by acme/leads[dev-main, 1.1.0, ..., 3.4.4, 9999999-dev].
    - acme/leads[1.4.7, ..., 1.4.20] require php ^5.3.2 || ^7.0 -> your php version (8.5.14) does not satisfy that requirement.
    - acme/leads[3.1.0, ..., 3.2.1] require contao/core-bundle ^5.3 -> found contao/core-bundle[5.3.0, ..., 5.7.x-dev] but the package is fixed to 6.0.10 (lock file version) by a partial update and that version does not match.
    - acme/leads[dev-main, 3.3.0, ..., 3.4.4] require contao/core-bundle ^5.7 -> found contao/core-bundle[5.7.0-RC1, ..., 5.7.x-dev] but the package is fixed to 6.0.10 (lock file version) by a partial update and that version does not match.
"""
OTHER = """  Problem 1
    - acme/bar 2.3.7 requires symfony/asset ^6.4 || ^7.0 -> found symfony/asset[v6.4.0] but the package is fixed to v8.2.2 (lock file version) by a partial update and that version does not match.
"""
NOT_FOUND = """In PackageDiscoveryTrait.php line 421:
  Could not find a matching version of package acme/exist-xyz. Check the
  package spelling, your version constraint and that the package is available
"""


def test_the_newest_release_gives_the_reason():
    r = resolver.require_refusal(OLD_CONTAO, "acme/leads")
    assert r["reason"] == "contao-version" and r["release"] == "3.4.4"
    assert "^5.7" in r["message"] and "6.0.10" in r["message"]


def test_another_package_in_the_way():
    r = resolver.require_refusal(OTHER, "acme/bar")
    assert (r["reason"], r["needs"]) == ("other-package", "symfony/asset") and "v8.2.2" in r["message"]


@pytest.mark.parametrize("line,reason,part", [
    ("requires php ^8.5 -> your php version (8.4.1; overridden via config.platform) does not satisfy", "php-version", "8.4.1."),
    ("requires ext-soap * -> it is missing from your system.", "php-extension", "soap")])
def test_php(line, reason, part):
    r = resolver.require_refusal(f"    - acme/bar 2.0.0 {line}\n", "acme/bar")
    assert r["reason"] == reason and part in r["message"]


def test_not_found_over_wrapped_lines_and_only_for_the_exact_name():
    assert resolver.require_refusal(NOT_FOUND, "acme/exist-xyz")["reason"] == "not-found"
    assert resolver.require_refusal(NOT_FOUND, "acme/exist") is None


def test_a_reason_about_another_package_is_not_ours():
    assert resolver.require_refusal(OTHER, "acme/ba") is None
    assert resolver.require_refusal("", "acme/bar") is None


def test_chosen_constraint():
    text = "Using version ^2.1 for acme/leads-extra\nUsing version ^3.2 for acme/leads\n"
    assert resolver.chosen_constraint(text, "acme/leads") == "^3.2"
    assert resolver.chosen_constraint(text, "acme/other") is None


@pytest.mark.parametrize("version,unstable", [("3.2.1", False), ("v1.0.0", False), ("dev-main 1f34aec", True),
                                              ("2.0.0-beta1", True), ("2.0.0-RC2", True), ("5.7.x-dev", True)])
def test_unstable(version, unstable):
    assert resolver.is_unstable(version) is unstable


@pytest.mark.parametrize("allow,ok", [(True, True), (False, True), ({}, False), (None, False), ({"acme/p": True}, True),
                                      ({"acme/p": False}, True), ({"acme/*": True}, True), ({"other/p": True}, False)])
def test_plugin_allowed(allow, ok):
    assert resolver.plugin_allowed("acme/p", allow) is ok
