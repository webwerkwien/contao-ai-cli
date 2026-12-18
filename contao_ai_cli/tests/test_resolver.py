"""Reading Composer's answers for `contao update` (core/resolver.py).

The Composer texts below are real output shapes, with site-specific names replaced.
"""
import json

import pytest

from contao_ai_cli.core import resolver

# --- composer audit --format=json --------------------------------------------------

AUDIT_CLEAN = """{
    "advisories": [],
    "abandoned": {"doctrine/annotations": null},
    "filter": [],
    "cooldown": []
}"""

AUDIT_FINDINGS = json.dumps({
    "advisories": {
        "symfony/http-kernel": [
            {"advisoryId": "PKSA-aaaa", "packageName": "symfony/http-kernel",
             "affectedVersions": ">=7.4.0,<7.4.27|>=8.1.0,<8.1.15",
             "title": "CVE-2026-1: something", "cve": "CVE-2026-1",
             "link": "https://example.com/1", "severity": "medium"},
            {"advisoryId": "PKSA-bbbb", "packageName": "symfony/http-kernel",
             "affectedVersions": ">=7.4.0,<7.4.26",
             "title": "CVE-2026-2: other", "cve": None,
             "link": "https://example.com/2", "severity": "high"},
        ],
        "twig/twig": [
            {"advisoryId": "PKSA-cccc", "packageName": "twig/twig",
             "affectedVersions": "<3.11.0", "title": "t", "cve": "CVE-2026-3",
             "link": "https://example.com/3", "severity": "low"},
        ],
    },
    "abandoned": [],
})


def test_audit_clean_is_an_empty_dict_not_none():
    # "advisories": [] (a list) when nothing is found -- still "looked, nothing there"
    assert resolver.audit_findings(AUDIT_CLEAN) == {}


def test_audit_findings_are_read_per_package():
    found = resolver.audit_findings(AUDIT_FINDINGS)
    assert sorted(found) == ["symfony/http-kernel", "twig/twig"]
    first = found["symfony/http-kernel"][0]
    assert first == {"id": "PKSA-aaaa", "cve": "CVE-2026-1", "title": "CVE-2026-1: something",
                     "severity": "medium", "affected": ">=7.4.0,<7.4.27|>=8.1.0,<8.1.15",
                     "link": "https://example.com/1"}


def test_audit_survives_noise_before_the_json():
    assert resolver.audit_findings("PHP Warning: imagick\n" + AUDIT_CLEAN) == {}


@pytest.mark.parametrize("raw", ["", "Composer could not find a composer.lock", "{broken", "[1, 2]"])
def test_audit_without_readable_json_is_none(raw):
    # None means "could not look" and must never read as "no findings"
    assert resolver.audit_findings(raw) is None


# --- version constraints of an advisory -----------------------------------------------

@pytest.mark.parametrize("version,affected,expected", [
    ("7.4.26", ">=7.4.0,<7.4.27|>=8.1.0,<8.1.15", True),
    ("v7.4.27", ">=7.4.0,<7.4.27|>=8.1.0,<8.1.15", False),
    ("8.1.14", ">=7.4.0,<7.4.27|>=8.1.0,<8.1.15", True),
    ("8.2.0", ">=7.4.0,<7.4.27|>=8.1.0,<8.1.15", False),
    ("3.10.0", "<3.11.0", True),
    ("3.11", "<3.11.0", False),
    ("1.0.0", ">=1.0 <2.0", True),
    ("2.0.0", ">=1.0 <2.0", False),
    ("1.2.3", "*", True),
    ("1.2.3", "1.2.3", True),
    ("1.2.4", "==1.2.3", False),
    ("1.2.3", "<1.0||>1.2", True),
])
def test_version_matches(version, affected, expected):
    assert resolver.version_matches(version, affected) is expected


@pytest.mark.parametrize("version,affected", [("dev-main", "<2.0"), ("1.0.0", "~1.0"), ("1.0.0", "")])
def test_version_matches_unknown_is_none(version, affected):
    assert resolver.version_matches(version, affected) is None


# --- Composer's refusals and results ----------------------------------------------------

PARTIAL = """Your requirements could not be resolved to an installable set of packages.

  Problem 1
    - example/extension is locked to version 3.9.2 and an update of this package was not requested.
    - symfony/http-kernel v7.4.24 requires symfony/http-foundation ^7.4.24|^8.1.12 -> found symfony/http-foundation[v7.4.24, v8.1.12] but the package is fixed to v7.4.23 (lock file version) by a partial update and that version does not match. Make sure you list it as an argument for the update command.
"""

BETA_ONLY = """  Problem 1
    - symfony/http-kernel[v8.2.0-BETA1, ..., 8.2.x-dev] require symfony/event-dispatcher ^8.2 -> found symfony/event-dispatcher[v8.2.0-BETA1, 8.2.x-dev] but the package is fixed to v8.1.5 (lock file version) by a partial update and that version does not match. Make sure you list it as an argument for the update command.
"""

CONFLICT_SINGLE = "    - symfony/framework-bundle v7.4.23 conflicts with symfony/mailer <6.4.44|>=7.0,<7.4.17.\n"
CONFLICT_LIST = "    - symfony/http-kernel[v8.1.12, ..., 8.1.x-dev] conflict with symfony/dependency-injection <8.1.12.\n"
CONFLICT_NO_UPPER = "    - a/b v2.0.0 conflicts with c/d >=8.0.\n"

DRY_OK = """Loading composer repositories with package information
Updating dependencies
Lock file operations: 1 install, 2 updates, 1 removal
  - Upgrading twig/twig (v3.30.0 => v3.31.1)
  - Downgrading example/lib (2.1.0 => 2.0.9)
  - Installing example/new (1.0.0)
  - Removing example/old (0.3.0)
Installing dependencies from lock file (including require-dev)
Package operations: 1 install, 2 updates, 1 removal
  - Upgrading twig/twig (v3.30.0 => v3.31.1)
  - Downgrading example/lib (2.1.0 => 2.0.9)
  - Installing example/new (1.0.0)
  - Removing example/old (0.3.0)
  - Installing dependencies from lock file (including require-dev)
No security vulnerability advisories found.
"""

OUT_OF_MEMORY = """Loading composer repositories with package information
PHP Fatal error:  Allowed memory size of 50331648 bytes exhausted (tried to allocate 2097152 bytes) in phar:///usr/local/bin/composer2/src/Composer/Cache.php on line 128

Check https://getcomposer.org/doc/articles/troubleshooting.md#memory-limit-errors for more info on how to handle out of memory errors."""

WHYNOT = """contao/manager-bundle       6.0.6 requires         contao/core-bundle (self.version)
contao/core-bundle          6.0.7 requires         terminal42/escargot (^1.7.1 || ^2.0.1)
example/site                -     does not require terminal42/escargot (but 1.7.0 is installed)
Not finding what you were looking for? Try calling `composer update "contao/core-bundle:6.0.7" --dry-run` to get another view on the problem.
"""


def test_missing_partner_from_a_partial_update():
    assert resolver.missing_partners(PARTIAL) == {"symfony/http-foundation"}


def test_beta_only_candidate_is_no_partner():
    assert resolver.missing_partners(BETA_ONLY) == set()


def test_conflicts_name_a_partner_single_and_list():
    assert resolver.missing_partners(CONFLICT_SINGLE) == {"symfony/mailer"}
    assert resolver.missing_partners(CONFLICT_LIST) == {"symfony/dependency-injection"}


def test_conflict_without_upper_bound_is_no_partner():
    # ">=8.0" -- updating c/d would not help
    assert resolver.missing_partners(CONFLICT_NO_UPPER) == set()


def test_no_partner_in_a_successful_run():
    assert resolver.missing_partners(DRY_OK) == set()


def test_unresolved():
    assert resolver.unresolved(PARTIAL)
    assert resolver.unresolved(CONFLICT_LIST.replace("    -", "  Problem 1\n    -"))
    assert not resolver.unresolved(DRY_OK)


def test_out_of_memory():
    assert resolver.out_of_memory(OUT_OF_MEMORY)
    assert resolver.out_of_memory("Check https://getcomposer.org/doc/articles/troubleshooting.md#memory-limit-errors")
    assert not resolver.out_of_memory(DRY_OK)


def test_planned_changes_once_each():
    assert resolver.planned_changes(DRY_OK) == [
        {"package": "twig/twig", "action": "upgrade", "from": "v3.30.0", "to": "v3.31.1"},
        {"package": "example/lib", "action": "downgrade", "from": "2.1.0", "to": "2.0.9"},
        {"package": "example/new", "action": "install", "from": None, "to": "1.0.0"},
        {"package": "example/old", "action": "remove", "from": "0.3.0", "to": None},
    ]


def test_planned_changes_empty():
    assert resolver.planned_changes("Nothing to modify in lock file\n") == []


def test_why_not_blockers_and_reasons():
    assert resolver.why_not_blockers(WHYNOT) == {"terminal42/escargot"}
    reasons = resolver.why_not_reasons(WHYNOT)
    assert len(reasons) == 3
    assert reasons[1].startswith("contao/core-bundle 6.0.7 requires terminal42/escargot")
    assert not any("Not finding" in r for r in reasons)


def test_why_not_ignores_the_core_and_manager_bundle():
    text = "example/site - does not require contao/core-bundle (but 6.0.6 is installed)\n"
    assert resolver.why_not_blockers(text) == set()


# --- the lock file ----------------------------------------------------------------------

def _pkg(name, version, require=None):
    return {"name": name, "version": version, "require": require or {}}


LOCK = {"packages": [
    _pkg("contao/core-bundle", "5.7.18", {"scheb/2fa-bundle": "^7.0 || ^8.0"}),
    _pkg("contao/manager-bundle", "5.7.18", {"contao/core-bundle": "self.version"}),
    _pkg("contao/news-bundle", "5.7.18", {"contao/core-bundle": "self.version"}),
    _pkg("contao/imagine-svg", "1.0.4"),
    _pkg("contao/conflicts", "dev-main"),
    _pkg("scheb/2fa-bundle", "v8.10.0"),
    _pkg("scheb/2fa-backup-code", "v8.10.0", {"scheb/2fa-bundle": "self.version"}),
    _pkg("scheb/2fa-trusted-device", "v8.10.0", {"scheb/2fa-bundle": "self.version"}),
    _pkg("symfony/http-kernel", "v7.4.26"),
    _pkg("symfony/ai-platform", "v0.15.0"),
    _pkg("example/extension", "3.9.2", {"contao/core-bundle": "^5.3 || ^6.0"}),
], "packages-dev": [_pkg("example/dev-tool", "1.0.0")]}


def test_self_version_siblings_both_directions():
    # from the parent down, and from one sibling up to the parent and across
    assert resolver.self_version_siblings(LOCK, ["scheb/2fa-bundle"]) == {
        "scheb/2fa-backup-code", "scheb/2fa-trusted-device"}
    assert resolver.self_version_siblings(LOCK, ["scheb/2fa-backup-code"]) == {
        "scheb/2fa-bundle", "scheb/2fa-trusted-device"}


def test_no_siblings_for_a_normal_constraint():
    assert resolver.self_version_siblings(LOCK, ["symfony/http-kernel"]) == set()
    # ^5.3 || ^6.0 on the core is a requirement, not a sibling
    assert "example/extension" not in resolver.self_version_siblings(LOCK, ["contao/core-bundle"])


def test_contao_packages_is_core_siblings_and_conflicts():
    assert resolver.contao_packages(LOCK) == [
        "contao/core-bundle", "contao/conflicts", "contao/manager-bundle", "contao/news-bundle"]


def test_contao_packages_without_core():
    assert resolver.contao_packages({"packages": [_pkg("example/x", "1.0.0")]}) == []


def test_locked_versions_include_dev_packages():
    versions = resolver.locked_versions(LOCK)
    assert versions["example/dev-tool"] == "1.0.0"
    assert versions["contao/conflicts"] == "dev-main"


def test_branch_constraints_hold_major_minor():
    assert resolver.branch_constraints(LOCK, ["symfony/http-kernel", "symfony/ai-platform"]) == [
        "symfony/http-kernel:7.4.*", "symfony/ai-platform:0.15.*"]


def test_branch_constraints_leave_dev_and_unknown_alone():
    assert resolver.branch_constraints(LOCK, ["contao/conflicts", "example/not-installed"]) == [
        "contao/conflicts", "example/not-installed"]


# --- fixes, what stays, what is held back ---------------------------------------------

RELEASES = ["v7.4.25", "v7.4.26", "v7.4.27", "v8.1.14", "v8.1.15", "v8.2.0-BETA1", "7.4.x-dev"]


def test_fix_in_the_same_branch():
    findings = resolver.audit_findings(AUDIT_FINDINGS)["symfony/http-kernel"]
    assert resolver.fix_versions("v7.4.26", findings, RELEASES) == {"sameBranch": "7.4.27", "newerBranch": "8.1.15"}


def test_fix_only_in_a_newer_branch():
    findings = [{"affected": ">=7.4.0,<8.0.0"}]
    assert resolver.fix_versions("7.4.26", findings, RELEASES) == {"sameBranch": None, "newerBranch": "8.1.15"}


def test_no_fix_at_all():
    findings = [{"affected": "*"}]
    assert resolver.fix_versions("7.4.26", findings, RELEASES) == {"sameBranch": None, "newerBranch": None}


def test_remaining_after_the_change():
    findings = resolver.audit_findings(AUDIT_FINDINGS)
    after = {"symfony/http-kernel": "v7.4.27", "twig/twig": "v3.10.0"}
    fixed, remaining = resolver.split_findings(findings, after)
    assert sorted(f["id"] for f in fixed) == ["PKSA-aaaa", "PKSA-bbbb"]
    assert [f["id"] for f in remaining] == ["PKSA-cccc"]
    assert remaining[0]["package"] == "twig/twig"


def test_unknown_version_counts_as_remaining():
    # "cannot tell" must never be reported as fixed
    findings = {"twig/twig": [{"id": "x", "affected": "<3.11.0"}]}
    fixed, remaining = resolver.split_findings(findings, {"twig/twig": "dev-main"})
    assert fixed == [] and len(remaining) == 1


def test_left_behind_names_listed_packages_with_findings_that_do_not_move():
    findings = resolver.audit_findings(AUDIT_FINDINGS)
    changes = [{"package": "twig/twig", "action": "upgrade", "from": "v3.10.0", "to": "v3.11.0"}]
    assert resolver.left_behind(["symfony/http-kernel", "twig/twig", "example/clean"], changes, findings) == [
        "symfony/http-kernel"]
