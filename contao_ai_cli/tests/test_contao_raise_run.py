"""Carrying out a `contao update --raise` plan (core/update_run.py, cli/cli_contao.py, v1.27.0)."""
import json

import pytest
from click.testing import CliRunner

from contao_ai_cli.cli import cli_contao
from contao_ai_cli.contao_cli import cli
from contao_ai_cli.core import contao_raise, contao_update, dca_schema, update_run
from contao_ai_cli.tests.test_contao_update_run import Site, make_plan
from contao_ai_cli.utils.contao_backend import ContaoBackendError

SHOP = "acme/shop"
ITEM = f"{SHOP}:>=0.10 <1.0"
CHANGES = [{"package": SHOP, "action": "upgrade", "from": "0.9.26", "to": "0.10.1"}]
RAISED = [{"package": SHOP, "from": "0.9.26", "to": "0.10.1", "constraintFrom": "^0.9", "constraintTo": ">=0.10 <1.0",
           "breaking": True, "skipped": []}]


def raise_plan(**over):
    return make_plan(**{"kind": "raise", "packages": [SHOP], "changes": CHANGES, "list": [ITEM], "requireFlags": [],
                        "raised": RAISED, "fixes": [], **over})


class RaiseSite(Site):
    def __init__(self, monkeypatch, migrated=1, **fail):
        super().__init__(monkeypatch, **fail)
        self.migrated = migrated
        self.before = {**self.lock, SHOP: "0.9.26"}
        self.lock = dict(self.before)
        self.dry = f"  - Upgrading {SHOP} (0.9.26 => 0.10.1)\n"
        self.pending = {"migrations": [], "schema": []}
        self.json_diff = {"other": [], "require": {SHOP: ">=0.10 <1.0"}, "now": {SHOP: ">=0.10 <1.0"}}
        self.tables = ["tl_page tl_shop", "tl_page tl_shop tl_shop_log"]
        monkeypatch.setattr(update_run, "console_commands", lambda b, lock: {"shop:a", "shop:b"}
                            if {p["name"]: p["version"] for p in lock["packages"]}[SHOP] == "0.10.1" else {"shop:a"})

    def situation(self, backend):
        return {**super().situation(backend), "pendingMigrations": self.pending}

    def migrate(self, backend, tables=False):
        assert tables
        self.writes.append("migrate")
        if self.fail.get("connection") == "migrate":
            raise ContaoBackendError("connection lost")
        if self.fail.get("migrate"):
            return {"migrations": 0, "schemaChanges": 0, "error": "boom"}
        return {"migrations": 0, "schemaChanges": self.migrated, "tables": {"created": [], "changed": ["tl_shop"]}}

    def run_raw(self, command, **kwargs):
        out = ""
        if " require " in command and "--dry-run" in command:
            out = self.dry
        elif " require " in command:
            assert "--no-install" in command and f"'{ITEM}'" in command
            self.writes.append("composer require --no-install")
            self.lock[SHOP] = "0.10.1"
        elif "information_schema.TABLES" in command:
            out = " t \n" + "\n".join(f" @@{t} " for t in self.tables.pop(0).split())
        elif " config allow-plugins " in command:
            out = "{}"
        elif 'json_encode(["other"' in command:
            out = json.dumps(self.json_diff)
        elif " -r " in command and "composer.lock" in command:
            out = json.dumps({"packages": [{"name": n, "version": v, "type": "library"} for n, v in self.lock.items()]})
        elif command.startswith("cp "):
            self.writes.append("restore lock")
            self.lock = dict(self.before)
        else:
            return super().run_raw(command, **kwargs)
        return {"returncode": 0, "stdout": out, "stderr": ""}


def run(site, plan=None):
    return update_run.execute(site.backend, plan or raise_plan(), session="site", backup_dir="../private/backups",
                              check_urls=["https://example.com/"])


def test_a_raise_in_order(monkeypatch):
    site = RaiseSite(monkeypatch)
    report = run(site)
    assert report["status"] == "ok", report["message"]
    assert site.writes == ["backup", "composer require --no-install", "maintenance on", "composer install", "migrate",
                           "cache", "maintenance off"]
    assert report["raised"] == RAISED and report["newCommands"] == ["shop:b"] and not site.locked
    assert report["message"].startswith("Raised: acme/shop 0.9.26 -> 0.10.1.")


def test_after_a_migration_code_and_database_go_back_together(monkeypatch):
    back = run(RaiseSite(monkeypatch))["wayBack"]
    steps = " | ".join(back["together"])
    assert "backup restore" in steps and "DROP TABLE IF EXISTS tl_shop_log" in steps and "orders" in back["warning"]
    assert "older extension" in back["note"] and "code" not in back


def test_without_a_migration_the_code_alone_goes_back(monkeypatch):
    back = run(RaiseSite(monkeypatch, migrated=0))["wayBack"]
    assert "backup restore" not in " ".join(back["together"]) and "warning" not in back


@pytest.mark.parametrize("fail", [{"migrate": True}, {"connection": "migrate"}])
def test_a_migration_cut_short_counts_as_migrated(monkeypatch, fail):
    report = run(RaiseSite(monkeypatch, **fail))
    assert report["status"] == "error" and "backup restore" in " ".join(report["wayBack"]["together"])


def test_a_failed_install_needs_the_code_only(monkeypatch):
    site = RaiseSite(monkeypatch, install=True)
    report = run(site)
    assert report["stage"] == "install" and site.maintenance
    assert "backup restore" not in " ".join(report["wayBack"]["together"])


def test_migrations_opened_since_the_plan_stop_the_run(monkeypatch):
    site = RaiseSite(monkeypatch)
    site.pending = {"migrations": ["Version500"], "schema": []}
    report = run(site)
    assert report["stage"] == "recheck" and "Version500" in report["message"] and site.writes == []


@pytest.mark.parametrize("diff", [
    {"other": ["scripts"]}, {"require": {SHOP: ">=0.10 <1.0", "acme/x": "^2.0"}}, {"now": {SHOP: "^0.10"}}])
def test_only_the_planned_constraint_may_change(monkeypatch, diff):
    site = RaiseSite(monkeypatch)
    site.json_diff.update(diff)
    report = run(site)
    assert report["stage"] == "resolve" and report["differences"] and site.lock == site.before
    assert "composer install" not in site.writes


def test_plans_of_a_raise_belong_to_contao_update():
    plan = raise_plan()
    assert update_run.check_plan(plan, "site") is None
    assert "contao update" in update_run.check_plan(plan, "site", "require")
    assert "edited" in update_run.check_plan({**plan, "list": [f"{SHOP}:^1.0"]}, "site")


# --- the command ---------------------------------------------------------------------------


@pytest.fixture
def cmd(monkeypatch, tmp_path):
    session = tmp_path / "site.json"
    session.write_text(json.dumps({"host": "example.com", "update": {
        "scope": ["contao"], "backupDir": "/bak", "backupLevel": "basic"}}))
    calls = {"plan": [], "run": [], "synced": [], "saved": []}
    monkeypatch.setattr(cli_contao, "_get_backend", lambda s: object())
    monkeypatch.setattr(cli_contao.site_check, "default_urls", lambda b: [])
    monkeypatch.setattr(cli_contao.manager_mod, "manager_state", lambda b: {})
    monkeypatch.setattr(contao_update, "save_plan", lambda plan, s: calls["saved"].append(plan["id"]) or "plan.json")
    monkeypatch.setattr(dca_schema, "load_schema", lambda table, path: {} if table == "tl_shop" else None)
    monkeypatch.setattr(dca_schema, "sync_table", lambda b, table, path: calls["synced"].append(table))

    def build(b, specs):
        calls["plan"].append(specs)
        if all(":" not in s for s in specs):
            return {"status": "ok", "executable": False, "message": "Nothing was planned.", "available": [
                {"package": SHOP, "installed": "0.9.26", "constraint": "^0.9", "branches": [
                    {"branch": "0.10", "newest": "0.10.1", "breaking": True,
                     "command": f'contao update --raise "{SHOP}:^0.10"'}]}]}
        return {**raise_plan(), "notes": ["Read its changelog."], "remaining": [], "blocked": [], "via": "composer"}
    monkeypatch.setattr(contao_raise, "build_plan", build)

    def execute(b, plan, **kwargs):
        calls["run"].append(kwargs)
        return {"status": "ok", "changes": plan["changes"], "newCommands": ["shop:b"],
                "migrate": {"tables": {"changed": ["tl_shop", "tl_page"]}}}
    monkeypatch.setattr(update_run, "execute", execute)

    def invoke(*args, plan=None):
        monkeypatch.setattr(contao_update, "load_plan", lambda i: plan)
        return CliRunner().invoke(cli, ["--session", str(session), "contao", "update", *args])
    invoke.calls = calls
    return invoke


def test_raise_plans_whatever_scope_is_saved(cmd):
    r = cmd("--raise", ITEM)
    assert r.exit_code == 0, r.output
    assert cmd.calls["plan"] == [(ITEM,)] and len(cmd.calls["saved"]) == 1
    assert "acme/shop ^0.9 -> >=0.10 <1.0" in r.output and "Read its changelog." in r.output


def test_a_bare_name_prints_the_branches_and_saves_no_plan(cmd):
    r = cmd("--raise", SHOP)
    assert r.exit_code == 0 and cmd.calls["saved"] == []
    assert f'contao update --raise "{SHOP}:^0.10"' in r.output and "may break" in r.output


@pytest.mark.parametrize("args", [
    ("--to", "6.0"), ("--scope", "contao"), ("--package", "a/b"), ("--allow-minor", "a/b"), ("--with-dependencies",),
    ("--save",), ("--plan", "0123456789ab"), ("--yes",), ("--ignore-html5",), ("--with", "a/b")])
def test_raise_stands_alone(cmd, args):
    r = cmd("--raise", ITEM, *args)
    assert r.exit_code == 2 and cmd.calls["plan"] == []


@pytest.mark.parametrize("args,level", [((), "extended"), (("--backup-level", "basic"), "basic")])
def test_the_backup_of_a_raise_is_extended_unless_the_call_says_otherwise(cmd, args, level):
    plan = raise_plan()
    r = cmd("--plan", plan["id"], "--yes", *args, "--json", plan=plan)
    assert r.exit_code == 0, r.output
    assert cmd.calls["run"][0]["backup_level"] == level


def test_cached_schemas_of_changed_tables_are_read_again(cmd):
    plan = raise_plan()
    result = json.loads(cmd("--plan", plan["id"], "--yes", "--json", plan=plan).output)
    assert cmd.calls["synced"] == ["tl_shop"] == result["schemaSynced"]
    assert "ext list" in result["nextSteps"][0]["command"]


def test_update_names_the_newer_branches_it_does_not_take():
    versions = {SHOP: "0.9.26", "symfony/asset": "v7.4.1", "acme/lib": "1.0.0"}
    found = contao_update._newer_branches(versions, list(versions), {
        SHOP: ["0.10.1", "0.10.0", "0.9.26"], "symfony/asset": ["v8.0.0"], "acme/lib": None}.get)
    assert found == [{"package": SHOP, "installed": "0.9.26", "branches": ["0.10"], "command": f"contao update --raise {SHOP}"}]


@pytest.mark.parametrize("report", [{"unreadable": True}, {"backup": "backup__2.sql.gz"}])
def test_a_migration_that_cannot_be_judged_counts_as_migrated(monkeypatch, report):
    site = RaiseSite(monkeypatch)
    monkeypatch.setattr(update_run, "run_migrations", lambda b, tables=False: {"migrations": 0, "schemaChanges": 0, **report})
    assert "backup restore" in " ".join(run(site)["wayBack"]["together"])


@pytest.mark.parametrize("change", [{"to": "0.10.9"}, {"from": "0.9.1"}, {"constraintTo": "^0.10"}, {"package": "acme/other"}])
def test_a_plan_whose_summary_was_edited_is_refused(change):
    plan = raise_plan()
    assert "edited" in update_run.check_plan({**plan, "raised": [{**RAISED[0], **change}]}, "site")
