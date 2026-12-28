"""Planning `contao require` (core/contao_require.py, v1.24.0): nothing on the site changes."""
import json
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

from contao_ai_cli.core import contao_require as cr

LOCK = {"packages": [
    {"name": "contao/core-bundle", "version": "5.7.20", "packagist": True},
    {"name": "contao/news-bundle", "version": "5.7.20", "require": {"contao/core-bundle": "self.version"}, "packagist": True},
    {"name": "symfony/asset", "version": "v7.4.1", "packagist": True},
    {"name": "acme/lib", "version": "1.2.0", "packagist": True}]}

OK = ("Package operations: 2 installs, 0 updates, 0 removals\n  - Installing acme/helper (5.4.2)\n"
      "  - Installing acme/gallery (3.4.4)\nUsing version ^3.4 for acme/gallery\n")
REFUSED = ("Your requirements could not be resolved to an installable set of packages.\n  Problem 1\n"
           "    - acme/gallery[3.4.0, ..., 3.4.4] require acme/lib ^2.0 -> found acme/lib[2.0.0] but the package is "
           "fixed to 1.2.0 (lock file version) by a partial update and that version does not match.\n")
TYPES = {"acme/gallery": "contao-bundle", "acme/helper": "contao-bundle"}


def describe(types=TYPES, **over):
    def _describe(package, version):
        if package not in types:
            return {"package": package, "version": version, "known": False, "type": None, "license": None}
        return {"package": package, "version": version, "known": True, "type": types[package], "license": ["MIT"],
                "source": "https://example.com", "released": None, "abandoned": False, "managerPlugin": True, **over}
    return _describe


class Server:
    def __init__(self, *answers, allow="{}", show=""):
        self.answers, self.allow, self.show, self.commands = list(answers), allow, show, []
        self.backend = MagicMock(php_path="php")
        self.backend.run_raw.side_effect = self.run_raw

    def run_raw(self, command, **kwargs):
        self.commands.append(command)
        if " require " in command:
            assert "--dry-run" in command, "planning must never run a real require"
            out = self.answers.pop(0)
            return {"returncode": 2 if "Problem" in out or "Could not" in out or "does not exist" in out else 0,
                    "stdout": out, "stderr": ""}
        if " config allow-plugins " in command:
            return {"returncode": 0, "stdout": self.allow, "stderr": ""}
        if " show -a " in command:
            return {"returncode": 0, "stdout": self.show, "stderr": ""}
        raise AssertionError(f"unexpected command {command}")


def plan(server, spec="acme/gallery", desc=None, **situation):
    base = {"composer": "composer", "via": "composer", "lock": LOCK, "lockHash": "a" * 64, "findings": {},
            "pendingMigrations": None, "php": "8.4.1", "composerVersion": "2.11.0"}
    return cr.build_plan(server.backend, spec, situation={**base, **situation}, describe=desc or describe())


def test_a_plan_names_release_constraint_and_everything_that_comes_along():
    server = Server(OK)
    p = plan(server)
    assert p["status"] == "ok" and p["executable"] and p["kind"] == "require"
    assert p["constraint"] == "^3.4" and p["list"] == ["acme/gallery:^3.4"] and p["requireFlags"] == []
    assert [c["package"] for c in p["changes"]] == ["acme/helper", "acme/gallery"]
    assert [i["package"] for i in p["alongside"]] == ["acme/helper"]
    assert len(server.commands) == 1


def test_an_own_constraint_is_passed_on_and_kept():
    server = Server(OK.replace("Using version ^3.4 for acme/gallery\n", ""))
    assert plan(server, "acme/gallery:~3.4.0")["constraint"] == "~3.4.0"
    assert "'acme/gallery:~3.4.0'" in server.commands[0]


def test_id_depends_on_situation_and_constraint():
    a, b = plan(Server(OK)), plan(Server(OK))
    assert a["id"] == b["id"]
    assert plan(Server(OK), "acme/gallery:^3.0")["id"] != a["id"]
    assert plan(Server(OK), lockHash="b" * 64)["id"] != a["id"]


def test_installed_packages_move_only_when_nothing_else_works():
    server = Server(REFUSED, "  - Upgrading acme/lib (1.2.0 => 2.0.0)\n" + OK)
    p = plan(server)
    assert p["requireFlags"] == ["--update-with-dependencies", "--minimal-changes"]
    assert p["branchChanges"] == [{"package": "acme/lib", "from": "1.2", "to": "2.0", "fix": None}]
    assert "--update-with-dependencies" not in server.commands[0]


def test_older_composer_without_minimal_changes():
    server = Server(REFUSED, 'The "--minimal-changes" option does not exist.', OK)
    assert plan(server)["requireFlags"] == ["--update-with-dependencies"]


@pytest.mark.parametrize("line,part", [
    ("  - Upgrading contao/core-bundle (5.7.20 => 5.7.21)\n", "Contao itself"),
    ("  - Upgrading contao/news-bundle (5.7.20 => 5.7.21)\n", "Contao itself"),
    ("  - Downgrading symfony/asset (v7.4.1 => v7.3.9)\n", "another branch"),
    ("  - Removing acme/lib (1.2.0)\n", "would remove acme/lib")])
def test_moves_that_are_never_allowed(line, part):
    p = plan(Server(REFUSED, line + OK))
    assert p["reason"] == "moves-too-much" and part in p["message"] and not p["executable"] and "id" not in p


def test_a_symfony_patch_may_move():
    assert plan(Server(REFUSED, "  - Upgrading symfony/asset (v7.4.1 => v7.4.2)\n" + OK))["executable"]


def test_refusal_names_the_reason_from_the_first_answer():
    p = plan(Server(REFUSED, "  Problem 1\n    - something else entirely\n"))
    assert p["reason"] == "other-package" and "this site has 1.2.0" in p["message"] and p["composer"].startswith("Problem")


def test_unreadable_refusal_keeps_composers_text():
    p = plan(Server("  Problem 1\n    - riddle\n", "  Problem 1\n    - riddle\n"))
    assert p["reason"] == "unresolved" and "riddle" in p["composer"]


@pytest.mark.parametrize("spec,reason", [
    ("contao/news-bundle", "already-installed"), ("gallery", "bad-name"), ("acme/gallery:", "bad-name"),
    ("--dev", "bad-name"), ("webwerkwien/contao-ai-core-bundle", "own-bundle")])
def test_refused_without_asking_composer(spec, reason):
    server = Server()
    assert plan(server, spec)["reason"] == reason and server.commands == []


def test_only_contao_extensions():
    p = plan(Server(OK), desc=describe({**TYPES, "acme/gallery": "library"}))
    assert p["reason"] == "not-an-extension" and "'library'" in p["message"]


def test_private_package_type_comes_from_the_server():
    desc = describe({"acme/helper": "library"})
    p = plan(Server(OK, show='{"type": "contao-bundle"}'), desc=desc)
    assert p["executable"] and any("not on Packagist" in n for n in p["notes"])
    assert plan(Server(OK, show=""), desc=desc)["reason"] == "not-an-extension"


def test_unstable_only_when_asked_for():
    dev = OK.replace("3.4.4", "dev-main 1f34aec")
    assert plan(Server(dev))["reason"] == "unstable"
    assert plan(Server(dev), "acme/gallery:^3.4")["reason"] == "unstable"
    assert plan(Server(dev), "acme/gallery:dev-main")["executable"]


def test_plugin_without_permission():
    desc = describe({**TYPES, "acme/helper": "composer-plugin"})
    p = plan(Server(OK), desc=desc)
    assert p["reason"] == "plugin-not-allowed" and p["plugins"] == ["acme/helper"]
    assert plan(Server(OK, allow='{"acme/helper":true}'), desc=desc)["executable"]


def test_unknown_type_of_a_dependency_is_asked_on_the_server():
    desc = describe({"acme/gallery": "contao-bundle"})
    assert plan(Server(OK, show='{"type": "composer-plugin"}'), desc=desc)["reason"] == "plugin-not-allowed"
    assert plan(Server(OK, show='{"type": "library"}'), desc=desc)["executable"]
    p = plan(Server(OK, show=""), desc=desc)
    assert p["reason"] == "unknown-type" and "acme/helper" in p["message"]


def test_notes():
    p = plan(Server(OK), desc=describe(abandoned="acme/new", managerPlugin=False))
    assert p["executable"] and "acme/new" in p["notes"][0] and "does not load" in p["notes"][1]


def test_open_findings_stay_visible():
    p = plan(Server(OK), findings={"acme/lib": [{"id": "PKSA-1"}]})
    assert [f["id"] for f in p["remaining"]] == ["PKSA-1"]


@pytest.mark.parametrize("answer,problems", [
    ({"other": [], "require": {"acme/gallery": "^3.4"}}, 0),
    ({"other": [], "require": {"acme/gallery": "^3.3"}}, 1),
    ({"other": [], "require": {}}, 1),
    ({"other": ["config"], "require": {"acme/gallery": "^3.4"}}, 1),
    ({"other": [], "require": {"acme/gallery": "^3.4", "acme/lib": "*"}}, 1),
    ({"error": "unreadable"}, 1)])
def test_json_differences(answer, problems):
    backend = MagicMock(php_path="php")
    backend.run_raw.return_value = {"stdout": json.dumps(answer), "returncode": 0}
    assert len(cr.json_differences(backend, "/srv/bak", {"package": "acme/gallery", "constraint": "^3.4"})) == problems


@pytest.mark.skipif(not shutil.which("php"), reason="needs php")
@pytest.mark.parametrize("after,problems", [
    ({"require": {"a/b": "1", "acme/gallery": "^3.4"}, "config": {"x": "1"}}, 0),
    ({"require": {"acme/gallery": "^3.4", "a/b": "1"}, "config": {"x": "1"}}, 0),
    ({"require": {"a/b": "1", "acme/gallery": "^3.4"}, "config": {"x": 1}}, 1),
    ({"require": {"a/b": "1", "acme/gallery": "^3.4"}, "config": {"x": "1"}, "require-dev": {}}, 1),
    ({"require": {"a/b": "2", "acme/gallery": "^3.4"}, "config": {"x": "1"}}, 1)])
def test_the_comparison_itself_in_php(tmp_path, after, problems):
    (tmp_path / "bak").mkdir()
    (tmp_path / "bak/composer.json").write_text(json.dumps({"require": {"a/b": "1"}, "config": {"x": "1"}}))
    (tmp_path / "composer.json").write_text(json.dumps(after))
    # A file, not -r: Windows would take the quotes out of the argument.
    (tmp_path / "diff.php").write_text("<?php " + cr._JSON_DIFF_PHP)
    out = subprocess.run([shutil.which("php"), "diff.php", "bak/composer.json"], cwd=tmp_path, capture_output=True,
                         text=True).stdout
    backend = MagicMock(php_path="php")
    backend.run_raw.return_value = {"stdout": out, "returncode": 0}
    assert len(cr.json_differences(backend, "bak", {"package": "acme/gallery", "constraint": "^3.4"})) == problems


def test_lock_problems_judges_only_what_is_new():
    lock = {"packages": [{"name": "acme/old", "type": "composer-plugin"}, {"name": "acme/new", "type": "composer-plugin"}]}
    backend = MagicMock(php_path="php")
    backend.run_raw.return_value = {"stdout": "{}", "returncode": 0}
    unknown = cr.lock_problems(backend, "composer", {"packages": [{"name": "acme/x"}]}, {})
    assert "acme/x" in unknown[0] and "type" in unknown[0]
    assert cr.lock_problems(backend, "composer", None, {}) != []
    assert "acme/new" in cr.lock_problems(backend, "composer", lock, {"acme/old": "1.0"})[0]
    assert cr.lock_problems(backend, "composer", lock, {"acme/old": "1.0", "acme/new": "1.0"}) == []
