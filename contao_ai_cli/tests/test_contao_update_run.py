"""Carrying out a `contao update` plan (core/update_run.py, v1.22.0).

A simulated site keeps composer.lock, the maintenance mode and the lock directory, so
every failure point can be checked for what it leaves behind.
"""
import datetime
import json
import re
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner

from contao_ai_cli.core import contao_update, site_check, update_backup, update_run
from contao_ai_cli.utils.contao_backend import ContaoBackendError

BEFORE = {"symfony/http-kernel": "v7.4.26", "twig/twig": "v3.30.0"}
CHANGES = [{"package": "symfony/http-kernel", "action": "upgrade", "from": "v7.4.26", "to": "v7.4.27"}]
DRY = "  - Upgrading symfony/http-kernel (v7.4.26 => v7.4.27)\n"


def make_plan(**over):
    plan = {"session": "site", "executable": True, "lockHash": "h1",
            "list": ["symfony/http-kernel:7.4.*"], "withDependencies": False, "changes": CHANGES,
            "fixes": [{"package": "symfony/http-kernel", "id": "PKSA-1"}],
            "created": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    plan = {**plan, **over}
    return plan if "id" in over else {**plan, "id": contao_update.id_of(plan)}


class Site:
    """The server side as far as update_run sees it."""

    def __init__(self, monkeypatch, **fail):
        self.lock = dict(BEFORE)
        self.lock_hash = "h1"
        self.maintenance = False
        self.locked = False
        self.lock_info = ""
        self.task_running = False
        self.owner = None
        self.released = []
        self.fail = fail
        self.writes = []  # every command that changes something
        self.backend = MagicMock(php_path="php", contao_root="/srv/site")
        self.backend.run_raw.side_effect = self.run_raw
        self.backend.run.side_effect = self.run
        self.dry = DRY
        self.findings_after = {}
        self.pages = [[{"url": "https://example.com/", "checked": True, "status": 200, "title": "Home"}]]
        mp = monkeypatch
        mp.setattr(contao_update, "read_situation", self.situation)
        mp.setattr(contao_update, "_dry_run", lambda backend, composer, items, w: self.dry)
        mp.setattr(update_backup, "check_location", lambda b, d, level="basic": {
            "ok": not fail.get("location"), "problems": ["not writable"]})
        mp.setattr(update_backup, "create", self.create_backup)
        mp.setattr(site_check, "snapshot", self.snapshot)
        mp.setattr(site_check, "log_state", lambda b: {"files": {}, "errors": []})
        mp.setattr(update_run, "run_migrations", self.migrate)

    # -- helpers the module calls ------------------------------------------------------------
    def situation(self, backend):
        return {"composer": "composer", "via": "composer", "lockHash": self.lock_hash,
                "lock": {"packages": [{"name": n, "version": v} for n, v in self.lock.items()]},
                "findings": {} if self.lock["symfony/http-kernel"] == "v7.4.27" else
                {"symfony/http-kernel": [{"id": "PKSA-1", "affected": "<7.4.27"}]},
                "pendingMigrations": {"migrations": [], "schema": []}, "php": "8.4", "composerVersion": "2.9"}

    def create_backup(self, backend, directory, level):
        if self.fail.get("connection") == "backup":
            raise ContaoBackendError("SSH command timed out after 900s")
        if self.fail.get("backup"):
            return {"status": "error", "message": "disk full"}
        self.writes.append("backup")
        return {"status": "ok", "dir": "/srv/bak/contao-ai-1", "database": "backup__1.sql.gz"}

    def snapshot(self, urls, backend=None):
        return self.pages.pop(0) if len(self.pages) > 1 else self.pages[0]

    def migrate(self, backend):
        self.writes.append("migrate")
        return {"error": "boom"} if self.fail.get("migrate") else {"migrations": 0}

    # -- the shell -----------------------------------------------------------------------------
    def run_raw(self, command, **kwargs):
        out, rc = "", 0
        if command.startswith("cp ") and self.fail.get("restore"):
            self.writes.append("restore failed")
            return {"returncode": 1, "stdout": "", "stderr": "cp: no such file"}
        if command.startswith("if mkdir var/contao-ai-update.lock"):
            if self.locked:
                out = "HELD\n" + self.lock_info
            else:
                self.owner = re.search(r"echo ACQUIRED-([0-9a-f]+)", command).group(1)
                self.locked, self.lock_info, out = True, "0123456789ab 2026-12-18T10:00:00Z\nstart", f"ACQUIRED-{self.owner}"
        elif "contao-ai-update.lock/step" in command and command.startswith("[ -d"):
            pass
        elif "rmdir var/contao-ai-update.lock" in command:
            m = re.search(r'= ([0-9a-f]+) \]', command)
            if m is None or m.group(1) == self.owner:
                self.locked = False
                self.released.append(m.group(1) if m else "forced")
        elif "contao-manager/task.json" in command:
            out = "RUNNING" if self.task_running else ""
        elif " update " in command and "--no-install" in command:
            self.writes.append("composer update --no-install")
            if self.fail.get("resolve"):
                rc, out = 2, "Problem 1"
            else:
                self.lock["symfony/http-kernel"] = self.fail.get("resolve_to", "v7.4.27")
        elif command.startswith("composer install"):
            self.writes.append("composer install")
            rc = 1 if self.fail.get("install") else 0
        elif command.startswith("cp "):
            self.writes.append("restore lock")
            self.lock = dict(BEFORE)
        elif " -r " in command and "composer.lock" in command:
            out = json.dumps({"packages": [{"name": n, "version": v} for n, v in self.lock.items()]})
        else:
            raise AssertionError(f"unexpected command: {command}")
        if self.fail.get("connection") == "install" and command.startswith("composer install"):
            raise ContaoBackendError("SSH command timed out after 900s")
        return {"returncode": rc, "stdout": out, "stderr": ""}

    def run(self, command, **kwargs):
        if command == "contao:maintenance-mode --format=json":
            if self.fail.get("maintenance_unknown"):
                raise ContaoBackendError("timed out")
            return {"stdout": json.dumps({"enabled": self.maintenance}), "returncode": 0}
        if command == "contao:maintenance-mode enable":
            self.writes.append("maintenance on")
            self.maintenance = True
        elif command == "contao:maintenance-mode disable":
            self.writes.append("maintenance off")
            self.maintenance = False
        elif command.startswith("cache:clear"):
            self.writes.append("cache")
            if self.fail.get("cache"):
                raise ContaoBackendError("cache clear failed")
        else:
            raise AssertionError(f"unexpected console command: {command}")
        return {"stdout": "", "returncode": 0}


def run(site, plan=None, **kwargs):
    kwargs.setdefault("backup_dir", "../private/backups")
    kwargs.setdefault("check_urls", ["https://example.com/"])
    return update_run.execute(site.backend, plan or make_plan(), session="site", **kwargs)


class TestSuccess:
    def test_the_whole_run_in_order(self, monkeypatch):
        site = Site(monkeypatch)
        report = run(site)
        assert report["status"] == "ok", report["message"]
        assert site.writes == ["backup", "composer update --no-install", "maintenance on", "composer install",
                               "migrate", "cache", "maintenance off"]
        assert report["maintenance"] == {"before": False, "after": False, "turnedOn": True}
        assert [f["id"] for f in report["fixes"]] == ["PKSA-1"] and report["remaining"] == []
        assert report["lockCheck"] == [] and not site.locked
        assert "backup restore backup__1.sql.gz" in " ".join(report["wayBack"]["database"])

    def test_maintenance_that_was_on_stays_on_and_is_not_toggled(self, monkeypatch):
        site = Site(monkeypatch)
        site.maintenance = True
        report = run(site)
        assert "maintenance on" not in site.writes and "maintenance off" not in site.writes
        assert report["maintenance"] == {"before": True, "after": True, "turnedOn": False}

    def test_no_maintenance_deselected(self, monkeypatch):
        site = Site(monkeypatch)
        run(site, maintenance=False)
        assert "maintenance on" not in site.writes

    def test_a_page_that_got_worse_is_a_warning(self, monkeypatch):
        site = Site(monkeypatch)
        site.pages = [[{"url": "https://example.com/", "checked": True, "status": 200, "title": "Home"}],
                      [{"url": "https://example.com/", "checked": True, "status": 500, "title": "Error"}]]
        report = run(site)
        assert report["status"] == "warning"
        assert report["siteCheck"]["worse"][0]["after"] == 500


class TestNothingChangedWhenTheSituationDiffers:
    def test_a_changed_lock_file(self, monkeypatch):
        site = Site(monkeypatch)
        site.lock_hash = "h2"
        report = run(site)
        assert report["stage"] == "recheck" and site.writes == [] and not site.locked

    def test_a_different_dry_run(self, monkeypatch):
        site = Site(monkeypatch)
        site.dry = "  - Upgrading symfony/http-kernel (v7.4.26 => v7.4.28)\n"
        report = run(site)
        assert report["stage"] == "recheck" and site.writes == []
        assert report["now"][0]["to"] == "v7.4.28"


class TestLock:
    def test_a_second_run_does_not_start(self, monkeypatch):
        site = Site(monkeypatch)
        site.locked, site.lock_info = True, "fedcba987654 2026-12-18T09:00:00Z\ninstall"
        report = run(site)
        assert report["stage"] == "lock" and site.writes == []
        assert report["running"] == {"acquired": False, "planId": "fedcba987654",
                                     "started": "2026-12-18T09:00:00Z", "step": "install"}
        assert site.locked  # someone else's lock is not ours to remove
        assert report["maintenance"]["after"] is False and "maintenance mode is off" in report["message"]

    def test_a_running_manager_task(self, monkeypatch):
        site = Site(monkeypatch)
        site.task_running = True
        assert run(site)["stage"] == "lock" and site.writes == []

    def test_a_cut_connection_after_composer_started_keeps_the_lock(self, monkeypatch):
        site = Site(monkeypatch, connection="install")
        report = run(site)
        assert report["stage"] == "install" and report["lockKept"] is True and site.locked
        assert "release-lock" in report["message"]


class TestFailurePoints:
    def test_backup_folder_unusable(self, monkeypatch):
        site = Site(monkeypatch, location=True)
        report = run(site)
        assert report["stage"] == "backup" and site.writes == [] and not site.locked

    def test_backup_fails(self, monkeypatch):
        site = Site(monkeypatch, backup=True)
        report = run(site)
        assert report["stage"] == "backup" and site.writes == []
        assert "nothing was changed" in report["message"]

    def test_composer_resolves_differently_lock_is_put_back(self, monkeypatch):
        site = Site(monkeypatch, resolve_to="v7.4.28")
        report = run(site)
        assert report["stage"] == "resolve"
        assert site.writes == ["backup", "composer update --no-install", "restore lock"]
        assert site.lock == BEFORE and site.maintenance is False
        assert "put back" in report["message"]

    def test_composer_update_fails(self, monkeypatch):
        site = Site(monkeypatch, resolve=True)
        report = run(site)
        assert report["stage"] == "resolve" and site.lock == BEFORE and "maintenance on" not in site.writes

    def test_install_fails_maintenance_stays_on(self, monkeypatch):
        site = Site(monkeypatch, install=True)
        report = run(site)
        assert report["stage"] == "install" and site.maintenance is True
        assert report["maintenance"]["after"] is True
        assert "still ON" in report["message"] and "contao maintenance disable" in report["message"]
        assert report["wayBack"]["code"] and "loses everything" in report["wayBack"]["warning"]
        assert not site.locked  # a handled failure ends the run

    def test_migration_fails_maintenance_stays_on(self, monkeypatch):
        site = Site(monkeypatch, migrate=True)
        report = run(site)
        assert report["stage"] == "migrate" and site.maintenance is True and "still ON" in report["message"]

    def test_cache_fails_maintenance_stays_on(self, monkeypatch):
        site = Site(monkeypatch, cache=True)
        report = run(site)
        assert report["stage"] == "cache" and site.maintenance is True

    def test_install_fails_with_maintenance_deselected_says_it_is_off(self, monkeypatch):
        site = Site(monkeypatch, install=True)
        report = run(site, maintenance=False)
        assert site.maintenance is False and "is off" in report["message"]


class TestPlanChecks:
    def test_unknown_plan(self):
        assert "No such plan" in update_run.check_plan(None, "site")

    def test_other_session(self):
        assert "made for session" in update_run.check_plan(make_plan(session="other"), "site")

    def test_old_plan(self):
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=25)).isoformat()
        assert "older than 24 hours" in update_run.check_plan(make_plan(created=old), "site")

    def test_plan_without_changes(self):
        assert "nothing to carry out" in update_run.check_plan(make_plan(executable=False), "site")

    def test_fresh_plan_passes(self):
        assert update_run.check_plan(make_plan(), "site") is None


class TestCommand:
    """The CLI never writes without --yes, and never without a backup folder."""

    def _invoke(self, tmp_path, monkeypatch, args):
        from contao_ai_cli.cli.cli_contao import contao_group
        session = tmp_path / "site.json"
        session.write_text(json.dumps({"host": "h", "user": "u", "contao_root": "/r"}))
        plans = tmp_path / "plans"
        monkeypatch.setattr(contao_update, "PLANS_DIR", str(plans))
        contao_update.save_plan(make_plan(), "site", directory=str(plans))
        monkeypatch.setattr(contao_update, "load_plan", lambda pid: contao_update.json.load(
            open(plans / f"{pid}.json", encoding="utf-8")) if (plans / f"{pid}.json").exists() else None)
        backend = MagicMock(php_path="php")
        monkeypatch.setattr("contao_ai_cli.cli.cli_contao._get_backend", lambda path: backend)
        monkeypatch.setattr(site_check, "default_urls", lambda b: ["https://example.com/"])
        monkeypatch.setattr(update_backup, "suggest_location", lambda b: "../private/contao-ai-backups")
        executed = []
        monkeypatch.setattr(update_run, "execute", lambda *a, **k: executed.append(k) or {"status": "ok"})
        result = CliRunner().invoke(contao_group, ["update", *args], obj={"session": str(session)})
        return result, executed, backend

    def test_without_yes_only_a_preview(self, tmp_path, monkeypatch):
        result, executed, backend = self._invoke(tmp_path, monkeypatch,
                                                 ["--plan", make_plan()["id"], "--backup-dir", "x", "--json"])
        data = json.loads(result.output)
        assert data["dryRun"] is True and executed == []
        assert data["checkUrls"] == ["https://example.com/"]
        backend.run.assert_not_called()

    def test_without_backup_dir_nothing_starts_and_a_place_is_suggested(self, tmp_path, monkeypatch):
        result, executed, _ = self._invoke(tmp_path, monkeypatch, ["--plan", make_plan()["id"], "--yes", "--json"])
        data = json.loads(result.output)
        assert result.exit_code == 1 and executed == []
        assert data["suggestedBackupDir"] == "../private/contao-ai-backups"

    def test_with_yes_and_backup_dir_it_runs(self, tmp_path, monkeypatch):
        result, executed, _ = self._invoke(tmp_path, monkeypatch,
                                           ["--plan", make_plan()["id"], "--yes", "--backup-dir", "x", "--json"])
        assert executed and executed[0]["backup_dir"] == "x" and executed[0]["maintenance"] is True


class TestSettings:
    """Saved settings fill in what a call leaves out; they never start anything (task 11)."""

    def _session(self, tmp_path, extra=None):
        path = tmp_path / "site.json"
        path.write_text(json.dumps({"host": "h", "user": "u", "contao_root": "/r", "bridge_token": "secret",
                                    **(extra or {})}))
        return str(path)

    def test_save_merges_and_keeps_the_rest_of_the_session(self, tmp_path):
        path = self._session(tmp_path, {"update": {"backupDir": "old", "backupLevel": "full"}})
        saved = contao_update.save_settings(path, {"backupDir": "../private/b", "scope": None, "checkUrls": None})
        assert saved == {"backupDir": "../private/b", "backupLevel": "full"}
        data = json.loads(open(path, encoding="utf-8").read())
        assert data["bridge_token"] == "secret" and data["update"] == saved

    def test_given_values_go_before_saved_ones(self):
        out = contao_update.resolve_settings({"backupDir": "saved", "maintenance": False, "checkUrls": ["a"]},
                                             {"backupDir": "given", "maintenance": None, "checkUrls": None})
        assert out["backupDir"] == "given" and out["maintenance"] is False and out["checkUrls"] == ["a"]
        assert out["backupLevel"] == "basic"

    def test_unknown_keys_are_ignored(self, tmp_path):
        path = self._session(tmp_path, {"update": {"backupDir": "b", "yes": True}})
        assert contao_update.load_settings(path) == {"backupDir": "b"}

    def _invoke(self, tmp_path, monkeypatch, args, update=None):
        from contao_ai_cli.cli.cli_contao import contao_group
        path = self._session(tmp_path, {"update": update} if update else None)
        plans = tmp_path / "plans"
        contao_update.save_plan(make_plan(), "site", directory=str(plans))
        monkeypatch.setattr(contao_update, "load_plan", lambda pid: json.load(
            open(plans / f"{pid}.json", encoding="utf-8")) if (plans / f"{pid}.json").exists() else None)
        backend = MagicMock(php_path="php")
        monkeypatch.setattr("contao_ai_cli.cli.cli_contao._get_backend", lambda p: backend)
        monkeypatch.setattr(site_check, "default_urls", lambda b: ["https://example.com/"])
        monkeypatch.setattr(contao_update, "situation_report", lambda b: {"status": "ok", "situation": True})
        planned = []
        monkeypatch.setattr(contao_update, "build_plan", lambda b, **k: planned.append(k) or {"status": "ok"})
        monkeypatch.setattr(contao_update, "add_manager_hint", lambda plan, state: plan)
        monkeypatch.setattr("contao_ai_cli.cli.cli_contao.manager_mod.manager_state", lambda b: {})
        executed = []
        monkeypatch.setattr(update_run, "execute", lambda *a, **k: executed.append(k) or {"status": "ok"})
        result = CliRunner().invoke(contao_group, ["update", *args], obj={"session": path})
        return result, planned, executed, path

    def test_saved_backup_dir_and_maintenance_are_used(self, tmp_path, monkeypatch):
        _, _, executed, _ = self._invoke(tmp_path, monkeypatch, ["--plan", make_plan()["id"], "--yes", "--json"],
                                         update={"backupDir": "../private/b", "maintenance": False})
        assert executed[0]["backup_dir"] == "../private/b" and executed[0]["maintenance"] is False

    def test_a_saved_setting_alone_never_runs_anything(self, tmp_path, monkeypatch):
        # a saved scope makes the call plan (read-only); only --plan ID --yes carries out
        result, planned, executed, _ = self._invoke(tmp_path, monkeypatch, ["--json"],
                                                    update={"scope": ["security"], "backupDir": "b"})
        assert planned and planned[0]["scope"] == {"security"} and executed == []

    def test_without_scope_anywhere_only_the_situation(self, tmp_path, monkeypatch):
        result, planned, executed, _ = self._invoke(tmp_path, monkeypatch, ["--json"])
        assert json.loads(result.output)["situation"] is True and planned == [] and executed == []

    def test_a_package_alone_does_not_take_the_saved_scope(self, tmp_path, monkeypatch):
        _, planned, _, _ = self._invoke(tmp_path, monkeypatch, ["--package", "twig/twig", "--json"],
                                        update={"scope": ["contao"]})
        assert planned[0]["scope"] == set() and planned[0]["packages"] == ("twig/twig",)

    def test_save_writes_only_and_runs_nothing(self, tmp_path, monkeypatch):
        result, planned, executed, path = self._invoke(
            tmp_path, monkeypatch, ["--save", "--backup-dir", "../private/b", "--scope", "security", "--json"])
        assert json.loads(result.output)["update"] == {"backupDir": "../private/b", "scope": ["security"]}
        assert planned == [] and executed == []
        assert json.loads(open(path, encoding="utf-8").read())["update"]["backupDir"] == "../private/b"


class TestReviewFixes:
    def test_a_timeout_during_the_database_backup_keeps_the_lock(self, monkeypatch):
        site = Site(monkeypatch, connection="backup")
        report = run(site)
        assert report["stage"] == "backup" and report["lockKept"] is True and site.locked
        assert "backup may still be running" in report["message"] and site.writes == []

    def test_a_failed_restore_of_composer_lock_keeps_the_lock(self, monkeypatch):
        site = Site(monkeypatch, resolve_to="v7.4.28", restore=True)
        report = run(site)
        assert report["stage"] == "resolve" and report["lockKept"] is True and site.locked
        assert "did not succeed" in report["message"]

    def test_a_run_removes_only_its_own_lock(self, monkeypatch):
        site = Site(monkeypatch)
        run(site)
        assert site.released == [site.owner]

    def test_a_lock_made_by_someone_else_meanwhile_is_left(self, monkeypatch):
        site = Site(monkeypatch)
        original = site.run_raw

        def swap_owner(command, **kwargs):
            result = original(command, **kwargs)
            if command.startswith("composer install"):
                site.owner = "ffffffffffffffff"  # the lock was removed and made again by another run
            return result
        site.backend.run_raw.side_effect = swap_owner
        run(site)
        assert site.locked and site.released == []

    def test_unknown_maintenance_state_stops_before_anything_changes(self, monkeypatch):
        site = Site(monkeypatch, maintenance_unknown=True)
        report = run(site)
        assert report["stage"] == "backup" and site.writes == [] and not site.locked
        assert "could not be read" in report["message"]

    def test_unknown_maintenance_state_is_fine_when_it_is_deselected(self, monkeypatch):
        site = Site(monkeypatch, maintenance_unknown=True)
        report = run(site, maintenance=False)
        assert report["status"] == "ok" and "maintenance on" not in site.writes
