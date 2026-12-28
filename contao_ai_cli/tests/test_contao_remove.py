"""`contao remove`: the plan, the run and the command (v1.26.0)."""
import json
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner

from contao_ai_cli.cli import cli_contao
from contao_ai_cli.contao_cli import cli
from contao_ai_cli.core import contao_remove as cr, contao_update, dca_schema, extension_probe, update_run
from contao_ai_cli.tests.test_contao_update_run import Site, make_plan
from contao_ai_cli.utils.contao_backend import ContaoBackendError

PKG, HELPER = "acme/gallery", "acme/helper"
CHANGES = [{"package": p, "action": "remove", "from": v, "to": None} for p, v in ((HELPER, "5.4.2"), (PKG, "3.4.4"))]
DRY = f"  - Removing {HELPER} (5.4.2)\n  - Removing {PKG} (3.4.4)\n"
DROPS = ["DROP TABLE tl_gallery", "ALTER TABLE tl_page DROP galleryId"]
MODULE = {"table": "tl_module", "id": 7, "pid": 1, "type": "gallery_list", "name": "List", "layouts": [3], "elements": [12]}


def found(**over):
    return {"seen": True, "bundles": ["Gallery"], "types": {"module": ["gallery_list"]}, "commands": [], "drops": list(DROPS),
            "pendingDrops": [], "usage": [], "data": {"tables": {"tl_gallery": 4}, "columns": {"tl_page": {"galleryId": 2}}, "inside": {"tl_gallery": 3}},
            "code": [], "templates": [], **over}


def lock(**types):
    names = {PKG: "contao-bundle", HELPER: "library", "acme/lib": "library", **types}
    return {"packages": [{"name": n, "version": "3.4.4", "type": t, "packagist": True, "require": {}} for n, t in names.items()]}


def plan_for(package=PKG, dry=DRY, rc=0, needed=None, probed=None, locked=None, **options):
    b = MagicMock(php_path="php")
    b.commands = []

    def run_raw(command, **kwargs):
        b.commands.append(command)
        if "neededBy" in command:
            out = json.dumps({"root": True, "dev": False, "neededBy": [], **(needed or {})})
        else:
            assert "--dry-run" in command
            out = dry
        return {"returncode": rc, "stdout": out, "stderr": ""}
    b.run_raw.side_effect = run_raw
    situation = {"composer": "composer", "via": "composer", "lock": locked or lock(), "lockHash": "h1", "findings": {},
                 "pendingMigrations": {"migrations": [], "schema": []}, "php": "8.4.1", "composerVersion": "2.11.4"}
    asked = []

    def probe(_, packages):
        asked.append(packages)
        if isinstance(probed, Exception):
            raise probed
        return probed or found()
    plan = cr.build_plan(b, package, situation=situation, probe=probe, **options)
    plan["_"] = (b, asked)
    return plan


def test_a_plan_holds_only_removals():
    p = plan_for()
    b, asked = p.pop("_")
    assert p["executable"] and p["changes"] == CHANGES and asked == [[HELPER, PKG]]
    assert contao_update.id_of(p) == p["id"] and any("--drop-data" in n for n in p["notes"])
    assert all("--no-update-with-dependencies" in c for c in b.commands if " remove " in c)


@pytest.mark.parametrize("args, reason", [
    ({"package": "Acme"}, "bad-name"), ({"package": "acme/gallery:^3"}, "bad-name"),
    ({"package": "contao/manager-bundle"}, "not-removable"), ({"package": "contao/core-bundle"}, "not-removable"),
    ({"package": "webwerkwien/contao-ai-core-bundle"}, "not-removable"), ({"package": "acme/none"}, "not-installed"),
    ({"needed": {"neededBy": ["acme/shop"]}}, "still-needed"), ({"needed": {"root": False}}, "not-required"),
    ({"needed": {"neededBy": None}}, "unreadable"), ({"package": "acme/lib"}, "not-an-extension")])
def test_refused_before_composer_is_asked(args, reason):
    p = plan_for(**args)
    assert p["reason"] == reason and not p["executable"]
    assert not any(" remove " in c for c in p["_"][0].commands)


@pytest.mark.parametrize("args, reason", [
    ({"dry": DRY + "  - Upgrading symfony/config (7.4.1 => 7.4.2)\n"}, "moves-too-much"),
    ({"dry": "Nothing to modify in lock file"}, "unresolved"), ({"rc": 2}, "unresolved"),
    ({"probed": extension_probe.ProbeError("needed-by-config", "x")}, "needed-by-config"),
    ({"probed": found(usage=[MODULE])}, "in-use"), ({"probed": found(seen=False)}, "usage-unknown"),
    ({"probed": found(seen=False), "drop_data": True, "ignore_usage": True}, "data-unknown"),
    ({"probed": found(pendingDrops=["DROP TABLE tl_old"]), "drop_data": True}, "other-data-pending")])
def test_refused_after_looking(args, reason):
    p = plan_for(**args)
    assert p["reason"] == reason and not p["executable"] and "id" not in p


def test_use_can_be_left_behind_knowingly():
    p = plan_for(probed=found(usage=[MODULE]), ignore_usage=True)
    assert p["executable"] and p["usage"] == [MODULE]
    assert cr.usage_text(MODULE) == "tl_module 7 (gallery_list) 'List', in layout 3; in element 12"


def test_a_template_chosen_in_a_layout_is_use():
    layout = {"table": "tl_layout", "id": 3, "pid": 1, "type": "template js_gallery", "name": "Default"}
    p = plan_for(probed=found(usage=[layout]))
    assert p["reason"] == "in-use" and "500" in p["message"]
    assert cr.usage_text(layout) == "tl_layout 3 (template js_gallery) 'Default'"
    assert "500" not in plan_for(probed=found(usage=[MODULE]))["message"]


def test_other_pending_deletions_do_not_stop_a_plan_that_keeps_the_data():
    assert plan_for(probed=found(pendingDrops=["DROP TABLE tl_old"]))["executable"]


def test_elements_left_without_a_parent_are_named():
    assert any("3 inside tl_gallery" in n for n in plan_for(drop_data=True)["notes"])
    assert not any("inside" in n for n in plan_for()["notes"])


def test_the_choices_are_part_of_the_id():
    ids = {plan_for(**o)["id"] for o in ({}, {"drop_data": True}, {"ignore_usage": True})}
    assert len(ids) == 3


# --- the run -----------------------------------------------------------------------------------


def remove_plan(**over):
    p = make_plan(**{"kind": "remove", "package": PKG, "changes": CHANGES, "list": [PKG], "fixes": [], "dropData": False,
                     "ignoreUsage": False, **{k: v for k, v in found().items() if k not in ("bundles", "pendingDrops")}, **over})
    return {**p, "id": contao_update.id_of(p)}


class RemoveSite(Site):
    def __init__(self, monkeypatch, **fail):
        super().__init__(monkeypatch, **fail)
        self.before = {**self.lock, PKG: "3.4.4", HELPER: "5.4.2"}
        self.lock = dict(self.before)
        self.dry = DRY
        self.json_diff = {"other": [], "require": {PKG: None}, "now": {"acme/lib": "^1"}}
        self.found = found()
        self.listed = list(DROPS)
        self.drop_rc = 0
        monkeypatch.setattr(extension_probe, "probe", lambda b, packages: self.found)

    def migrate(self, backend, tables=False):
        return super().migrate(backend)

    def run_raw(self, command, **kwargs):
        out, rc = "", 0
        if " remove " in command and "--dry-run" in command:
            out = self.dry
        elif " remove " in command:
            assert "--no-install" in command
            self.writes.append("composer remove --no-install")
            if not self.fail.get("resolve"):
                for p in (PKG, HELPER):
                    del self.lock[p]
            # Composer looks into vendor/ afterwards, also with --no-install.
            rc, out = 2, self.fail.get("resolve") or f"Removal failed, {PKG} is still present, it may be required by another package."
        elif "--with-deletes" in command and "--dry-run" in command:
            out = json.dumps({"type": "schema-pending", "commands": self.listed, "hash": "abc123"})
        elif "--with-deletes" in command:
            assert command.endswith("--hash=abc123")
            self.writes.append("drop")
            if self.fail.get("connection"):
                raise ContaoBackendError("gone")
            rc = self.drop_rc
            out = "\n".join(json.dumps({"type": "schema-result", "command": c, "isSuccessful": not rc, "message": "locked" if rc else ""})
                            for c in self.listed)
        elif 'json_encode(["other"' in command:
            out = json.dumps(self.json_diff)
        elif command.startswith("cp "):
            self.writes.append("restore lock")
            self.lock = dict(self.before)
        else:
            return super().run_raw(command, **kwargs)
        return {"returncode": rc, "stdout": out, "stderr": ""}


def run(site, plan=None):
    return update_run.execute(site.backend, plan or remove_plan(), session="site", backup_dir="../private/backups",
                              check_urls=["https://example.com/"])


def test_the_run_in_order_keeps_the_data(monkeypatch):
    site = RemoveSite(monkeypatch)
    r = run(site)
    assert r["status"] == "ok" and r["message"].startswith(f"{PKG} removed.")
    assert site.writes == ["backup", "composer remove --no-install", "maintenance on", "composer install", "migrate", "cache",
                           "maintenance off"]
    assert "code" in r["wayBack"] and "backup restore" not in json.dumps(r["wayBack"]) and "dropData" not in r


GONE = 'contao.error.ERROR: Module class "" (module "gallery_list") does not exist []'
OTHER = "request.ERROR: Something else"


@pytest.mark.parametrize("written, reported", [
    (GONE, True), ('contao.error.ERROR: Form class "" does not exist []', True),
    ('contao.error.ERROR: Content element class "" (content element "x") does not exist []', True),
    ('request.CRITICAL: Attempted to load class "App\\Foo" does not exist', False), (OTHER, False)])
def test_what_shows_nothing_now_is_reported_although_the_log_knew_the_message(monkeypatch, written, reported):
    site = RemoveSite(monkeypatch)
    old = {"file": "prod.log", "line": 1, "text": f"[2026-01-01] {written}"}
    logs = [{"files": {"prod.log": 1}, "errors": [old]},
            {"files": {"prod.log": 3}, "errors": [old, *({**old, "line": n} for n in (2, 3))]}]
    monkeypatch.setattr(update_run.site_check, "log_state", lambda b: logs.pop(0))
    r = run(site)
    assert len(r["newLogErrors"]) == reported and r["status"] == ("warning" if reported else "ok")


def test_the_data_goes_after_the_migration(monkeypatch):
    site = RemoveSite(monkeypatch)
    r = run(site, remove_plan(dropData=True))
    assert r["status"] == "ok" and r["dropData"] == {"dropped": DROPS}
    assert site.writes[4:7] == ["migrate", "drop", "cache"]
    assert any("backup restore" in s for s in r["wayBack"]["together"]) and "older Contao" not in r["wayBack"]["note"]


@pytest.mark.parametrize("listed", [[*DROPS, "DROP TABLE tl_orders"], DROPS[:1], []])
def test_nothing_is_deleted_when_the_list_is_another(monkeypatch, listed):
    site = RemoveSite(monkeypatch)
    site.listed = listed
    r = run(site, remove_plan(dropData=True))
    assert "drop" not in site.writes and r["status"] == "warning" and "kept" in r["dropData"] and "was kept" in r["message"]
    assert "code" in r["wayBack"]


INDEX = "DROP INDEX gallery ON tl_page"


@pytest.mark.parametrize("planned, listed, dropped", [
    ([INDEX, *DROPS], DROPS, True), ([INDEX, *DROPS], [INDEX, *DROPS], True), (DROPS, [INDEX, *DROPS], False),
    ([INDEX, *DROPS], [*DROPS, "DROP TABLE tl_orders"], False), ([INDEX, *DROPS], DROPS[:1], False)])
def test_an_index_may_be_gone_already(monkeypatch, planned, listed, dropped):
    site = RemoveSite(monkeypatch)
    site.found = found(drops=planned)
    site.listed = listed
    r = run(site, remove_plan(dropData=True, drops=planned))
    assert ("drop" in site.writes) is dropped and (r["dropData"] == {"dropped": listed}) is dropped


def test_a_failed_deletion_keeps_the_maintenance_mode(monkeypatch):
    site = RemoveSite(monkeypatch)
    site.drop_rc = 1
    r = run(site, remove_plan(dropData=True))
    assert r["stage"] == "drop" and "locked" in r["message"] and site.maintenance and "together" in r["wayBack"]


def test_a_broken_connection_while_deleting_names_the_whole_way_back(monkeypatch):
    r = run(RemoveSite(monkeypatch, connection=True), remove_plan(dropData=True))
    assert r["lockKept"] and r["stage"] == "drop" and "together" in r["wayBack"]


@pytest.mark.parametrize("now, plan", [
    (found(usage=[MODULE]), {}), (found(seen=False), {}),
    (found(drops=[*DROPS, "DROP TABLE tl_more"]), {"dropData": True}), (found(pendingDrops=["DROP TABLE tl_old"]), {"dropData": True})])
def test_a_changed_site_stops_before_the_backup(monkeypatch, now, plan):
    site = RemoveSite(monkeypatch)
    site.found = now
    r = run(site, remove_plan(**plan))
    assert r["stage"] == "recheck" and site.writes == [] and not site.locked


def test_a_failed_removal_is_named(monkeypatch):
    site = RemoveSite(monkeypatch, resolve="Problem 1")
    r = run(site)
    assert r["stage"] == "resolve" and r["message"].startswith("composer remove failed") and "maintenance on" not in site.writes


def test_composers_complaint_about_vendor_does_not_replace_the_check_of_the_lock(monkeypatch):
    site = RemoveSite(monkeypatch, resolve=f"Removal failed, {PKG} is still present")
    r = run(site)
    assert r["stage"] == "resolve" and r["differences"] and "composer install" not in site.writes


@pytest.mark.parametrize("now", [{"type": "gallery_reader"}, {"layouts": [3, 4]}, {"elements": [12, 13]}])
def test_a_known_place_used_in_another_way_stops_the_run(monkeypatch, now):
    site = RemoveSite(monkeypatch)
    site.found = found(usage=[{**MODULE, **now}])
    r = run(site, remove_plan(usage=[MODULE], ignoreUsage=True))
    assert r["stage"] == "recheck" and "tl_module 7" in r["message"] and site.writes == []


def test_less_use_than_planned_is_fine(monkeypatch):
    site = RemoveSite(monkeypatch)
    site.found = found(usage=[{**MODULE, "layouts": [], "name": "Renamed"}])
    assert run(site, remove_plan(usage=[MODULE], ignoreUsage=True))["status"] == "ok"


def test_indexes_are_named_in_the_plan():
    kept, dropped = (cli_contao._removal_text(plan_for(probed=found(drops=[INDEX, *DROPS]), drop_data=d)) for d in (False, True))
    assert f"  index, deleted: {INDEX}" in kept and f"  index, deleted: {INDEX}" in dropped


def test_known_use_does_not_stop_the_run(monkeypatch):
    site = RemoveSite(monkeypatch)
    site.found = found(usage=[MODULE])
    assert run(site, remove_plan(usage=[MODULE], ignoreUsage=True))["status"] == "ok"


@pytest.mark.parametrize("diff", [{"other": ["config"]}, {"require": {PKG: None, "acme/lib": "^2"}}, {"now": {PKG: "^3.4"}},
                                  {"require": {}}])
def test_only_the_one_line_may_go(monkeypatch, diff):
    site = RemoveSite(monkeypatch)
    site.json_diff.update(diff)
    r = run(site)
    assert r["stage"] == "resolve" and r["differences"] and site.writes[-1] == "restore lock" and site.lock == site.before


def test_plans_belong_to_their_command():
    p = remove_plan()
    assert update_run.check_plan(p, "site", "remove") is None
    assert f"contao remove {PKG}" in update_run.check_plan(p, "site") and f"contao remove {PKG}" in update_run.check_plan(p, "site", "require")
    assert "contao update" in update_run.check_plan(make_plan(), "site", "remove")
    assert "contao remove <package>" in update_run.check_plan(None, "site", "remove")


@pytest.mark.parametrize("change", [{"dropData": True}, {"ignoreUsage": True}, {"package": "acme/other"}, {"usage": [MODULE]},
                                    {"drops": ["DROP TABLE tl_member"]}, {"changes": []}, {"code": ["src/X.php"]},
                                    {"seen": False}, {"data": {"tables": {"tl_gallery": 0}, "columns": {}, "inside": {}}}])
def test_an_edited_plan_is_refused(change):
    assert "does not match its id" in update_run.check_plan({**remove_plan(), **change}, "site", "remove")


def test_the_preview_names_the_deletion():
    options = {"backupDir": "x", "backupLevel": "extended", "maintenance": True}
    assert any("2 DROP" in s for s in update_run.preview(remove_plan(dropData=True), options)["steps"])
    assert not any("DROP statement" in s for s in update_run.preview(remove_plan(), options)["steps"])


# --- the command -------------------------------------------------------------------------------


@pytest.fixture
def command(monkeypatch, tmp_path):
    monkeypatch.setattr(cli_contao, "_get_backend", lambda s: MagicMock())
    monkeypatch.setattr(contao_update, "load_plan", lambda i: remove_plan())
    session = tmp_path / "site.json"
    session.write_text("{}")
    return lambda *a: CliRunner().invoke(cli, ["--session", str(session), "contao", "remove", *a])


@pytest.mark.parametrize("args", [("--yes",), ("--plan", "x", "--drop-data"), ("--plan", "x", "--ignore-usage")])
def test_choices_are_made_when_planning(command, args):
    assert command(PKG, *args).exit_code == 2


def test_the_name_has_to_match_the_plan(command):
    r = command("acme/other", "--plan", "x", "--yes", "--json")
    assert r.exit_code == 1 and "removes acme/gallery" in r.output


def test_a_refusal_shows_where_it_is_used(command, monkeypatch):
    refused = plan_for(probed=found(usage=[MODULE]))
    refused.pop("_")
    monkeypatch.setattr(cr, "build_plan", lambda *a, **k: refused)
    r = command(PKG)
    assert r.exit_code == 1 and "used: tl_module 7" in r.output and "tl_gallery (4 rows)" in r.output


def test_cached_schemas_follow(monkeypatch):
    forgotten = []
    monkeypatch.setattr(dca_schema, "cached_tables", lambda s: ["tl_gallery", "tl_page", "tl_user"])
    monkeypatch.setattr(dca_schema, "forget", lambda t, s: forgotten.append(t))
    monkeypatch.setattr(dca_schema, "sync_table", lambda b, t, s: {})
    r = cli_contao._after_removal(None, {"data": found()["data"]}, "s", None)
    assert forgotten == ["tl_gallery"] and r["schemaSynced"] == ["tl_page"] and r["nextSteps"] == []
