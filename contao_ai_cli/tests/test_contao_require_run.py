"""Carrying out a `contao require` plan (core/update_run.py, cli/cli_contao.py, v1.24.0)."""
import json

import pytest
from click.testing import CliRunner

from contao_ai_cli.cli import cli_contao
from contao_ai_cli.contao_cli import cli
from contao_ai_cli.core import bundles, contao_require, contao_update, dca_schema, update_run
from contao_ai_cli.tests.test_contao_update_run import BEFORE, Site, make_plan
from contao_ai_cli.utils.contao_backend import ContaoBackendError

NEW = {"acme/gallery": "3.4.4", "acme/helper": "5.4.2"}
CHANGES = [{"package": p, "action": "install", "from": None, "to": v} for p, v in NEW.items()]
DRY = "".join(f"  - Installing {p} ({v})\n" for p, v in NEW.items())


def require_plan(**over):
    return make_plan(**{"kind": "require", "package": "acme/gallery", "constraint": "^3.4", "changes": CHANGES,
                        "list": ["acme/gallery:^3.4"], "requireFlags": [], "fixes": [], **over})


class RequireSite(Site):
    def __init__(self, monkeypatch, **fail):
        super().__init__(monkeypatch, **fail)
        self.dry = DRY
        self.types = {}
        self.json_diff = {"other": [], "require": {"acme/gallery": "^3.4"}}
        self.commands = [["contao:migrate"], ["contao:migrate", "contao:gallery:sync"]]
        monkeypatch.setattr(update_run, "console_commands", lambda b, lock: set(self.commands.pop(0)))

    def migrate(self, backend, tables=False):
        assert tables, "an installation reports the tables it touched"
        return {**super().migrate(backend), "tables": {"created": ["tl_gallery"], "changed": ["tl_page", "tl_user"]}}

    def run_raw(self, command, **kwargs):
        out, rc = "", 0
        if " require " in command and "--dry-run" in command:
            out = self.dry
        elif " require " in command:
            assert "--no-install" in command
            self.writes.append("composer require --no-install")
            if self.fail.get("resolve"):
                rc, out = 2, "Problem 1"
            else:
                self.lock.update(NEW)
        elif " config allow-plugins " in command:
            out = "{}"
        elif 'json_encode(["other"' in command:
            out = json.dumps(self.json_diff)
        elif " -r " in command and "composer.lock" in command:
            out = json.dumps({"packages": [{"name": n, "version": v, "type": self.types.get(n, "library")}
                                           for n, v in self.lock.items()]})
        else:
            return super().run_raw(command, **kwargs)
        return {"returncode": rc, "stdout": out, "stderr": ""}


def run(site, plan=None):
    return update_run.execute(site.backend, plan or require_plan(), session="site", backup_dir="../private/backups",
                              check_urls=["https://example.com/"])


def test_the_whole_run_in_order(monkeypatch):
    site = RequireSite(monkeypatch)
    report = run(site)
    assert report["status"] == "ok", report["message"]
    assert site.writes == ["backup", "composer require --no-install", "maintenance on", "composer install", "migrate",
                           "cache", "maintenance off"]
    assert report["package"] == "acme/gallery" and report["message"].startswith("acme/gallery installed.")
    assert report["newCommands"] == ["contao:gallery:sync"] and not site.locked
    assert "tables and columns" in report["wayBack"]["note"]


def test_anything_else_than_the_plan_stops_before_a_write(monkeypatch):
    site = RequireSite(monkeypatch)
    site.dry = DRY.replace("3.4.4", "3.4.5")
    report = run(site)
    assert report["stage"] == "recheck" and site.writes == []


@pytest.mark.parametrize("change", [
    {"json_diff": {"other": ["config"], "require": {"acme/gallery": "^3.4"}}},
    {"json_diff": {"other": [], "require": {"acme/gallery": "^3.4", "acme/lib": "*"}}},
    {"types": {"acme/helper": "composer-plugin"}}])
def test_unplanned_changes_are_put_back_before_the_maintenance_mode(monkeypatch, change):
    site = RequireSite(monkeypatch)
    for key, value in change.items():
        setattr(site, key, value)
    report = run(site)
    assert report["stage"] == "resolve" and report["differences"]
    assert site.writes == ["backup", "composer require --no-install", "restore lock"]
    assert site.lock == BEFORE and not site.locked


def test_failed_require_is_named(monkeypatch):
    report = run(RequireSite(monkeypatch, resolve=True))
    assert report["stage"] == "resolve" and report["message"].startswith("composer require failed")


def test_flags_of_the_plan_are_used_in_both_calls(monkeypatch):
    site = RequireSite(monkeypatch)
    run(site, require_plan(requireFlags=["--update-with-dependencies"]))
    calls = [c.args[0] for c in site.backend.run_raw.call_args_list if " require " in c.args[0]]
    assert len(calls) == 2 and all("--update-with-dependencies" in c for c in calls)


def test_plans_belong_to_their_command():
    assert "contao require acme/gallery" in update_run.check_plan(require_plan(), "site")
    assert "contao update" in update_run.check_plan(make_plan(), "site", "require")
    assert update_run.check_plan(require_plan(), "site", "require") is None


@pytest.mark.parametrize("change", [{"list": ["acme/other:^1.0"]}, {"requireFlags": ["; id"]}, {"changes": []},
                                    {"constraint": "^9"}, {"package": "acme/other"}])
def test_an_edited_plan_is_refused(change):
    assert "does not match its id" in update_run.check_plan({**require_plan(), **change}, "site", "require")


def test_an_edited_update_plan_is_refused():
    assert "does not match its id" in update_run.check_plan({**make_plan(), "withDependencies": True}, "site")


def test_a_failed_install_keeps_the_way_back(monkeypatch):
    site = RequireSite(monkeypatch, install=True)
    report = run(site)
    assert report["stage"] == "install" and report["status"] == "error"
    assert "composer.json" in report["wayBack"]["code"][0]


def test_console_commands_are_not_asked_without_the_core_bundle():
    class Backend:
        def run(self, *a, **k):
            raise AssertionError("must not be called")
    assert update_run.console_commands(Backend(), {"packages": [{"name": "acme/x", "version": "1"}]}) is None


def test_tables_from_the_schema_statements():
    event = {"type": "schema-result", "isSuccessful": True}
    events = [{**event, "command": "CREATE TABLE IF NOT EXISTS `tl_gallery` (id INT)"}, {**event, "command": "ALTER TABLE tl_page ADD x INT"},
              {**event, "command": "ALTER TABLE tl_gallery ADD y INT"},
              {**event, "isSuccessful": False, "command": "ALTER TABLE tl_user ADD x INT"}]
    assert bundles._touched_tables(events) == {"created": ["tl_gallery"], "changed": ["tl_page"]}


# --- the command ---------------------------------------------------------------------------


@pytest.fixture
def cmd(monkeypatch, tmp_path):
    monkeypatch.setattr(cli_contao, "_get_backend", lambda s: object())
    monkeypatch.setattr(cli_contao.site_check, "default_urls", lambda b: [])
    session = tmp_path / "site.json"
    session.write_text(json.dumps({"host": "example.com", "update": {"backupDir": "/bak", "backupLevel": "basic"}}))
    calls = []

    def execute(b, plan, **kwargs):
        calls.append(kwargs)
        return {"status": "ok", "package": plan["package"], "newCommands": ["contao:x"],
                "migrate": {"tables": {"created": [], "changed": ["tl_page", "tl_user"]}}}
    monkeypatch.setattr(update_run, "execute", execute)

    def invoke(*args, plan=None):
        monkeypatch.setattr(contao_update, "load_plan", lambda i: plan)
        r = CliRunner().invoke(cli, ["--session", str(session), "contao", "require", *args, "--json"])
        return r, (json.loads(r.output) if r.output.startswith("{") else None)
    invoke.calls = calls
    return invoke


def test_yes_without_a_plan_is_refused(cmd):
    r, _ = cmd("acme/gallery", "--yes")
    assert r.exit_code == 2 and cmd.calls == []


@pytest.mark.parametrize("spec", ["acme/galery", "acme/gallery:^2.0", "nonsense"])
def test_the_name_must_match_the_plan(cmd, spec):
    r, out = cmd(spec, "--plan", "0123456789ab", "--yes", plan=require_plan())
    assert r.exit_code == 1 and out["status"] == "error" and cmd.calls == []


def test_without_yes_only_a_preview(cmd):
    r, out = cmd("acme/gallery", "--plan", "0123456789ab", plan=require_plan())
    assert out["dryRun"] is True and "composer require --no-install" in " ".join(out["steps"]) and cmd.calls == []


def test_extended_backup_unless_the_call_says_otherwise(cmd, monkeypatch):
    monkeypatch.setattr(dca_schema, "load_schema", lambda t, s: {} if t == "tl_page" else None)
    monkeypatch.setattr(dca_schema, "sync_table", lambda b, t, s: {})
    _, out = cmd("acme/gallery", "--plan", "0123456789ab", "--yes", plan=require_plan())
    assert cmd.calls[0]["backup_level"] == "extended" and cmd.calls[0]["backup_dir"] == "/bak"
    assert out["schemaSynced"] == ["tl_page"] and "ext list" in out["nextSteps"][0]["command"]
    cmd("acme/gallery", "--plan", "0123456789ab", "--yes", "--backup-level", "basic", plan=require_plan())
    assert cmd.calls[1]["backup_level"] == "basic"


def test_a_failed_schema_sync_is_a_step_not_an_error(cmd, monkeypatch):
    monkeypatch.setattr(dca_schema, "load_schema", lambda t, s: {})

    def fail(*a):
        raise ContaoBackendError("no DCA")
    monkeypatch.setattr(dca_schema, "sync_table", fail)
    r, out = cmd("acme/gallery", "--plan", "0123456789ab", "--yes", plan=require_plan())
    assert r.exit_code == 0 and out["status"] == "ok"
    assert [s["command"].rsplit(" ", 1)[1] for s in out["nextSteps"][:2]] == ["tl_page", "tl_user"]


def test_an_error_plan_is_not_saved(cmd, monkeypatch):
    monkeypatch.setattr(contao_require, "build_plan", lambda b, s: {"status": "error", "executable": False, "message": "no"})
    monkeypatch.setattr(contao_update, "save_plan", lambda *a: pytest.fail("saved"))
    r, out = cmd("acme/gallery")
    assert r.exit_code == 1 and out["message"] == "no"
