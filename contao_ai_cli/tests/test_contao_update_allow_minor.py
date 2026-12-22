"""`contao update --allow-minor`: one package moves to the newer branch that has its fix."""
import json
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from contao_ai_cli.core import contao_update as cu
from contao_ai_cli.core import update_run
from contao_ai_cli.cli.cli_contao import contao_group
from contao_ai_cli.tests.test_contao_update_plan import Server, _pkg, situation, upgrade

LOCK = {"hash": "c" * 64, "packages": [
    _pkg("contao/core-bundle", "5.7.18"),
    _pkg("contao/conflicts", "dev-main"),
    _pkg("twig/twig", "v3.31.1"),
    _pkg("league/commonmark", "2.10.12"),
    _pkg("symfony/http-kernel", "v7.4.26"),
    _pkg("example/young", "0.14.0"),
    _pkg("example/next-major", "1.4.0"),
    _pkg("example/patched", "1.0.0"),
    _pkg("example/clean", "1.0.0"),
    _pkg("example/suite", "2.1.0"),
    _pkg("example/suite-extra", "2.1.0", ["example/suite"]),
    _pkg("example/bridge", "1.0.0"),
    _pkg("contao/bridge", "1.0.0", ["example/bridge"]),
]}
RELEASES = {
    "contao/core-bundle": ["5.7.18", "6.0.9"],
    "twig/twig": ["v3.31.1", "v3.32.0", "v3.32.1", "v3.33.0", "v4.0.0"],
    "league/commonmark": ["2.10.12", "2.11.1"],
    "symfony/http-kernel": ["v7.4.26", "v7.5.1"],
    "example/young": ["0.14.0", "0.15.0"],
    "example/next-major": ["1.4.0", "2.0.0"],
    "example/patched": ["1.0.0", "1.0.1", "1.1.0"],
    "example/clean": ["1.0.0", "1.1.0"],
    "example/suite": ["2.1.0", "2.2.0"],
    "example/suite-extra": ["2.1.0", "2.1.1", "2.2.0"],
    "example/bridge": ["1.0.0", "1.1.0"],
}
TWIG = {"twig/twig": [{"id": "PKSA-T", "affected": "<3.32.1"}]}
COMMONMARK = {"league/commonmark": [{"id": "PKSA-C", "affected": "<2.11.1"}]}
REFUSED = ("Your requirements could not be resolved to an installable set of packages.\n  Problem 1\n"
           "    - example/site requires twig/twig ^3.0 -> found twig/twig[v3.0.0] but these were not loaded, "
           "because they are affected by security advisories (\"PKSA-T\").\n")


def dry(command):
    """Composer with security blocking: a list that holds twig on 3.31 cannot be resolved."""
    if "twig/twig:3.31.*" in command:
        return REFUSED
    out = ""
    if "twig/twig:3.32.*" in command:
        out += upgrade("twig/twig", "v3.31.1", "v3.32.1")
    if "league/commonmark:2.11.*" in command:
        out += upgrade("league/commonmark", "2.10.12", "2.11.1")
    if "contao/conflicts" in command:
        out += upgrade("contao/conflicts", "dev-main 1", "dev-main 2")
    if "example/suite:2.2.*" in command and "example/suite-extra:2.2.*" in command:
        out += upgrade("example/suite", "2.1.0", "2.2.0") + upgrade("example/suite-extra", "2.1.0", "2.2.0")
    return out or "Nothing to modify in lock file\n"


def plan(findings, server=None, releases=None, **kwargs):
    server = server or Server(dry)
    return cu.build_plan(server.backend, situation=situation(findings=findings, lock=LOCK),
                         releases=releases or (lambda p: RELEASES.get(p, [])), **kwargs)


class TestAllowMinor:
    def test_moves_to_the_nearest_branch_with_the_fix_and_says_so(self):
        result = plan(TWIG, scope={"security"}, allow_minor=["twig/twig"])
        assert result["list"] == ["twig/twig:3.32.*"]
        assert result["branchChanges"] == [{"package": "twig/twig", "from": "3.31", "to": "3.32", "fix": "3.32.1"}]
        assert [f["id"] for f in result["fixes"]] == ["PKSA-T"]
        assert result["blocked"] == [] and result["remaining"] == [] and result["executable"] is True

    def test_works_without_a_scope(self):
        assert plan(TWIG, allow_minor=["twig/twig"])["list"] == ["twig/twig:3.32.*"]

    def test_only_the_named_package_moves(self):
        result = plan({**TWIG, **COMMONMARK}, scope={"security"}, allow_minor=["twig/twig"])
        assert result["list"] == ["twig/twig:3.32.*"]
        assert [b["package"] for b in result["blocked"]] == ["league/commonmark"]

    def test_packages_bound_by_self_version_move_along(self):
        result = plan({"example/suite": [{"id": "PKSA-S", "affected": "<2.2.0"}]}, allow_minor=["example/suite"])
        assert result["list"] == ["example/suite:2.2.*", "example/suite-extra:2.2.*"]
        assert [c["package"] for c in result["branchChanges"]] == ["example/suite", "example/suite-extra"]

    @pytest.mark.parametrize("package, affected, text", [
        ("symfony/http-kernel", "<7.5.0", "together"),
        ("contao/core-bundle", "<6.0.0", "together"),
        ("example/young", "<0.15.0", "0.x"),
        ("example/next-major", "<2.0.0", "major"),
        ("example/patched", "<1.0.1", "1.0.1"),
        ("twig/twig", "<9.0.0", "No release"),
    ])
    def test_refused(self, package, affected, text):
        server = Server(dry)
        result = plan({package: [{"id": "PKSA-X", "affected": affected}]}, server, allow_minor=[package])
        assert result["status"] == "error" and result["executable"] is False
        assert text in result["message"] and server.commands == []

    def test_refused_without_a_finding_or_when_not_installed(self):
        assert "no known vulnerability" in plan(TWIG, allow_minor=["example/clean"])["message"]
        assert "Not installed" in plan(TWIG, allow_minor=["example/nowhere"])["message"]

    def test_refused_when_audit_or_packagist_is_unreadable(self):
        result = cu.build_plan(Server(dry).backend, allow_minor=["twig/twig"], releases=lambda p: [],
                               situation={**situation(lock=LOCK), "findings": None})
        assert result["status"] == "error" and "audit" in result["message"]
        assert "Packagist" in plan(TWIG, releases=lambda p: None, allow_minor=["twig/twig"])["message"]


class TestBlockedNamesTheCall:
    def test_command_only_where_it_would_be_accepted(self):
        findings = {**TWIG, "symfony/http-kernel": [{"id": "A", "affected": "<7.5.0"}],
                    "example/young": [{"id": "B", "affected": "<0.15.0"}],
                    "example/next-major": [{"id": "C", "affected": "<2.0.0"}]}
        blocked = {b["package"]: b for b in plan(findings, scope={"security"})["blocked"]}
        assert blocked["twig/twig"]["command"] == "contao update --allow-minor twig/twig"
        assert "--allow-minor twig/twig" in blocked["twig/twig"]["message"]
        for package in ("symfony/http-kernel", "example/young", "example/next-major"):
            assert blocked[package]["reason"] == "newer-branch-only" and "command" not in blocked[package]


    def test_no_command_when_a_bound_package_may_not_move(self):
        findings = {"example/bridge": [{"id": "D", "affected": "<1.1.0"}]}
        blocked = plan(findings, scope={"security"})["blocked"][0]
        assert "command" not in blocked and "contao/bridge" in blocked["message"]


SUITE = {"example/suite": [{"id": "PKSA-S", "affected": "<2.2.0"}]}


class TestBoundPackages:
    @pytest.mark.parametrize("order", [["example/suite", "example/suite-extra"],
                                       ["example/suite-extra", "example/suite"]])
    def test_naming_both_gives_the_same_plan_in_any_order(self, order):
        assert plan(SUITE, allow_minor=order)["list"] == ["example/suite:2.2.*", "example/suite-extra:2.2.*"]

    def test_a_bound_package_with_its_own_finding_is_not_lost(self):
        findings = {**SUITE, "example/suite-extra": [{"id": "PKSA-E", "affected": "<2.1.1"}]}
        result = plan(findings, Server(lambda c: REFUSED), packages=["example/suite", "example/suite-extra"])
        assert {b["package"]: b["reason"] for b in result["blocked"]} == {
            "example/suite": "newer-branch-only", "example/suite-extra": "held-back"}


class TestDependencies:
    def test_a_dependency_that_leaves_its_branch_is_named(self):
        server = Server(lambda c: dry(c) + upgrade("example/clean", "1.0.0", "2.0.0"))
        result = plan(TWIG, server, allow_minor=["twig/twig"], with_dependencies=True)
        assert {"package": "example/clean", "from": "1.0", "to": "2.0", "fix": None} in result["branchChanges"]

    def test_a_dev_version_is_no_branch_change(self):
        result = plan(TWIG, scope={"contao"})
        assert result["changes"] and result["branchChanges"] == []


class TestNamedPackage:
    def test_reports_the_branch_instead_of_composers_text(self):
        result = plan(TWIG, packages=["twig/twig"])
        assert result["status"] == "ok" and result["executable"] is False
        assert result["blocked"][0]["reason"] == "newer-branch-only" and result["blocked"][0]["command"]

    def test_the_other_named_packages_are_still_planned(self):
        result = plan(TWIG, packages=["twig/twig", "contao/conflicts"])
        assert [c["package"] for c in result["changes"]] == ["contao/conflicts"]
        assert [b["package"] for b in result["blocked"]] == ["twig/twig"]

    def test_another_conflict_keeps_composers_text_and_the_blocked_list(self):
        result = plan(TWIG, Server(lambda c: REFUSED), packages=["twig/twig", "contao/conflicts"])
        assert result["status"] == "error" and "Problem 1" in result["composer"]
        assert result["blocked"][0]["package"] == "twig/twig"


class TestMessage:
    def test_a_plan_that_closes_nothing_says_so(self):
        result = plan(TWIG, scope={"security", "contao"})
        assert result["executable"] is True
        assert "closes none of the 1 known" in result["message"]

    def test_a_plan_without_changes_counts_them_too(self):
        assert "1 known vulnerabilities stay open" in plan(TWIG, scope={"security"})["message"]

    def test_a_plan_that_closes_some(self):
        result = plan({**TWIG, **COMMONMARK}, scope={"security"}, allow_minor=["twig/twig"])
        assert "closes 1 of the 2 known" in result["message"]

    def test_quiet_when_all_are_closed(self):
        assert "message" not in plan(TWIG, scope={"security"}, allow_minor=["twig/twig"])


class TestCommandLine:
    def test_preview_shows_the_branch_change(self):
        result = plan(TWIG, allow_minor=["twig/twig"])
        shown = update_run.preview(result, {"backupLevel": "basic", "backupDir": "/b", "maintenance": True})
        assert shown["branchChanges"] == result["branchChanges"]

    def test_is_never_saved(self, tmp_path):
        session = tmp_path / "site.json"
        session.write_text("{}", encoding="utf-8")
        result = CliRunner().invoke(contao_group, ["update", "--allow-minor", "twig/twig", "--scope", "security",
                                                   "--save", "--json"], obj={"session": str(session)})
        assert result.exit_code == 1 and "cannot be saved" in result.output
        assert json.loads(session.read_text(encoding="utf-8")) == {}

    def test_reaches_the_plan_and_the_text_output(self, tmp_path):
        session = tmp_path / "site.json"
        session.write_text("{}", encoding="utf-8")
        ready = plan(TWIG, allow_minor=["twig/twig"])
        with patch("contao_ai_cli.cli.cli_contao._get_backend"), \
                patch("contao_ai_cli.cli.cli_contao.manager_mod.manager_state", return_value={}), \
                patch("contao_ai_cli.cli.cli_contao.contao_update.save_plan", return_value="x"), \
                patch("contao_ai_cli.cli.cli_contao.contao_update.build_plan", return_value=ready) as build:
            result = CliRunner().invoke(contao_group, ["update", "--allow-minor", "twig/twig"],
                                        obj={"session": str(session)})
        assert build.call_args.kwargs["allow_minor"] == ("twig/twig",)
        assert "branch change twig/twig 3.31 -> 3.32" in result.output
