"""Planning `contao update` (core/contao_update.py, v1.22.0): nothing on the site changes."""
import json
from unittest.mock import MagicMock

import pytest

from contao_ai_cli.core import contao_update as cu
from contao_ai_cli.core import session as session_mod


def _pkg(name, version, sv=None, packagist=True, dist="zip"):
    return {"name": name, "version": version, "require": {t: "self.version" for t in sv or []},
            "dist": dist, "packagist": packagist}


LOCK = {"hash": "a" * 64, "packages": [
    _pkg("contao/core-bundle", "5.7.18"),
    _pkg("contao/manager-bundle", "5.7.18", ["contao/core-bundle"]),
    _pkg("contao/news-bundle", "5.7.18", ["contao/core-bundle"]),
    _pkg("contao/conflicts", "dev-main"),
    _pkg("contao/imagine-svg", "1.0.4"),
    _pkg("symfony/http-kernel", "v7.4.26"),
    _pkg("symfony/http-foundation", "v7.4.26"),
    _pkg("twig/twig", "v3.30.0"),
    _pkg("example/private", "1.0.0", packagist=False),
    _pkg("example/local", "dev-main", dist="path", packagist=False),
]}

FINDINGS = {
    "symfony/http-kernel": [{"id": "PKSA-1", "affected": ">=7.4.0,<7.4.27|>=8.1.0,<8.1.15"}],
    "twig/twig": [{"id": "PKSA-2", "affected": ">=3.0.0,<4.0.0"}],
}

RELEASES = {
    "contao/core-bundle": ["5.7.18", "5.7.19", "6.0.9"],
    "symfony/http-kernel": ["v7.4.26", "v7.4.27", "v8.1.15"],
    "twig/twig": ["v3.30.0", "v4.0.1"],
}


def releases(package):
    return RELEASES.get(package, [])


def situation(findings=None, lock=LOCK):
    return {"composer": "composer", "via": "composer", "lock": lock, "lockHash": lock["hash"] if lock else None,
            "findings": FINDINGS if findings is None else findings,
            "pendingMigrations": {"migrations": [], "schema": []}, "php": "8.4.1", "composerVersion": "2.9.0"}


def upgrade(name, old, new):
    return f"  - Upgrading {name} ({old} => {new})\n"


class Server:
    """Answers dry runs from a function of the listed items; records every command."""

    def __init__(self, dry, why_not=""):
        self.dry, self.why_not, self.commands = dry, why_not, []
        self.backend = MagicMock(php_path="php")
        self.backend.run_raw.side_effect = self.run_raw

    def run_raw(self, command, **kwargs):
        self.commands.append(command)
        if " why-not " in command:
            return {"returncode": 0, "stdout": self.why_not, "stderr": ""}
        if " update " in command:
            assert "--dry-run" in command, "planning must never run a real update"
            return {"returncode": 0, "stdout": self.dry(command), "stderr": ""}
        raise AssertionError(f"unexpected command {command}")


def plan(server, **kwargs):
    kwargs.setdefault("situation", situation())
    return cu.build_plan(server.backend, releases=releases, **kwargs)


class TestSecurityScope:
    def test_list_from_audit_held_on_the_branch(self):
        server = Server(lambda c: upgrade("symfony/http-kernel", "v7.4.26", "v7.4.27"))
        result = plan(server, scope={"security"})
        assert result["list"] == ["symfony/http-kernel:7.4.*"]
        assert result["changes"] == [{"package": "symfony/http-kernel", "action": "upgrade",
                                      "from": "v7.4.26", "to": "v7.4.27"}]
        assert [f["id"] for f in result["fixes"]] == ["PKSA-1"]
        assert result["executable"] is True

    def test_fix_only_on_a_newer_branch_is_reported_not_listed(self):
        server = Server(lambda c: upgrade("symfony/http-kernel", "v7.4.26", "v7.4.27"))
        result = plan(server, scope={"security"})
        assert "twig/twig:3.30.*" not in result["list"] and "twig/twig" not in " ".join(result["list"])
        twig = next(b for b in result["blocked"] if b["package"] == "twig/twig")
        assert twig["reason"] == "newer-branch-only" and twig["fix"] == "4.0.1"
        assert [f["id"] for f in result["remaining"]] == ["PKSA-2"]

    def test_partner_is_added_and_dry_run_repeated(self):
        refusal = ("  Problem 1\n    - symfony/http-kernel v7.4.27 requires symfony/http-foundation ^7.4.27 -> found "
                   "symfony/http-foundation[v7.4.27] but the package is fixed to v7.4.26 (lock file version) by a "
                   "partial update and that version does not match.\n")

        def dry(command):
            if "symfony/http-foundation" not in command:
                return refusal
            return upgrade("symfony/http-kernel", "v7.4.26", "v7.4.27") + upgrade(
                "symfony/http-foundation", "v7.4.26", "v7.4.27")

        result = plan(Server(dry), scope={"security"})
        assert result["list"] == ["symfony/http-kernel:7.4.*", "symfony/http-foundation:7.4.*"]
        assert result["rounds"][0]["added"] == ["symfony/http-foundation"]
        assert len(result["changes"]) == 2

    def test_not_resolvable_is_no_executable_plan(self):
        refusal = "Your requirements could not be resolved to an installable set of packages.\n  Problem 1\n    - x\n"
        result = plan(Server(lambda c: refusal), scope={"security"})
        assert result["status"] == "error" and result["executable"] is False
        assert "id" not in result

    def test_audit_unreadable_is_an_error_not_clean(self):
        server = Server(lambda c: "")
        result = cu.build_plan(server.backend, scope={"security"}, releases=releases,
                               situation={**situation(), "findings": None})
        assert result["status"] == "error" and server.commands == []

    def test_listed_package_left_behind_is_named_with_why_not(self):
        server = Server(lambda c: "Nothing to modify in lock file\n",
                        why_not="example/site - does not require symfony/http-foundation (but v7.4.26 is installed)\n")
        result = plan(server, scope={"security"})
        held = next(b for b in result["blocked"] if b["package"] == "symfony/http-kernel")
        assert held["reason"] == "held-back" and held["fix"] == "7.4.27"
        assert held["reasons"] and result["executable"] is False

    def test_out_of_memory(self):
        result = plan(Server(lambda c: "PHP Fatal error:  Allowed memory size of 1 bytes exhausted"), scope={"security"})
        assert result["status"] == "error" and "Contao Manager" in result["message"]


class TestContaoScope:
    def test_core_siblings_and_conflicts_without_imagine_svg(self):
        server = Server(lambda c: upgrade("contao/core-bundle", "5.7.18", "5.7.19"))
        result = plan(server, scope={"contao"})
        assert result["list"] == ["contao/core-bundle:5.7.*", "contao/conflicts",
                                  "contao/manager-bundle:5.7.*", "contao/news-bundle:5.7.*"]
        assert "--with-dependencies" not in server.commands[0]

    def test_with_dependencies_is_passed_on(self):
        server = Server(lambda c: upgrade("contao/core-bundle", "5.7.18", "5.7.19"))
        plan(server, scope={"contao"}, with_dependencies=True)
        assert "--with-dependencies" in server.commands[0]

    def test_core_below_newest_patch_adds_why_not_blockers(self):
        def dry(command):
            if "terminal42/escargot" in command:
                return upgrade("contao/core-bundle", "5.7.18", "5.7.19")
            return upgrade("contao/conflicts", "dev-main 1", "dev-main 2")

        server = Server(dry, why_not="example/site - does not require terminal42/escargot (but 1.7.0 is installed)\n")
        result = plan(server, scope={"contao"})
        assert result["rounds"][0]["added"] == ["terminal42/escargot"]
        assert any(c["package"] == "contao/core-bundle" for c in result["changes"])

    def test_core_stays_below_and_nothing_helps(self):
        server = Server(lambda c: "Nothing to modify in lock file\n", why_not="contao/x requires y (^2)\n")
        result = plan(server, scope={"contao"})
        below = next(b for b in result["blocked"] if b["reason"] == "below-newest-patch")
        assert below["fix"] == "5.7.19" and below["reasons"] == ["contao/x requires y (^2)"]


class TestPackages:
    def test_given_packages_with_siblings(self):
        server = Server(lambda c: upgrade("contao/news-bundle", "5.7.18", "5.7.19"))
        result = plan(server, packages=["contao/news-bundle"])
        assert result["list"] == ["contao/news-bundle:5.7.*", "contao/core-bundle:5.7.*", "contao/manager-bundle:5.7.*"]

    def test_a_package_that_is_not_installed_is_refused(self):
        server = Server(lambda c: "")
        result = plan(server, packages=["example/new"])
        assert result["status"] == "error" and server.commands == []


class TestPlanIdentity:
    def test_same_situation_same_id(self):
        dry = lambda c: upgrade("symfony/http-kernel", "v7.4.26", "v7.4.27")  # noqa: E731
        assert plan(Server(dry), scope={"security"})["id"] == plan(Server(dry), scope={"security"})["id"]

    def test_a_different_lock_gives_another_id(self):
        dry = lambda c: upgrade("symfony/http-kernel", "v7.4.26", "v7.4.27")  # noqa: E731
        other = {**LOCK, "hash": "b" * 64}
        a = plan(Server(dry), scope={"security"})["id"]
        b = plan(Server(dry), scope={"security"}, situation=situation(lock=other))["id"]
        assert a != b

    def test_not_reloadable_packages_are_named(self):
        result = plan(Server(lambda c: upgrade("symfony/http-kernel", "v7.4.26", "v7.4.27")), scope={"security"})
        assert result["notReloadable"] == ["example/local", "example/private"]

    def test_nothing_to_do_is_not_executable(self):
        result = plan(Server(lambda c: "Nothing to modify in lock file\n"), scope={"security"},
                      situation=situation(findings={}))
        assert result["executable"] is False and result["status"] == "ok"


class TestStorage:
    def test_save_and_load_outside_the_session_files(self, tmp_path, monkeypatch):
        monkeypatch.setattr(session_mod, "DEFAULT_SESSION_DIR", str(tmp_path))
        (tmp_path / "site.json").write_text(json.dumps({"host": "h", "user": "u", "contao_root": "/r"}))
        stored = cu.save_plan({"id": "0123456789ab", "list": []}, "site", directory=str(tmp_path / "plans"))
        assert cu.load_plan("0123456789ab", directory=str(tmp_path / "plans"))["session"] == "site"
        assert [s["name"] for s in session_mod.list_sessions()] == ["site"]
        assert stored.endswith("0123456789ab.json")

    @pytest.mark.parametrize("bad", ["../x", "ZZZ", "", "0123456789abc"])
    def test_a_bad_id_loads_nothing(self, tmp_path, bad):
        assert cu.load_plan(bad, directory=str(tmp_path)) is None


class TestSituation:
    def test_read_from_one_round_trip(self, monkeypatch):
        monkeypatch.setattr(cu, "detect_contao_manager", lambda b: {"available": False, "phar_path": None})
        lock = json.dumps({"hash": "c" * 64, "packages": [_pkg("contao/core-bundle", "5.7.18")]})
        out = (f"@@lock-begin\n{lock}\n@@lock-end\n@@audit-begin\n"
               '{"advisories": [], "abandoned": []}\n@@audit-end\n@@migrate-begin\n'
               '{"type":"migration-pending","names":["M1"],"hash":"x"}\n'
               '{"type":"schema-pending","commands":["ALTER TABLE tl_x ADD y INT"],"hash":"x"}\n@@migrate-end\n'
               "@@env-begin\n8.4.1\nComposer version 2.9.0 2026-01-01 00:00:00\n@@env-end\n")
        backend = MagicMock(php_path="php")
        backend.run_raw.return_value = {"returncode": 0, "stdout": out, "stderr": ""}
        s = cu.read_situation(backend)
        assert s["lockHash"] == "c" * 64 and s["findings"] == {}
        assert s["pendingMigrations"] == {"migrations": ["M1"], "schema": ["ALTER TABLE tl_x ADD y INT"]}
        assert (s["php"], s["composerVersion"], s["via"]) == ("8.4.1", "2.9.0", "composer")
        assert backend.run_raw.call_count == 1

    def test_the_script_is_one_line_and_not_sent_on_stdin(self, monkeypatch):
        # Text stdin is written with CRLF on Windows; bash then fails on `set -f\r`.
        monkeypatch.setattr(cu, "detect_contao_manager", lambda b: {"available": False, "phar_path": None})
        backend = MagicMock(php_path="php")
        backend.run_raw.return_value = {"returncode": 0, "stdout": "", "stderr": ""}
        cu.read_situation(backend)
        command = backend.run_raw.call_args.args[0]
        assert "\n" not in command and "\r" not in command
        assert backend.run_raw.call_args.kwargs.get("stdin_data") is None

    def test_report_without_scope(self):
        report = cu.situation_report(MagicMock(), situation=situation(), releases=releases)
        assert report["security"] == {"findings": 2, "packages": ["symfony/http-kernel", "twig/twig"]}
        assert report["contao"]["latestPatch"] == "5.7.19" and report["contao"]["newerBranches"] == ["6.0.9"]
        assert "no plan" in report["message"]


class TestManagerHint:
    def test_an_open_manager_update_is_named_not_planned(self):
        plan = cu.add_manager_hint({"list": []}, {"present": True, "installed": "1.10.20", "latest": "1.10.21",
                                                 "update_available": True})
        assert plan["managerUpdate"]["latest"] == "1.10.21"
        assert "manager update" in plan["managerUpdate"]["message"]
        assert plan["list"] == []

    @pytest.mark.parametrize("state", [{"update_available": False}, {"update_available": None}, {}, None])
    def test_no_hint_when_current_or_unknown(self, state):
        assert "managerUpdate" not in cu.add_manager_hint({}, state)
