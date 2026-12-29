"""Carrying out a `contao update`, `contao require` or `contao remove` plan -- exactly that
plan, or nothing. They differ in how Composer is asked (steps 2 and 4); the rest is shared.

A jump to a newer Contao branch (`contao update --to`, v1.25.0) differs in four more points:
no migration may be open, the files are synchronised before the backup and after the migration
when the major version changes (Contao 6 hashes files differently), the maintenance mode comes
back on when a page got worse, and code and database only go back together.

A raise of extensions (`contao update --raise`, v1.27.0) needs a database without open
migrations too, and once a migration has changed something, code and database go back together.

A removal (`contao remove`, v1.26.0) asks again before the backup where the extension is used,
may only take packages away, and deletes its tables after the migration when the plan says so.

Order:
  1. lock on the server (`mkdir`, atomic), so a second run cannot start beside one
     that is running or was cut off
  2. the dry run again: when composer.lock or the changes differ from the plan, stop --
     nothing has changed, a new plan is needed
  3. backup folder checked, pages and prod log read, backup made and read back
  4. `composer update <list> --no-install`: only composer.lock is written. It must hold
     exactly the planned versions, else composer.lock is put back from the backup.
     For an extension `composer require <package>:<constraint> --no-install`: that line must
     also be the only change in composer.json, and no Composer plugin may come in unasked
  5. maintenance mode on (unless deselected or already on), `composer install`,
     `contao:migrate` (never DROP), cache, maintenance mode off
  6. composer.lock against the plan, `composer audit`, pages, new errors in the prod log

If Composer, the migration or the cache fails, the maintenance mode stays on: a site
updated halfway should not be served. The report then says so and gives the command to
turn it off, and the way back. Nothing is rolled back on its own.

The CLI stays connected while it runs. If the connection breaks, Composer may go on
running on the server; the lock stays, and the next call reports the cut-off run
instead of starting another.
"""
import datetime
import json
import re
import secrets
import shlex

from contao_ai_cli.cli.helpers import CORE_BUNDLE
from contao_ai_cli.core import (contao_jump, contao_raise, contao_remove, contao_require, contao_update, resolver, site_check,
                                update_backup)
from contao_ai_cli.core.bundles import run_migrations
from contao_ai_cli.core.ext import run_json_or_raw
from contao_ai_cli.utils.contao_backend import ContaoBackendError

LOCK_DIR = "var/contao-ai-update.lock"
PLAN_MAX_AGE = datetime.timedelta(hours=24)
# Steps before Composer runs: a failure here has changed nothing, so the lock may go.
SAFE_STEPS = ("start", "recheck", "backup-check")
NO_INSTALL_TIMEOUT = 600
INSTALL_TIMEOUT = 900
FILESYNC = "contao:filesync --no-interaction"


# --- the lock on the server ------------------------------------------------------------------


def acquire_lock(backend, plan_id: str) -> dict:
    """{"acquired": True, "token"} or {"acquired": False, "started", "planId", "step"} of the run holding it.

    The token is this run's own: the lock is only removed while it still holds it, so a run
    never removes a lock that someone else has made since.
    """
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    token = secrets.token_hex(8)
    out = backend.run_raw(
        f"if mkdir {LOCK_DIR} 2>/dev/null; then echo {shlex.quote(plan_id)} {stamp} > {LOCK_DIR}/info;"
        f" echo {token} > {LOCK_DIR}/owner; echo start > {LOCK_DIR}/step; echo ACQUIRED-{token};"
        f" else echo HELD; cat {LOCK_DIR}/info {LOCK_DIR}/step 2>/dev/null; fi", check=False)["stdout"]
    if out.strip().splitlines()[:1] == [f"ACQUIRED-{token}"]:
        return {"acquired": True, "token": token}
    lines = out.split("HELD", 1)[-1].split()
    return {"acquired": False, "planId": lines[0] if lines else None, "started": lines[1] if len(lines) > 1 else None,
            "step": lines[2] if len(lines) > 2 else None}


def mark_step(backend, step: str) -> None:
    """The last step reached, so a cut-off run can be told apart from a finished one."""
    if re.fullmatch(r"[a-z-]+", step):
        backend.run_raw(f"[ -d {LOCK_DIR} ] && echo {step} > {LOCK_DIR}/step", check=False)


def release_lock(backend, token: str | None = None) -> None:
    """Remove the lock -- with a token only while it is still this run's (--release-lock has none)."""
    remove = f"rm -f {LOCK_DIR}/info {LOCK_DIR}/step {LOCK_DIR}/owner && rmdir {LOCK_DIR}"
    if token is not None and re.fullmatch(r"[0-9a-f]+", token):
        remove = f'[ "$(cat {LOCK_DIR}/owner 2>/dev/null)" = {token} ] && {{ {remove}; }}'
    backend.run_raw(remove, check=False)


def manager_task_running(backend) -> bool:
    """The Contao Manager keeps its running task in contao-manager/task.json."""
    out = backend.run_raw("[ -f contao-manager/task.json ] && echo RUNNING", check=False)["stdout"]
    return "RUNNING" in out


# --- small server reads ----------------------------------------------------------------------


def maintenance_enabled(backend) -> bool | None:
    try:
        out = backend.run("contao:maintenance-mode --format=json")["stdout"]
        return bool(json.loads(out[out.find("{"):]).get("enabled"))
    except (ContaoBackendError, ValueError, AttributeError):
        return None


def locked_now(backend) -> dict | None:
    out = backend.run_raw(f"{shlex.quote(backend.php_path)} -r '{contao_update._LOCK_PHP}'", check=False)["stdout"]
    try:
        data = json.loads(out[out.find("{"):]) if "{" in out else None
    except ValueError:
        return None
    return data if isinstance(data, dict) and data.get("packages") else None


def lock_matches_plan(lock: dict | None, plan: dict) -> list[str]:
    """Differences between composer.lock and the planned versions; [] when it matches."""
    if lock is None:
        return ["composer.lock could not be read"]
    now = resolver.locked_versions(lock)
    expected = {c["package"]: (c["to"].split()[0] if c["to"] else None) for c in plan["changes"]}
    problems = [f"{p}: planned {v}, locked {now.get(p)}" for p, v in expected.items() if now.get(p) != v]
    before = plan.get("lockedBefore") or {}
    problems += [f"{p}: {before.get(p)} -> {now.get(p)}, not in the plan"
                 for p in sorted(set(before) | set(now)) if p not in expected and before.get(p) != now.get(p)]
    return problems


def is_require(plan: dict) -> bool:
    """Plans from before v1.24.0 carry no kind; they are updates."""
    return plan.get("kind") == contao_require.KIND


def is_jump(plan: dict) -> bool:
    return plan.get("kind") == contao_jump.KIND


def is_remove(plan: dict) -> bool:
    return plan.get("kind") == contao_remove.KIND


def is_raise(plan: dict) -> bool:
    return plan.get("kind") == contao_raise.KIND


def kind_of(plan: dict) -> str:
    """The command a plan belongs to: `update` (a jump and a raise too), `require` or `remove`."""
    return plan["kind"] if is_require(plan) or is_remove(plan) else "update"


def _uses_require(plan: dict) -> bool:
    """Extensions and jumps change composer.json, so Composer is asked with `require`."""
    return is_require(plan) or _needs_clean_database(plan)


def _needs_clean_database(plan: dict) -> bool:
    """A jump or a raise: no migration may be open before, and what it migrates decides about the way back."""
    return is_jump(plan) or is_raise(plan)


def _dry_run(backend, composer: str, plan: dict) -> str:
    if is_remove(plan):
        return contao_remove.dry_run(backend, composer, plan["package"])["stdout"]
    if _uses_require(plan):
        return contao_require.dry_run(backend, composer, plan["list"], plan.get("requireFlags"))["stdout"]
    return contao_update._dry_run(backend, composer, plan["list"], plan.get("withDependencies", False))


def _resolve_command(composer: str, plan: dict) -> str:
    """Writes composer.lock (and composer.json for an extension, a raise or a jump), installs nothing."""
    if is_remove(plan):
        return contao_remove.remove_command(composer, plan["package"], "--no-install")
    if _uses_require(plan):
        return contao_require.require_command(composer, plan["list"], plan.get("requireFlags"), "--no-install")
    items = " ".join(shlex.quote(i) for i in plan["list"])
    flags = " --with-dependencies" if plan.get("withDependencies") else ""
    return f"{composer} update {items}{flags} --no-install --no-interaction --no-ansi 2>&1"


def _differences(backend, composer: str, plan: dict, backup: dict) -> list[str]:
    lock = locked_now(backend)
    found = lock_matches_plan(lock, plan)
    if is_remove(plan):
        found += contao_remove.json_differences(backend, backup["dir"], plan["package"], contao_require.compare_json)
    if _uses_require(plan):
        found += contao_require.json_differences(backend, backup["dir"], plan)
        found += contao_require.lock_problems(backend, composer, lock, plan["lockedBefore"])
    return found


_TABLES_SQL = "SELECT CONCAT(0x4040, TABLE_NAME) AS t FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()"


def table_names(backend) -> set | None:
    """Every table of the site's database (0x4040 is `@@`, which marks the names in the output); None when unreadable."""
    try:
        out = backend.run_raw(f"{shlex.quote(backend.php_path)} bin/console dbal:run-sql {shlex.quote(_TABLES_SQL)} "
                              "--no-interaction 2>/dev/null", check=False)["stdout"]
    except ContaoBackendError:
        return None
    return set(re.findall(r"@@(\w+)", out or "")) or None


def _new_tables(before: set | None, after: set | None) -> set | None:
    return None if before is None or after is None else after - before


def console_commands(backend, lock: dict | None) -> set | None:
    """The console commands of the site, as the core bundle reports them; None when it cannot say.
    Not asked without the bundle: an unknown command would leave an error in the prod log."""
    if CORE_BUNDLE not in resolver.locked_versions(lock or {}):
        return None
    try:
        answer = run_json_or_raw(backend, "contao:ai:commands")
        return {c["name"] for c in answer["commands"] if c.get("name")}
    except (ContaoBackendError, KeyError, TypeError):
        return None


# --- the run ---------------------------------------------------------------------------------


def _cli(session: str | None) -> str:
    return "contao-ai-cli" + (f" --session {shlex.quote(session)}" if session else "")


def _jump_back(cli: str, d: str, backup: dict, composer: str, php: str, migrated: bool, new_tables,
               why: str = "the older Contao cannot be relied on with the migrated database") -> dict:
    """The way back from a jump, or from a removal that deleted data. `new_tables`: those that were not there before it, None when unknown.

    A dump restores only the tables it holds. Those the newer version created would stay, and
    one of Contao's (`prepare_for_output_encoding`) records which texts are converted: left
    behind, the next jump would skip the conversion. Contao also leaves its search tables out
    of a dump, so `contao migrate` gives them the older structure again.
    """
    code = [f"{cli} contao maintenance enable", f"cp {d}/composer.json {d}/composer.lock .",
            f"{composer} install --no-interaction"]
    end = [f"{cli} cache clear", f"{cli} contao maintenance disable"]
    if not migrated:
        return {"note": "The database was not migrated, so the code alone is enough.", "together": code + end}
    named = sorted(new_tables or ())
    drop = [f"{php} bin/console dbal:run-sql 'DROP TABLE IF EXISTS {', '.join(named)}'"] if named else []
    unknown = "" if new_tables is not None else (
        " Which tables the newer version created is not known: before the next attempt, drop those that "
        "`contao:migrate --dry-run` then lists as DROP TABLE and that were not there before.")
    return {
        "note": f"Code and database go back together: {why}. Run these in this order." + unknown,
        "together": [*code, *drop, f"cp {d}/{shlex.quote(backup['database'])} var/backups/   # if Contao has pruned it",
                     f"{cli} backup restore {backup['database']}", f"{cli} contao migrate", *end],
        "warning": "Restoring the database loses everything written to it since the backup "
                   f"({backup['database']}): orders, form entries, edits.",
    }


def way_back(session: str | None, backup: dict | None, composer: str, plan: dict | None = None,
             php: str = "php", migrated: bool = False, new_tables=None, dropping: bool = False) -> dict:
    """The exact commands to go back -- code and database apart. `dropping`: a removal deletes, or may have deleted, data."""
    if not backup or not backup.get("dir"):
        return {"message": "No backup was made, so there is no way back from one."}
    d = shlex.quote(backup["dir"])
    if is_jump(plan or {}):
        return _jump_back(_cli(session), d, backup, composer, php, migrated, new_tables)
    if is_raise(plan or {}):
        return _jump_back(_cli(session), d, backup, composer, php, migrated, new_tables,
                          "the older extension cannot be relied on with the migrated database")
    if is_remove(plan or {}):
        if dropping:
            return _jump_back(_cli(session), d, backup, composer, php, True, (),
                              "the extension's tables and columns were deleted, or may have been")
        return {"note": "The extension's data was not touched, so the code alone brings it back.",
                "code": [f"cp {d}/composer.json {d}/composer.lock .", f"{composer} install --no-interaction",
                         f"{_cli(session)} contao migrate", f"{_cli(session)} cache clear"]}
    note = {"note": "Going back with the code alone leaves the extension's tables and columns in the database; "
                    "they do no harm there."} if is_require(plan or {}) else {}
    return {
        **note,
        "code": [f"cp {d}/composer.json {d}/composer.lock .", f"{composer} install --no-interaction"],
        "database": [f"cp {d}/{shlex.quote(backup['database'])} var/backups/   # if Contao has pruned it",
                     f"{_cli(session)} backup restore {backup['database']}"],
        "warning": "Restoring the database loses everything written to it since the backup "
                   f"({backup['database']}): orders, form entries, edits. Restore the code alone first if that "
                   "is enough.",
    }


def preview(plan: dict, options: dict) -> dict:
    """What --yes would do; nothing is touched."""
    files = is_jump(plan) and contao_jump.crosses_major(plan)
    steps = ["lock on the server", "dry run again, stop if anything differs from the plan",
             *(["contao:filesync"] if files else []),
             *(["use of the extension read again, stop if it is used in more places"] if is_remove(plan) else []),
             f"backup ({options['backupLevel']}) to {options['backupDir']}",
             "pages and prod log read",
             f"composer {'remove' if is_remove(plan) else 'require'} --no-install, composer.json and composer.lock checked "
             "against the plan" if _uses_require(plan) or is_remove(plan) else "composer update --no-install, composer.lock checked against the plan"]
    steps += ["maintenance mode on"] if options["maintenance"] else []
    steps += ["composer install", "contao:migrate (drops no table or column; may drop an index)", *(["contao:filesync"] if files else []),
              *([f"{len(plan['drops'])} DROP statement(s) of the plan, if Contao's list is still the same"]
                if plan.get("dropData") else []), "cache clear"]
    steps += ["maintenance mode off (only if it was off before)"] if options["maintenance"] else []
    steps += ["composer.lock, composer audit, pages and prod log checked again"]
    steps += ["maintenance mode on again if a page got worse"] if is_jump(plan) and options["maintenance"] else []
    return {"status": "ok", "dryRun": True, "planId": plan["id"], "changes": plan["changes"],
            "branchChanges": plan.get("branchChanges", []), "steps": steps,
            "message": "Nothing was changed. Run again with --yes to carry out exactly this plan."}


def _raised_as_planned(plan: dict) -> bool:
    """The summary a raise is shown with says the same as what the id covers."""
    moves = {c["package"]: (c["from"], c["to"]) for c in plan["changes"]}
    raised = plan.get("raised") or []
    return plan["list"] == [f"{r['package']}:{r['constraintTo']}" for r in raised] and all(
        moves.get(r["package"]) == (r["from"], r["to"]) for r in raised)


def check_plan(plan: dict | None, session: str, kind: str = "update") -> str | None:
    if plan is None:
        return "No such plan. Make one with " + ("`contao update --scope ...`" if kind == "update"
                                                 else f"`contao {kind} <package>`") + " first."
    if kind_of(plan) != kind:
        right = "contao update" if kind_of(plan) == "update" else f"contao {kind_of(plan)} {plan.get('package')}"
        return f"This plan belongs to `{right} --plan {plan.get('id')}`."
    if plan.get("session") != session:
        return f"This plan was made for session {plan.get('session')!r}, not {session!r}."
    if not plan.get("executable"):
        return "This plan changes nothing; there is nothing to carry out."
    if contao_update.id_of(plan) != plan.get("id") or (
            is_require(plan) and plan["list"] != [f"{plan.get('package')}:{plan.get('constraint')}"]) or (
            is_raise(plan) and not _raised_as_planned(plan)):
        return "The content of this plan does not match its id: it was edited. Make a new one."
    try:
        created = datetime.datetime.fromisoformat(plan["created"])
    except (KeyError, ValueError):
        return "The plan has no readable creation time; make a new one."
    if datetime.datetime.now(datetime.timezone.utc) - created > PLAN_MAX_AGE:
        return f"The plan is from {plan['created']}, older than 24 hours; make a new one."
    return None


def execute(backend, plan: dict, *, backup_dir: str, backup_level: str = "basic", check_urls=(),
            maintenance: bool = True, session: str | None = None) -> dict:
    """Carry out `plan`. Only called with --yes; every change on the site happens here."""
    report = {"planId": plan["id"], "status": "error", "changes": [], "fixes": [], "remaining": [],
              "backup": None, "siteCheck": None,
              "maintenance": {"before": None, "after": None, "turnedOn": False}}

    held = acquire_lock(backend, plan["id"])
    if not held["acquired"]:
        on = maintenance_enabled(backend)
        report["maintenance"]["after"] = on
        state = {True: " The maintenance mode is ON.", False: " The maintenance mode is off.",
                 None: ""}[on]
        return {**report, "stage": "lock", "running": held,
                "message": f"Another update holds the lock (plan {held.get('planId')}, started "
                           f"{held.get('started')}, last step {held.get('step')}). It is either still running "
                           f"or was cut off.{state} Check the site and composer.lock first (after a cut-off run, "
                           f"`composer install` completes what composer.lock already holds); once you are sure "
                           f"nothing runs, remove the lock with `{_cli(session)} contao update --release-lock`."}
    progress = {"step": "start"}
    try:
        result = _run(backend, plan, report, progress, backup_dir, backup_level, list(check_urls),
                      maintenance, session)
    except ContaoBackendError as e:
        # A timeout does not stop the command on the server: once Composer has been started
        # the lock stays, so that nothing starts beside a run that may still be going on.
        if progress["step"] in SAFE_STEPS:
            release_lock(backend, held["token"])
            return {**report, "stage": progress["step"],
                    "message": f"Stopped before anything was changed: {e}"}
        what = ("The database backup may still be running on the server; nothing else was changed."
                if progress["step"] == "backup" else
                "Composer or the migration may still be running on the server, and the maintenance mode may be on.")
        return {**report, "stage": progress["step"], "lockKept": True,
                "message": f"The connection failed during step {progress['step']!r}: {e}. {what} "
                           f"The lock stays. Check the site, then `{_cli(session)} contao update --release-lock`."}
    if not result.get("lockKept"):
        release_lock(backend, held["token"])
    return result


def _hide_again(backend, session) -> str:
    """After a jump with a worse page: visitors get the maintenance page, not a broken site."""
    off = f"`{_cli(session)} contao maintenance disable`"
    try:
        backend.run("contao:maintenance-mode enable")
    except ContaoBackendError as e:
        return f" The maintenance mode could not be switched on again ({e}); the site is served as it is now."
    return f" The maintenance mode is ON again; repair the pages or go back (see wayBack), then {off}."


def _run(backend, plan, report, progress, backup_dir, backup_level, check_urls, maintenance, session):
    def step(name):
        progress["step"] = name
        mark_step(backend, name)

    if manager_task_running(backend):
        return {**report, "stage": "lock", "message": "The Contao Manager is running a task on this site; "
                                                       "wait for it to finish. Nothing was changed."}

    # 2. the same situation as the plan, or nothing
    step("recheck")
    situation = contao_update.read_situation(backend)
    composer = situation["composer"]
    if situation["lockHash"] != plan["lockHash"]:
        return {**report, "stage": "recheck", "message": "composer.lock has changed since the plan was made. "
                                                         "Nothing was changed; make a new plan."}
    dry = _dry_run(backend, composer, plan)
    if resolver.planned_changes(dry) != plan["changes"]:
        return {**report, "stage": "recheck", "now": resolver.planned_changes(dry),
                "message": "Composer would now do something other than the plan (a new release, or a changed "
                           "requirement). Nothing was changed; make a new plan."}
    plan = {**plan, "lockedBefore": resolver.locked_versions(situation["lock"])}
    if _needs_clean_database(plan):
        still_open = contao_jump.open_migrations(situation["pendingMigrations"])
        if still_open or situation["pendingMigrations"] is None:
            return {**report, "stage": "recheck", "message": "Migrations are open, or could not be read: "
                    f"{', '.join(still_open) or 'unknown'}. Run `contao migrate` first. Nothing was changed."}
    if is_remove(plan):
        problem = contao_remove.probe_again(backend, plan)
        if problem:
            return {**report, "stage": "recheck", "message": f"{problem.rstrip('.')}. Nothing was changed; make a new plan."}
    files = is_jump(plan) and contao_jump.crosses_major(plan)

    # 3. backup folder, pages, log, backup
    step("backup-check")
    location = update_backup.check_location(backend, backup_dir, level=backup_level)
    if not location["ok"]:
        return {**report, "stage": "backup", "message": "Backup folder not usable, nothing was changed: "
                                                        + " ".join(location["problems"])}
    pages_before = site_check.snapshot(check_urls, backend) if check_urls else []
    log_before = site_check.log_state(backend)
    commands_before = console_commands(backend, situation["lock"]) if is_require(plan) or is_raise(plan) else None
    tables_before = table_names(backend) if _needs_clean_database(plan) else None
    was_on = maintenance_enabled(backend)
    report["maintenance"]["before"] = was_on
    if maintenance and was_on is None:
        return {**report, "stage": "backup", "message": "The state of the maintenance mode could not be read, so "
                                                        "it cannot be switched on safely. Nothing was changed."}
    if files:  # the file table must be right before its hashes are thrown away by the migration
        step("filesync")
        try:
            backend.run(FILESYNC, timeout=INSTALL_TIMEOUT)
        except ContaoBackendError as e:
            return {**report, "stage": "filesync", "message": f"contao:filesync failed: {e}. Nothing else was changed."}
    step("backup")
    backup = update_backup.create(backend, backup_dir, backup_level)
    report["backup"] = backup
    if backup["status"] != "ok":
        return {**report, "stage": "backup", "message": f"Backup failed, nothing was changed: {backup.get('message')}"}
    # In the report from here on, so that a broken connection does not lose it.
    back = report["wayBack"] = way_back(session, backup, composer, plan)

    # 4. only composer.lock is written
    step("resolve")
    resolved = backend.run_raw(_resolve_command(composer, plan), timeout=NO_INSTALL_TIMEOUT, check=False)
    done = contao_remove.resolved(resolved, plan["package"]) if is_remove(plan) else resolved["returncode"] == 0
    differences = _differences(backend, composer, plan, backup) if done else []
    if not done or differences:
        d = shlex.quote(backup["dir"])
        backend.run_raw(f"cp {d}/composer.lock composer.lock && cp {d}/composer.json composer.json", check=False)
        restored = locked_now(backend)
        ok = restored is not None and resolver.locked_versions(restored) == plan["lockedBefore"]
        return {**report, "stage": "resolve", "wayBack": back, "differences": differences, "lockKept": not ok,
                "composer": resolved["stdout"][-3000:],
                "message": ("Composer did not resolve to the plan; " if differences else
                            f"composer {'remove' if is_remove(plan) else 'require' if _uses_require(plan) else 'update'} failed; ")
                           + ("composer.lock was put back from the backup. vendor/ and the database were not "
                              "touched." if ok else "putting composer.lock back did not succeed: composer.json and "
                              "composer.lock may not match the installed vendor/. The lock stays until the code is "
                              f"back (see wayBack), then `{_cli(session)} contao update --release-lock`.")}

    # 5. maintenance, install, migrate, cache
    turn_on = maintenance and was_on is False
    if turn_on:
        step("maintenance-on")
        backend.run("contao:maintenance-mode enable")
        report["maintenance"]["turnedOn"] = True

    def failed(stage, message, **extra):
        on = maintenance_enabled(backend)
        report["maintenance"]["after"] = on
        if on is None:
            note = " Whether the maintenance mode is on could not be read; check it."
        elif on:
            note = (f" The maintenance mode is still ON; turn it off once the site works: "
                    f"`{_cli(session)} contao maintenance disable`.")
        else:
            note = " The maintenance mode is off: the site is served as it is now."
        return {**report, "stage": stage, "wayBack": back, **extra, "message": message + note}

    step("install")
    installed = backend.run_raw(f"{composer} install --no-interaction --no-ansi 2>&1",
                                timeout=INSTALL_TIMEOUT, check=False)
    if installed["returncode"] != 0:
        return failed("install", "composer install failed.", composer=installed["stdout"][-3000:])
    php = shlex.quote(backend.php_path)
    if is_raise(plan):  # before it starts: a broken connection must not leave the way back without the database
        report["wayBack"] = way_back(session, backup, composer, plan, php, True)
    step("migrate")
    migrate = run_migrations(backend, tables=True) if _uses_require(plan) else run_migrations(backend)
    report["migrate"] = migrate
    if is_jump(plan):
        new = _new_tables(tables_before, table_names(backend))
        back = report["wayBack"] = way_back(session, backup, composer, plan, php, True, new)
    if is_raise(plan):
        touched = any(migrate.get(k) for k in ("error", "unreadable", "migrations", "schemaChanges", "backup"))
        new = _new_tables(tables_before, table_names(backend)) if touched else None
        back = report["wayBack"] = way_back(session, backup, composer, plan, php, bool(touched), new)
    if "error" in migrate:
        return failed("migrate", f"contao:migrate failed: {migrate['error']}.")
    if is_remove(plan) and plan.get("dropData"):
        # Named before it starts: a broken connection must not leave the way back without the database.
        without = back
        back = report["wayBack"] = way_back(session, backup, composer, plan, shlex.quote(backend.php_path), dropping=True)
        step("drop")
        report["dropData"] = contao_remove.drop_data(backend, plan["drops"])
        if "error" in report["dropData"]:
            return failed("drop", f"Deleting the extension's data failed: {report['dropData']['error']}.")
        if "kept" in report["dropData"]:
            back = report["wayBack"] = without
    if files:
        step("filesync-after")
        try:
            backend.run(FILESYNC, timeout=INSTALL_TIMEOUT)
        except ContaoBackendError as e:
            return failed("filesync", f"contao:filesync failed after the migration: {e}.")
    step("cache")
    try:
        backend.run("cache:clear --env=prod", timeout=INSTALL_TIMEOUT)
    except ContaoBackendError as e:
        return failed("cache", f"Clearing the cache failed: {e}.")
    if turn_on:
        step("maintenance-off")
        backend.run("contao:maintenance-mode disable")
    report["maintenance"]["after"] = maintenance_enabled(backend)

    # 6. checked again
    step("verify")
    after = contao_update.read_situation(backend)
    report["changes"] = plan["changes"]
    report["lockCheck"] = lock_matches_plan(after["lock"], plan)
    if after["findings"] is None:
        report["fixes"] = report["remaining"] = None  # audit unreadable: unknown, never "all fixed"
    else:
        still_open = {e.get("id") for entries in after["findings"].values() for e in entries}
        report["fixes"] = [f for f in plan.get("fixes") or [] if f.get("id") not in still_open]
        report["remaining"] = [{"package": p, **e} for p, entries in after["findings"].items() for e in entries]
    report["audit"] = None if after["findings"] is None else sum(len(v) for v in after["findings"].values())
    pages_after = site_check.snapshot(check_urls, backend) if check_urls else []
    report["siteCheck"] = site_check.compare(pages_before, pages_after) if check_urls else {
        "worse": [], "notChecked": [], "changed": [], "message": "No pages to check were given."}
    report["siteCheck"]["pages"] = pages_after
    report["newLogErrors"] = site_check.new_errors(
        log_before, site_check.log_state(backend), contao_remove.SHOWS_NOTHING if is_remove(plan) else None)
    report["pendingMigrations"] = after["pendingMigrations"]
    report["wayBack"] = back

    if is_require(plan):
        report["package"] = plan["package"]
        report["constraint"] = plan["constraint"]
    if is_raise(plan):
        report["raised"] = plan["raised"]
    if is_require(plan) or is_raise(plan):
        commands_after = console_commands(backend, after["lock"])
        report["newCommands"] = None if commands_before is None or commands_after is None else sorted(
            commands_after - commands_before)

    if is_remove(plan):
        report.update({k: plan[k] for k in ("package", "usage", "data", "drops")})

    if is_jump(plan):
        core = next(c for c in plan["changes"] if c["package"] == resolver.CORE)
        report.update({"from": core["from"], "to": core["to"], "followUp": plan.get("followUp")})

    problems = []
    if report["lockCheck"]:
        problems.append("composer.lock does not match the plan: " + "; ".join(report["lockCheck"]))
    if report["siteCheck"]["worse"]:
        problems.append("pages got worse: " + ", ".join(w["url"] for w in report["siteCheck"]["worse"]))
    if report["newLogErrors"]:
        problems.append(f"{len(report['newLogErrors'])} new kind(s) of error in the prod log")
    kept = (report.get("dropData") or {}).get("kept")
    if kept:
        problems.append(f"the extension's data was kept. {kept.rstrip('.')}")
    report["status"] = "error" if report["lockCheck"] else (
        "warning" if report["siteCheck"]["worse"] or report["newLogErrors"] or kept else "ok")
    done = f"{plan['package']} {'removed' if is_remove(plan) else 'installed'}." if is_require(plan) or is_remove(plan) else (
        f"Contao moved from {report['from']} to {report['to']}." if is_jump(plan) else
        "Raised: " + ", ".join(f"{r['package']} {r['from']} -> {r['to']}" for r in plan["raised"]) + "." if is_raise(plan)
        else "Update carried out.")
    report["message"] = done + (" Check: " + "; ".join(problems) + "." if problems else "")
    if is_jump(plan) and report["siteCheck"]["worse"]:
        report.update(status="error", stage="pages")
        report["message"] += _hide_again(backend, session) if turn_on else ""
        report["maintenance"]["after"] = maintenance_enabled(backend)
    return report
