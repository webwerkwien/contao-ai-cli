"""Planning `contao update --raise` (core/contao_raise.py, v1.27.0): nothing on the site changes."""
import json
from unittest.mock import MagicMock

import pytest

from contao_ai_cli.core import contao_raise as cr
from contao_ai_cli.core import contao_update

GALLERY, SHOP, ADDON = "acme/gallery", "acme/shop", "acme/shop-addon"
LOCK = {"packages": [
    {"name": "contao/core-bundle", "version": "5.7.20", "type": "contao-bundle"},
    {"name": "contao/news-bundle", "version": "5.7.20", "require": {"contao/core-bundle": "self.version"}},
    {"name": "symfony/asset", "version": "v7.4.1", "type": "library"},
    {"name": GALLERY, "version": "3.1.4", "type": "contao-bundle"},
    {"name": SHOP, "version": "v0.9.26", "type": "contao-bundle"},
    {"name": ADDON, "version": "0.4.0", "type": "contao-bundle"},
    {"name": "acme/helper", "version": "1.2.0", "type": "contao-bundle"},
    {"name": "acme/lib", "version": "1.2.0", "type": "library"},
    {"name": "acme/checkout", "version": "dev-main", "type": "contao-bundle"}]}
FACTS = {"require": {"contao/manager-bundle": "5.7.*", GALLERY: "^3.1", SHOP: "^0.9", ADDON: "^0.4", "acme/checkout": "@dev"},
         "needs": {GALLERY: ["acme/helper", "acme/lib"], "acme/helper": ["acme/lib"]}}
RELEASES = {GALLERY: ["4.0.1", "4.0.0", "3.3.0", "3.2.2", "3.2.0", "3.1.4", "4.1.0-RC1", "dev-main"],
            SHOP: ["v0.11.0", "v0.10.1", "v0.10.0", "v0.9.26"], ADDON: ["0.5.0", "0.4.0"]}
UP = {GALLERY: "  - Upgrading acme/gallery (3.1.4 => 3.2.2)\n", SHOP: "  - Upgrading acme/shop (v0.9.26 => v0.10.1)\n",
      ADDON: "  - Upgrading acme/shop-addon (0.4.0 => 0.5.0)\n"}
REFUSED = ("Your requirements could not be resolved to an installable set of packages.\n  Problem 1\n"
           "    - acme/gallery[3.2.0, ..., 3.2.2] require acme/lib ^2.0 -> found acme/lib[2.0.0] but the package is "
           "fixed to 1.2.0 (lock file version) by a partial update and that version does not match.\n")


def describe(package, version):
    return {"package": package, "version": version, "known": True, "type": "library", "license": ["MIT"]}


class Server:
    def __init__(self, *answers, releases=None):
        self.answers, self.releases, self.commands = list(answers), RELEASES if releases is None else releases, []
        self.backend = MagicMock(php_path="php")
        self.backend.run_raw.side_effect = self.run_raw

    def run_raw(self, command, **kwargs):
        self.commands.append(command)
        if " require " in command:
            assert "--dry-run" in command, "planning must never run a real require"
            out = self.answers.pop(0)
            return {"returncode": 2 if "Problem" in out or "does not exist" in out else 0, "stdout": out, "stderr": ""}
        if " show -a " in command:
            name = command.split(" show -a ")[1].split(" ")[0].strip("'")
            found = self.releases.get(name)
            return {"returncode": 0, "stdout": "" if found is None else json.dumps({"name": name, "versions": found}), "stderr": ""}
        if " config allow-plugins " in command:
            return {"returncode": 0, "stdout": "{}", "stderr": ""}
        raise AssertionError(f"unexpected command {command}")

    @property
    def asked(self):
        return [c for c in self.commands if " require " in c]


def plan(server, *specs, desc=describe, facts=FACTS, **situation):
    base = {"composer": "composer", "via": "composer", "lock": LOCK, "lockHash": "a" * 64, "findings": {},
            "pendingMigrations": {"migrations": [], "schema": []}, "php": "8.4.1", "composerVersion": "2.11.0"}
    return cr.build_plan(server.backend, specs, situation={**base, **situation}, facts=facts, describe=desc)


def test_a_plan_changes_only_the_named_constraint():
    server = Server(UP[GALLERY])
    p = plan(server, f"{GALLERY}:^3.2")
    assert p["status"] == "ok" and p["executable"] and p["kind"] == "raise" and p["requireFlags"] == []
    assert p["list"] == [f"{GALLERY}:^3.2"]
    assert p["raised"] == [{"package": GALLERY, "from": "3.1.4", "to": "3.2.2", "constraintFrom": "^3.1",
                            "constraintTo": "^3.2", "breaking": False, "skipped": []}]
    assert p["branchChanges"] == [{"package": GALLERY, "from": "3.1", "to": "3.2", "fix": None}]
    assert "--update-with-dependencies" not in server.asked[0] and contao_update.id_of(p) == p["id"]


def test_the_constraint_is_taken_literally():
    server = Server(UP[SHOP])
    p = plan(server, f"{SHOP}:>=0.10 <1.0")
    assert p["raised"][0]["constraintTo"] == ">=0.10 <1.0" and "'acme/shop:>=0.10 <1.0'" in server.asked[0]


def test_a_bare_name_lists_the_branches_and_plans_nothing():
    server = Server()
    p = plan(server, GALLERY, SHOP)
    assert p["status"] == "ok" and not p["executable"] and "id" not in p and server.asked == []
    gallery, shop = p["available"]
    assert [(b["branch"], b["newest"], b["breaking"]) for b in gallery["branches"]] == [
        ("3.2", "3.2.2", False), ("3.3", "3.3.0", False), ("4.0", "4.0.1", True)]
    assert [(b["branch"], b["breaking"]) for b in shop["branches"]] == [("0.10", True), ("0.11", True)]
    assert shop["branches"][0]["command"] == 'contao update --raise "acme/shop:^0.10"'


def test_one_bare_name_among_several_plans_nothing():
    server = Server()
    p = plan(server, f"{SHOP}:^0.10", ADDON)
    assert [e["package"] for e in p["available"]] == [ADDON] and not p["executable"] and server.asked == []


def test_unreadable_releases_are_not_called_up_to_date():
    p = plan(Server(releases={}), GALLERY)
    assert p["available"][0]["branches"] is None and "did not list" in p["message"] and "No newer" not in p["message"]


def test_the_newest_branch_says_so():
    p = plan(Server(releases={GALLERY: ["3.1.4", "3.1.5"]}), GALLERY)
    assert p["available"][0]["branches"] == [] and f"No newer branch: {GALLERY}." in p["message"]


@pytest.mark.parametrize("old,new,expected", [
    ("3.1.4", "3.2.0", False), ("3.1.4", "4.0.0", True), ("0.9.26", "0.10.0", True), ("v0.9.26", "0.9.27", False),
    ("0.9.1", "1.0.0", True)])
def test_breaking(old, new, expected):
    assert cr.breaking(old, new) is expected


def test_below_1_0_is_said_and_not_refused():
    p = plan(Server("  - Upgrading acme/shop (v0.9.26 => v0.11.0)\n"), f"{SHOP}:^0.11")
    assert p["executable"] and p["raised"][0]["breaking"] and p["raised"][0]["skipped"] == ["0.10"]
    assert any("below 1.0" in n and "0.10" in n for n in p["notes"])


def test_a_named_major_version_is_planned_with_a_note():
    p = plan(Server("  - Upgrading acme/gallery (3.1.4 => 4.0.1)\n"), f"{GALLERY}:^4.0")
    assert p["executable"] and any("new major version" in n for n in p["notes"])
    assert p["raised"][0]["skipped"] == ["3.2", "3.3"]


def test_several_go_into_one_plan():
    server = Server(UP[SHOP] + UP[ADDON])
    p = plan(server, f"{SHOP}:^0.10", f"{ADDON}:^0.5")
    assert p["list"] == [f"{SHOP}:^0.10", f"{ADDON}:^0.5"] and [r["to"] for r in p["raised"]] == ["v0.10.1", "0.5.0"]
    assert "acme/shop:^0.10" in server.asked[0] and "acme/shop-addon:^0.5" in server.asked[0]


def test_dependencies_move_only_when_nothing_else_works():
    p = plan(Server(REFUSED, "  - Upgrading acme/lib (1.2.0 => 2.0.0)\n" + UP[GALLERY]), f"{GALLERY}:^3.2")
    assert p["requireFlags"] == ["--update-with-dependencies", "--minimal-changes"] and p["executable"]


def test_a_refusal_names_the_reason_from_the_first_answer():
    p = plan(Server(REFUSED, REFUSED), f"{GALLERY}:^3.2")
    assert p["reason"] == "other-package" and "acme/lib ^2.0" in p["message"] and not p["executable"]


def test_a_dependency_nobody_needs_may_go_and_is_named():
    p = plan(Server(UP[GALLERY] + "  - Removing acme/lib (1.2.0)\n  - Removing acme/helper (1.2.0)\n"), f"{GALLERY}:^3.2")
    assert p["executable"] and any("removed: acme/lib, acme/helper" in n for n in p["notes"])
    note = next(n for n in p["notes"] if n.startswith("Among them"))
    assert "acme/helper" in note and "acme/lib" not in note


@pytest.mark.parametrize("line,part", [
    ("  - Upgrading contao/core-bundle (5.7.20 => 5.7.21)\n", "Contao itself"),
    ("  - Removing contao/news-bundle (5.7.20)\n", "would remove contao/news-bundle"),
    ("  - Upgrading symfony/asset (v7.4.1 => v8.0.0)\n", "another branch")])
def test_moves_that_are_never_allowed(line, part):
    p = plan(Server(REFUSED, line + UP[GALLERY]), f"{GALLERY}:^3.2")
    assert p["reason"] == "moves-too-much" and part in p["message"] and "id" not in p


@pytest.mark.parametrize("spec,reason,part", [
    ("contao/news-bundle:^6.0", "contao-package", "--to X.Y"), ("symfony/asset:^8.0", "contao-package", "--to X.Y"),
    ("webwerkwien/contao-ai-core-bundle:^2.0", "own-bundle", "bundle update core"),
    ("acme/unknown:^1.0", "not-installed", "contao require acme/unknown"),
    ("acme/lib:^2.0", "not-direct", "installed for acme/gallery, acme/helper"),
    ("acme/checkout:^1.0", "not-a-release", "dev-main"), ("Acme/Gallery:^4.0", "bad-name", "all lower case")])
def test_what_is_not_raised_here(spec, reason, part):
    server = Server()
    p = plan(server, spec)
    assert p["reason"] == reason and part in p["message"] and server.commands == []


def test_the_same_package_twice():
    assert plan(Server(), f"{GALLERY}:^3.2", f"{GALLERY}:^3.3")["reason"] == "named-twice"


@pytest.mark.parametrize("answer,spec,reason", [
    ("Nothing to modify in lock file\n", f"{GALLERY}:^3.0", "nothing-to-raise"),
    ("  - Downgrading acme/gallery (3.1.4 => 3.0.9)\n", f"{GALLERY}:3.0.*", "older"),
    ("  - Upgrading acme/gallery (3.1.4 => 4.1.0-RC1)\n", f"{GALLERY}:^4.1", "unstable")])
def test_a_constraint_that_leads_nowhere_newer(answer, spec, reason):
    p = plan(Server(answer), spec)
    assert p["reason"] == reason and not p["executable"]


def test_an_unstable_release_only_when_asked_for():
    assert plan(Server("  - Upgrading acme/gallery (3.1.4 => 4.1.0-RC1)\n"), f"{GALLERY}:^4.1@RC")["executable"]


def test_open_migrations_come_first():
    server = Server()
    p = plan(server, f"{GALLERY}:^3.2", pendingMigrations={"migrations": ["Version500"], "schema": []})
    assert p["reason"] == "pending-migrations" and p["pending"] == ["Version500"] and server.asked == []
    assert plan(Server(), f"{GALLERY}:^3.2", pendingMigrations=None)["reason"] == "migrations-unknown"


def test_an_open_drop_does_not_block():
    p = plan(Server(UP[GALLERY]), f"{GALLERY}:^3.2",
             pendingMigrations={"migrations": [], "schema": ["ALTER TABLE tl_shop DROP currency"]})
    assert p["executable"]


def test_a_new_composer_plugin_needs_permission():
    def plugin(package, version):
        return {**describe(package, version), "type": "composer-plugin"}
    p = plan(Server("  - Installing acme/plugin (1.0.0)\n" + UP[GALLERY]), f"{GALLERY}:^3.2", desc=plugin)
    assert p["reason"] == "plugin-not-allowed" and not p["executable"]


def test_the_vulnerabilities_it_closes():
    findings = {GALLERY: [{"id": "GHSA-x", "affected": "<3.2.0"}]}
    p = plan(Server(UP[GALLERY]), f"{GALLERY}:^3.2", findings=findings)
    assert len(p["fixes"]) == 1 and p["remaining"] == []


def test_a_release_with_four_numbers_is_a_release_too():
    lock = {"packages": [*LOCK["packages"], {"name": "acme/suite", "version": "1.1.3.12013", "type": "contao-bundle"}]}
    facts = {**FACTS, "require": {**FACTS["require"], "acme/suite": "^1.1"}}
    server = Server("  - Upgrading acme/suite (1.1.3.12013 => 1.2.0.13001)\n",
                    releases={"acme/suite": ["1.2.0.13001", "1.2.0.12900", "1.1.3.12013", "1.3.0-beta1"]})
    listed = plan(server, "acme/suite", lock=lock, facts=facts)["available"][0]["branches"]
    assert [(b["branch"], b["newest"]) for b in listed] == [("1.2", "1.2.0.13001")]
    p = plan(server, "acme/suite:^1.2", lock=lock, facts=facts)
    assert p["executable"] and p["raised"][0]["to"] == "1.2.0.13001"
