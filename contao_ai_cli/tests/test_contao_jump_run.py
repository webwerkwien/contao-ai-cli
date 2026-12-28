"""Carrying out a `contao update --to` plan (core/update_run.py, cli/cli_contao.py, v1.25.0)."""
import json

import pytest
from click.testing import CliRunner

from contao_ai_cli.cli import cli_contao
from contao_ai_cli.contao_cli import cli
from contao_ai_cli.core import contao_jump, contao_update, dca_schema, update_run
from contao_ai_cli.tests.test_contao_update_run import Site, make_plan
from contao_ai_cli.utils.contao_backend import ContaoBackendError

CORE = "contao/core-bundle"
LIST = ["contao/manager-bundle:6.0.*", "contao/news-bundle:^6.0", "contao/conflicts:@dev"]


def changes(old="5.7.20", new="6.0.10"):
    return [{"package": CORE, "action": "upgrade", "from": old, "to": new},
            {"package": "acme/old", "action": "remove", "from": "1.0.0", "to": None}]


def jump_plan(old="5.7.20", new="6.0.10", **over):
    return make_plan(**{"kind": "jump", "from": old, "to": new[:3], "target": new, "changes": changes(old, new), "list": LIST,
                        "requireFlags": list(contao_jump.FLAGS), "fixes": [], "require": [], **over})


class JumpSite(Site):
    def __init__(self, monkeypatch, old="5.7.20", new="6.0.10", **fail):
        super().__init__(monkeypatch, **fail)
        self.new = new
        self.before = {**self.lock, CORE: old, "acme/old": "1.0.0"}
        self.lock = dict(self.before)
        self.dry = f"  - Upgrading {CORE} ({old} => {new})\n  - Removing acme/old (1.0.0)\n"
        self.pending = {"migrations": [], "schema": []}
        now = dict(i.split(":", 1) for i in LIST)
        self.json_diff = {"other": [], "require": {k: now[k] for k in list(now)[:2]}, "now": now}
        self.dry_commands = []
        self.tables = ["tl_page tl_log", "tl_page tl_log tl_job prepare_for_output_encoding"]

    def situation(self, backend):
        return {**super().situation(backend), "pendingMigrations": self.pending}

    def migrate(self, backend, tables=False):
        assert tables
        return {**super().migrate(backend), "tables": {"created": ["tl_job", "tl_log"], "changed": ["tl_page"]}}

    def run_raw(self, command, **kwargs):
        out, rc = "", 0
        if " require " in command and "--dry-run" in command:
            self.dry_commands.append(command)
            out = self.dry
        elif " require " in command:
            assert "--no-install" in command and all(i in command for i in LIST)
            self.writes.append("composer require --no-install")
            self.lock[CORE] = self.new
            del self.lock["acme/old"]
        elif "information_schema.TABLES" in command:
            out = " t \n" + "\n".join(f" @@{t} " for t in self.tables.pop(0).split())
        elif " config allow-plugins " in command:
            out = "{}"
        elif 'json_encode(["other"' in command:
            out = json.dumps(self.json_diff)
        elif " -r " in command and "composer.lock" in command:
            out = json.dumps({"packages": [{"name": n, "version": v, "type": "library"} for n, v in self.lock.items()]})
        elif command.startswith("cp ") and not self.fail.get("restore"):
            self.writes.append("restore lock")
            self.lock = dict(self.before)
        else:
            return super().run_raw(command, **kwargs)
        return {"returncode": rc, "stdout": out, "stderr": ""}

    def run(self, command, **kwargs):
        if command.startswith("contao:filesync"):
            self.writes.append("filesync")
            n = self.writes.count("filesync")
            if self.fail.get("filesync") == n:
                raise ContaoBackendError("filesync failed")
            return {"stdout": "", "returncode": 0}
        if command == "contao:maintenance-mode enable" and self.fail.get("maintenance_again") \
                and "maintenance off" in self.writes:
            raise ContaoBackendError("no connection")
        return super().run(command, **kwargs)


def run(site, plan=None, **kwargs):
    return update_run.execute(site.backend, plan or jump_plan(), session="site", backup_dir="../private/backups",
                              check_urls=["https://example.com/"], **kwargs)


def test_a_jump_to_6_in_order(monkeypatch):
    site = JumpSite(monkeypatch)
    report = run(site)
    assert report["status"] == "ok", report["message"]
    assert site.writes == ["filesync", "backup", "composer require --no-install", "maintenance on", "composer install",
                           "migrate", "filesync", "cache", "maintenance off"]
    assert "--update-with-all-dependencies --minimal-changes" in site.dry_commands[0]
    assert (report["from"], report["to"]) == ("5.7.20", "6.0.10") and not site.locked


def test_no_file_sync_within_5(monkeypatch):
    site = JumpSite(monkeypatch, "5.3.57", "5.7.20")
    assert run(site, jump_plan("5.3.57", "5.7.20"))["status"] == "ok" and "filesync" not in site.writes


def test_migrations_opened_since_the_plan_stop_the_run(monkeypatch):
    site = JumpSite(monkeypatch)
    site.pending = {"migrations": ["Version60"], "schema": []}
    report = run(site)
    assert report["stage"] == "recheck" and "Version60" in report["message"] and site.writes == []


def test_a_failed_first_file_sync_changes_nothing_else(monkeypatch):
    site = JumpSite(monkeypatch, filesync=1)
    report = run(site)
    assert report["stage"] == "filesync" and site.writes == ["filesync"] and not site.maintenance and not site.locked


def test_a_failed_second_file_sync_keeps_the_maintenance_mode(monkeypatch):
    site = JumpSite(monkeypatch, filesync=2)
    report = run(site)
    assert report["stage"] == "filesync" and site.maintenance and report["wayBack"]["together"]


@pytest.mark.parametrize("diff", [
    {"other": ["scripts"]}, {"require": {"contao/manager-bundle": "6.0.*", "acme/x": "^2.0"}},
    {"now": {"contao/manager-bundle": "5.7.*", "contao/news-bundle": "^6.0", "contao/conflicts": "@dev"}}])
def test_only_the_planned_constraints_may_change(monkeypatch, diff):
    site = JumpSite(monkeypatch)
    site.json_diff.update(diff)
    report = run(site)
    assert report["stage"] == "resolve" and report["differences"] and site.writes[-1] == "restore lock"
    assert "composer install" not in site.writes and site.lock == site.before


BAD = {"url": "https://example.com/", "checked": True, "status": 500, "title": ""}


def test_a_worse_page_brings_the_maintenance_mode_back(monkeypatch):
    site = JumpSite(monkeypatch)
    site.pages = [site.pages[0], [BAD]]
    report = run(site)
    assert report["status"] == "error" and report["stage"] == "pages" and site.maintenance
    assert report["maintenance"]["after"] is True and "maintenance disable" in report["message"]
    assert site.writes[-2:] == ["maintenance off", "maintenance on"]


def test_a_failed_switch_back_to_maintenance_is_said(monkeypatch):
    site = JumpSite(monkeypatch, maintenance_again=True)
    site.pages = [site.pages[0], [BAD]]
    report = run(site)
    assert report["status"] == "error" and "could not be switched on" in report["message"] and not site.locked


def test_the_maintenance_mode_stays_out_when_deselected(monkeypatch):
    site = JumpSite(monkeypatch)
    site.pages = [site.pages[0], [BAD]]
    report = run(site, maintenance=False)
    assert report["stage"] == "pages" and not site.maintenance and "maintenance on" not in site.writes


BACKUP = {"dir": "/bak/1", "database": "b__1.sql.gz"}


def test_code_and_database_go_back_together(monkeypatch):
    back = run(JumpSite(monkeypatch))["wayBack"]
    steps = back["together"]
    order = [next(i for i, s in enumerate(steps) if part in s) for part in
             ("maintenance enable", "composer.lock", "composer install",
              "DROP TABLE IF EXISTS prepare_for_output_encoding, tl_job'", "backup restore", "contao migrate", "cache clear", "maintenance disable")]
    assert order == sorted(order) and "code" not in back and "together" in back["note"]


def test_before_the_migration_the_code_alone_goes_back(monkeypatch):
    back = run(JumpSite(monkeypatch, install=True))["wayBack"]
    assert "composer install" in " ".join(back["together"]) and "backup restore" not in " ".join(back["together"])
    assert "warning" not in back


def test_unknown_new_tables_are_said_to_be_unknown():
    back = update_run.way_back("site", BACKUP, "composer", jump_plan(), "php", True, None)
    assert "DROP TABLE" not in " ".join(back["together"]) and "not known" in back["note"]
    assert any("backup restore" in s for s in back["together"])


@pytest.mark.parametrize("tables", [["", "tl_page tl_job"], ["tl_page", ""]])
def test_unreadable_tables_are_never_dropped_on_a_guess(monkeypatch, tables):
    site = JumpSite(monkeypatch)
    site.tables = tables
    back = run(site)["wayBack"]
    assert "DROP TABLE" not in " ".join(back["together"]) and "not known" in back["note"]


def test_a_broken_connection_keeps_the_way_back(monkeypatch):
    report = run(JumpSite(monkeypatch, connection="install"))
    assert report["lockKept"] and "composer install" in " ".join(report["wayBack"]["together"])


def test_plans_of_a_jump_belong_to_contao_update():
    assert update_run.check_plan(jump_plan(), "site") is None
    assert "contao update" in update_run.check_plan(jump_plan(), "site", "require")
    plan = jump_plan()
    assert "edited" in update_run.check_plan({**plan, "list": [*plan["list"], "acme/x:^1.0"]}, "site")


def test_the_preview_names_the_steps_of_a_jump():
    steps = " | ".join(update_run.preview(jump_plan(), {"backupLevel": "extended", "backupDir": "/b",
                                                        "maintenance": True})["steps"])
    assert "filesync" in steps and "composer require" in steps and "on again" in steps


# --- the command ---------------------------------------------------------------------------


@pytest.fixture
def cmd(monkeypatch, tmp_path):
    session = tmp_path / "site.json"
    session.write_text(json.dumps({"host": "example.com", "update": {
        "scope": ["contao"], "backupDir": "/bak", "backupLevel": "basic"}}))
    calls = {"plan": [], "run": [], "synced": []}
    monkeypatch.setattr(cli_contao, "_get_backend", lambda s: object())
    monkeypatch.setattr(cli_contao.site_check, "default_urls", lambda b: [])
    monkeypatch.setattr(cli_contao.manager_mod, "manager_state", lambda b: {})
    monkeypatch.setattr(contao_update, "save_plan", lambda plan, s: "plan.json")
    monkeypatch.setattr(dca_schema, "cached_tables", lambda path: ["tl_content", "tl_page"])

    def sync(b, table, path):
        calls["synced"].append(table)
        if table == "tl_page":
            raise ContaoBackendError("no")
    monkeypatch.setattr(dca_schema, "sync_table", sync)

    def build(b, to, with_=(), ignore_html5=False):
        calls["plan"].append((to, with_, ignore_html5))
        return {**jump_plan(), "notes": ["Test copy first."], "remaining": [], "blocked": [], "via": "composer",
                "require": [{"package": "contao/news-bundle", "from": "^5.7", "to": "^6.0"}],
                "followUp": {"upgradeNotes": "https://example.com/UPGRADE.md", "html5": [], "twig": [], "phpFiles": 2}}
    monkeypatch.setattr(contao_jump, "build_plan", build)

    def execute(b, plan, **kwargs):
        calls["run"].append(kwargs)
        return {"status": "ok", "changes": plan["changes"]}
    monkeypatch.setattr(update_run, "execute", execute)

    def invoke(*args, plan=None):
        monkeypatch.setattr(contao_update, "load_plan", lambda i: plan)
        return CliRunner().invoke(cli, ["--session", str(session), "contao", "update", *args])
    invoke.calls = calls
    return invoke


def test_to_plans_a_jump_whatever_scope_is_saved(cmd):
    r = cmd("--to", "6.0", "--with", "acme/x:^2.0", "--ignore-html5")
    assert r.exit_code == 0, r.output
    assert cmd.calls["plan"] == [("6.0", ("acme/x:^2.0",), True)]
    assert "contao/news-bundle ^5.7 -> ^6.0" in r.output and "UPGRADE.md" in r.output and "Test copy first." in r.output


@pytest.mark.parametrize("args", [
    ("--to", "6.0", "--scope", "contao"), ("--to", "6.0", "--package", "a/b"), ("--to", "6.0", "--allow-minor", "a/b"),
    ("--to", "6.0", "--with-dependencies"), ("--to", "6.0", "--save"), ("--to", "6.0", "--plan", "0123456789ab"),
    ("--with", "a/b:^1.0"), ("--ignore-html5",), ("--to", "6.0", "--yes")])
def test_to_stands_alone(cmd, args):
    r = cmd(*args)
    assert r.exit_code == 2 and cmd.calls["plan"] == [] and "--to" in r.output


@pytest.mark.parametrize("args,level", [((), "extended"), (("--backup-level", "basic"), "basic")])
def test_the_backup_of_a_jump_is_extended_unless_the_call_says_otherwise(cmd, args, level):
    plan = jump_plan()
    r = cmd("--plan", plan["id"], "--yes", *args, "--json", plan=plan)
    assert r.exit_code == 0, r.output
    assert cmd.calls["run"][0]["backup_level"] == level


def test_every_cached_schema_is_read_again_after_a_jump(cmd):
    plan = jump_plan()
    result = json.loads(cmd("--plan", plan["id"], "--yes", "--json", plan=plan).output)
    assert cmd.calls["synced"] == ["tl_content", "tl_page"] and result["schemaSynced"] == ["tl_content"]
    assert "schema sync tl_page" in result["nextSteps"][0]["command"]


def test_a_refused_jump_shows_blockers_and_fails(cmd, monkeypatch):
    monkeypatch.setattr(contao_jump, "build_plan", lambda *a, **k: {
        "status": "error", "code": 1, "kind": "jump", "executable": False, "message": "Installed packages exclude Contao 6.0.10.",
        "blocked": [{"package": "acme/x", "message": "acme/x 1.0.0 requires contao/core-bundle ^5.3."}],
        "followUp": {"upgradeNotes": "https://example.com/UPGRADE.md", "html5": ["templates/a.html5"], "twig": [], "phpFiles": 0}})
    r = cmd("--to", "6.0")
    assert r.exit_code == 1 and "blocked acme/x" in r.output and "templates/a.html5" in r.output
