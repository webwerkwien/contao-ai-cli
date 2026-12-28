"""Planning `contao update --to` (core/contao_jump.py, v1.25.0): nothing on the site changes."""
import json
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

from contao_ai_cli.core import contao_jump as cj
from contao_ai_cli.core import contao_update, resolver

CORE = "contao/core-bundle"
RELEASES = ["4.13.60", "5.3.56", "5.3.57", "5.6.9", "5.7.19", "5.7.20", "6.0.10", "6.1.0-RC1"]


def lock(core="5.3.57", **extra):
    packages = {CORE: core, "contao/manager-bundle": core, "contao/news-bundle": core, "contao/conflicts": "dev-main",
                "acme/gallery": "2.3.7", "acme/helper": "5.4.2", "symfony/asset": "v6.4.39", **extra}
    bound = {"contao/manager-bundle", "contao/news-bundle"}
    return {"packages": [{"name": n, "version": v, "packagist": True,
                          "require": {CORE: "self.version"} if n in bound else {}} for n, v in packages.items()]}


FACTS = {"require": {"contao/manager-bundle": "5.3.*", "contao/news-bundle": "^5.3", "contao/conflicts": "@dev",
                     "acme/gallery": "^2.3"},
         "needs": {"acme/gallery": ["acme/helper", CORE], "acme/helper": [CORE]},
         "html5": [], "twig": [], "phpFiles": 0}
OK57 = ("  - Upgrading contao/core-bundle (5.3.57 => 5.7.20)\n  - Upgrading contao/manager-bundle (5.3.57 => 5.7.20)\n"
        "  - Upgrading contao/news-bundle (5.3.57 => 5.7.20)\n  - Upgrading symfony/asset (v6.4.39 => v7.4.8)\n"
        "  - Installing acme/new (1.0.0)\n  - Removing contao-components/chosen (1.2.0)\n")
OK60 = OK57.replace("5.7.20", "6.0.10").replace("5.3.57", "5.7.20").replace("v6.4.39", "v7.4.8")
PROBLEM = "Your requirements could not be resolved to an installable set of packages.\n  Problem 1\n    - some text\n"
WHY = """acme/helper           5.4.2  requires         contao/core-bundle (^4.13.41 || ^5.3.5)
contao/news-bundle    5.7.20 requires         contao/core-bundle (self.version)
acme/gallery          2.3.7  requires         contao/core-bundle (^5.3)
contao/core-bundle    6.0.10 requires         doctrine/persistence (^4.0)
x/y                   -      does not require doctrine/persistence (but 3.4.5 is installed)
x/y                   -      requires         contao/core-bundle (^5.7)
Not finding what you were looking for? Try calling `composer update` to get another view on the problem.
"""


def metadata(package, *_):
    return {
        CORE: [{"version": "6.0.10", "require": {"php": "^8.4"}}, {"version": "5.7.20", "require": {"php": "^8.3"}}],
        "acme/gallery": [{"version": "3.1.0", "require": {CORE: "^5.7 || ^6.0"}},
                         {"version": "2.3.7", "require": {CORE: "^5.3"}}],
        "acme/helper": [{"version": "5.4.2", "require": {CORE: "^4.13.41 || ^5.3.5"}}],
    }.get(package)


def describe(package, version):
    return {"package": package, "version": version, "known": True, "type": "library", "license": ["MIT"]}


class Server:
    def __init__(self, dry=OK57, why=WHY):
        self.dry, self.why, self.commands = dry, why, []
        self.backend = MagicMock(php_path="php")
        self.backend.run_raw.side_effect = self.run_raw

    def run_raw(self, command, **kwargs):
        self.commands.append(command)
        if " require " in command:
            assert "--dry-run" in command, "planning must never run a real require"
            return {"returncode": 2 if "Problem" in self.dry or "does not exist" in self.dry else 0,
                    "stdout": self.dry, "stderr": ""}
        if " why-not " in command:
            return {"returncode": 0, "stdout": self.why, "stderr": ""}
        if " config allow-plugins " in command:
            return {"returncode": 0, "stdout": "{}", "stderr": ""}
        raise AssertionError(f"unexpected command {command}")


def plan(to="5.7", server=None, facts=None, core="5.3.57", desc=describe, with_=(), ignore_html5=False, releases=RELEASES,
         meta=metadata, **situation):
    base = {"composer": "composer", "via": "composer", "lock": lock(core), "lockHash": "a" * 64, "findings": {},
            "pendingMigrations": {"migrations": [], "schema": []}, "php": "8.4.1", "composerVersion": "2.11.4"}
    return cj.build_plan((server or Server()).backend, to, with_=with_, ignore_html5=ignore_html5,
                         situation={**base, **situation}, releases=lambda p: releases, metadata=meta, describe=desc,
                         facts={**FACTS, **(facts or {})})


FACTS57 = {"require": {"contao/manager-bundle": "5.7.*", "contao/news-bundle": "^5.7", "contao/conflicts": "@dev",
                       "acme/gallery": "^2.3"}}


def plan6(dry=OK60, **over):
    over.setdefault("server", Server(dry))
    facts = {**FACTS57, **over.pop("facts", {})}
    return plan("6.0", core="5.7.20", facts=facts, **over)


# --- constraints -------------------------------------------------------------------------------


@pytest.mark.parametrize("constraint,version,expected", [
    ("^5.3", "5.7.20", True), ("^5.3", "6.0.10", False), ("5.3.*", "5.7.20", False), ("5.7.*", "5.7.20", True),
    ("~5.3", "5.7.20", True), ("~5.3.0", "5.7.20", False), ("^4.13 || ^5.3", "5.7.20", True),
    ("^4.13|^5.3", "6.0.10", False), (">=5.3 <6.0", "5.7.20", True), (">= 5.3, < 6.0-dev", "6.0.10", False),
    ("*", "6.0.10", True), ("@dev", "6.0.10", True), ("*@dev", "6.0.10", True), ("^0.3", "0.4.0", False),
    ("^0.3", "0.3.9", True), ("5.7.20", "5.7.20", True), ("5.3 - 5.7", "5.7.20", None), ("dev-main", "5.7.20", None),
    ("dev-main || ^5.3", "5.7.20", True), ("^5.3 || dev-main", "6.0.10", None), ("", "5.7.20", None), ("v5.7.*", "5.7.1", True),
])
def test_which_versions_a_constraint_allows(constraint, version, expected):
    assert resolver.allows(constraint, version) is expected


@pytest.mark.parametrize("old,new", [("^5.7", "^6.0"), ("5.7.*", "6.0.*"), ("~5.7.0", "~6.0.0"), ("^5.3 || ^5.7", "^6.0"),
                                     ("^5.7 || ^6.0", "^5.7 || ^6.0"), ("dev-main", "dev-main"), ("5.7 - 6.0", "5.7 - 6.0")])
def test_a_constraint_is_only_rewritten_when_it_excludes_the_target(old, new):
    assert resolver.raised_constraint(old, "6.0.10") == new


# --- the target --------------------------------------------------------------------------------


@pytest.mark.parametrize("to,core,reason,named", [
    ("6", "5.7.20", "bad-target", "major.minor"), ("5.7.20", "5.3.57", "bad-target", "major.minor"),
    ("5.3", "5.3.57", "not-newer", "5.3.57"), ("5.3", "5.7.20", "not-newer", "5.7.20"),
    ("6.0", "5.3.57", "step-between", "--to 5.7"), ("6.1", "5.7.20", "no-release", "6.0"),
    ("5.7", "5.3.56", "not-newest-patch", "--scope contao"), ("5.3", "4.13.60", "too-old", "5.3"),
    ("6.0", "dev-main", "no-version", "dev-main")])
def test_refused_targets_name_the_next_step(to, core, reason, named):
    server = Server()
    p = plan(to, core=core, server=server)
    assert (p["status"], p["executable"], p["reason"]) == ("error", False, reason)
    assert named in p["message"] and server.commands == []


def test_packagist_out_of_reach_is_not_taken_for_no_release():
    assert plan(releases=None)["reason"] == "packagist-unreachable"


@pytest.mark.parametrize("pending,reason", [
    (None, "migrations-unknown"),
    ({"migrations": ["Version50"], "schema": []}, "pending-migrations"),
    ({"migrations": [], "schema": ["ALTER TABLE tl_page ADD x INT"]}, "pending-migrations"),
    ({"migrations": [], "schema": ["DROP TABLE tl_old", "ALTER TABLE tl_page DROP currency"]}, None)])
def test_open_migrations_come_first_but_left_over_columns_do_not_block(pending, reason):
    assert plan(pendingMigrations=pending).get("reason") == reason


def test_php_of_the_shell_must_fit():
    p = plan6(php="8.3.9")
    assert p["reason"] == "php-too-old" and "^8.4" in p["message"]


def test_the_website_php_is_never_claimed_to_fit():
    notes = " ".join(plan()["notes"])
    assert "^8.3" in notes and "hosting" in notes and "test copy" in notes


def test_composer_without_minimal_changes_is_refused():
    assert plan(server=Server('The "--minimal-changes" option does not exist.'))["reason"] == "composer-too-old"


def test_a_site_without_the_managed_edition_is_refused():
    assert plan(facts={"require": {CORE: "^5.3"}})["reason"] == "not-managed"


# --- the plan ----------------------------------------------------------------------------------


def test_a_plan_names_every_contao_package_and_every_changed_constraint():
    server = Server()
    p = plan(server=server)
    assert p["status"] == "ok" and p["executable"] and p["kind"] == "jump", p.get("message")
    assert p["list"] == ["contao/manager-bundle:5.7.*", "contao/news-bundle:^5.3", "contao/conflicts:@dev"]
    assert (p["from"], p["to"], p["target"]) == ("5.3.57", "5.7", "5.7.20")
    assert p["require"] == [{"package": "contao/manager-bundle", "from": "5.3.*", "to": "5.7.*"}]
    assert [c["package"] for c in p["changes"] if c["action"] == "remove"] == ["contao-components/chosen"]
    assert "--update-with-all-dependencies --minimal-changes --dry-run" in server.commands[0]
    assert contao_update.id_of(p) == p["id"]


def test_the_id_changes_with_the_list():
    p = plan()
    assert contao_update.id_of({**p, "list": [*p["list"], "acme/x:^1.0"]}) != p["id"]


def test_missing_conflicts_package_is_added():
    p = plan(facts={"require": {"contao/manager-bundle": "5.3.*"}})
    assert p["list"][-1] == "contao/conflicts:*@dev"
    assert {"package": "contao/conflicts", "from": None, "to": "*@dev"} in p["require"]


def test_a_core_that_stays_behind_is_not_a_jump():
    p = plan(server=Server("  - Upgrading symfony/asset (v6.4.39 => v7.4.8)\n"))
    assert p["reason"] == "target-not-reached" and not p["executable"]


def test_a_new_composer_plugin_needs_the_user():
    def desc(package, version):
        return {**describe(package, version), "type": "composer-plugin"}
    assert plan(desc=desc)["reason"] == "plugin-not-allowed"


# --- what is in the way --------------------------------------------------------------------------


def test_blocking_extensions_are_named_with_the_release_that_fits():
    p = plan6(PROBLEM)
    assert p["reason"] == "blocked" and not p["executable"]
    blocked = {b["package"]: b for b in p["blocked"]}
    assert set(blocked) == {"acme/gallery", "acme/helper"}, "neither contao/* nor the root project"
    assert blocked["acme/gallery"]["fits"] == "3.1.0" and "--with acme/gallery:^3.1" in blocked["acme/gallery"]["message"]
    assert blocked["acme/helper"]["fits"] is None and blocked["acme/helper"]["requiredBy"] == ["acme/gallery"]
    assert "acme/gallery" in p["message"]


def test_an_extension_bound_to_another_contao_package_is_named_too():
    site = lock("5.7.20", **{"acme/demo": "5.7.4", "acme/reader": "1.0.0"})
    needs = {"acme/demo": {"contao/manager-bundle": "5.7.*", "contao/news-bundle": "5.7.*"},
             "acme/reader": {"contao/news-bundle": "^5.3 || ^6.0"}}
    for p in site["packages"]:
        p["require"] = needs.get(p["name"], p["require"])

    def releases(package, *_):
        if package == "acme/demo":
            return [{"version": "6.1.0", "require": {"contao/manager-bundle": "6.1.*"}},
                    {"version": "6.0.3", "require": {"contao/manager-bundle": "6.0.*", "contao/news-bundle": "6.0.*"}}]
        return metadata(package)

    p = plan6(server=Server(PROBLEM, why=""), lock=site, meta=releases,
              facts={"require": {**FACTS57["require"], "acme/demo": "^5.7"}})
    assert p["reason"] == "blocked" and [b["package"] for b in p["blocked"]] == ["acme/demo"]
    demo = p["blocked"][0]
    assert demo["fits"] == "6.0.3" and "--with acme/demo:^6.0" in demo["message"]
    assert "contao/manager-bundle 5.7.*" in demo["message"], "names the package it is bound to"


def test_a_fitting_release_within_the_present_constraint_needs_none_in_the_call():
    p = plan6(PROBLEM, facts={"require": {**FACTS57["require"], "acme/gallery": ">=2.3"}})
    message = next(b for b in p["blocked"] if b["package"] == "acme/gallery")["message"]
    assert "--with acme/gallery`" in message


def test_unknown_on_packagist_is_not_the_same_as_no_release():
    p = plan6(PROBLEM, meta=lambda name, *_: metadata(CORE) if name == CORE else None)
    assert all(b["fits"] is None and "Packagist" in b["message"] for b in p["blocked"])


def test_an_unreadable_requirement_is_not_taken_for_no_release():
    odd = {"acme/gallery": [{"version": "3.0.0", "require": {CORE: "5.7 - 6.0"}}]}
    p = plan6(PROBLEM, meta=lambda name, *_: odd.get(name) or metadata(name))
    assert "unknown" in next(b for b in p["blocked"] if b["package"] == "acme/gallery")["message"]


def test_an_extension_named_in_the_call_is_part_of_the_plan():
    server = Server(OK60 + "  - Upgrading acme/gallery (2.3.7 => 3.1.0)\n")
    p = plan6(server=server, with_=("acme/gallery:^3.1",))
    assert p["executable"] and "acme/gallery:^3.1" in p["list"]
    assert {"package": "acme/gallery", "from": "^2.3", "to": "^3.1"} in p["require"]
    assert "'acme/gallery:^3.1'" in server.commands[0]


@pytest.mark.parametrize("spec", ["acme/helper:^6.0", "acme/unknown:^1.0", "contao/news-bundle:^6.0", "Bad Name"])
def test_with_takes_only_extensions_the_project_requires_itself(spec):
    assert plan6(with_=(spec,))["reason"] == "bad-with"


def test_own_html5_templates_stop_a_jump_to_6():
    facts = {"html5": ["templates/fe_page.html5"], "twig": ["templates/a.html.twig"], "phpFiles": 3}
    p = plan6(facts=facts)
    assert p["reason"] == "html5-templates" and p["followUp"]["html5"] == ["templates/fe_page.html5"]
    assert p["changes"] and "--ignore-html5" in p["message"]
    allowed = plan6(facts=facts, ignore_html5=True)
    assert allowed["executable"] and allowed["followUp"]["twig"] == ["templates/a.html.twig"]
    assert "6.0/UPGRADE.md" in allowed["followUp"]["upgradeNotes"] and allowed["followUp"]["phpFiles"] == 3


def test_html5_templates_do_not_matter_within_5():
    assert plan(facts={"html5": ["templates/fe_page.html5"]})["executable"]


def test_blockers_and_templates_are_reported_together():
    p = plan6(PROBLEM, facts={"html5": ["templates/fe_page.html5"]})
    assert p["reason"] == "blocked" and p["followUp"]["html5"] and "html5" in p["message"]


@pytest.mark.skipif(not shutil.which("php"), reason="needs php")
def test_the_facts_script_reads_a_project(tmp_path):
    (tmp_path / "composer.json").write_text(json.dumps({"require": {"contao/manager-bundle": "5.7.*"}}))
    (tmp_path / "composer.lock").write_text(json.dumps({"packages": [{"name": "a/b", "require": {"c/d": "^1"}}]}))
    for name, text in {"templates/sub/x.html5": "", "contao/templates/y.html5": "", "src/A.php": "",
                       "templates/old.html.twig": "{{ a|insert_tag_raw }}", "templates/ok.html.twig": "{{ a }}",
                       "templates/ns.html.twig": "{% extends '@Contao_Global/x' %}"}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)

    def run_raw(command, stdin_data=None, **kwargs):
        r = subprocess.run(["php"], input=stdin_data, capture_output=True, text=True, cwd=tmp_path)
        return {"returncode": r.returncode, "stdout": r.stdout, "stderr": r.stderr}
    facts = cj.read_facts(MagicMock(php_path="php", run_raw=run_raw))
    assert facts["require"] == {"contao/manager-bundle": "5.7.*"} and facts["needs"] == {"a/b": ["c/d"]}
    assert facts["html5"] == ["contao/templates/y.html5", "templates/sub/x.html5"] and facts["phpFiles"] == 1
    assert facts["twig"] == ["templates/ns.html.twig", "templates/old.html.twig"]


def test_unreadable_facts_stop_the_plan():
    backend = MagicMock(php_path="php")
    backend.run_raw.return_value = {"returncode": 255, "stdout": "", "stderr": ""}
    assert cj.read_facts(backend) is None


@pytest.mark.skipif(not shutil.which("php"), reason="needs PHP")
def test_the_lock_read_on_the_server_keeps_the_bonds_to_contao(tmp_path):
    (tmp_path / "composer.lock").write_text(json.dumps({"packages": [
        {"name": "acme/demo", "version": "1.0", "require": {"contao/manager-bundle": "5.7.*", "php": "^8.3"}}]}), "utf-8")
    (tmp_path / "lock.php").write_text("<?php " + contao_update._LOCK_PHP, "utf-8")
    out = subprocess.run(["php", "lock.php"], cwd=tmp_path, capture_output=True, text=True).stdout
    assert json.loads(out)["packages"][0]["require"] == {"contao/manager-bundle": "5.7.*"}
