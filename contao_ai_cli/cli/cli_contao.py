"""
contao group — Contao core operations.
"""
from pathlib import Path

import click

from contao_ai_cli.core import (contao_jump, contao_ops, contao_raise, contao_remove, contao_require, contao_update, dca_schema,
                                manager as manager_mod, session as session_mod, site_check, update_backup, update_run)
from contao_ai_cli.core.status import cli_prefix
from contao_ai_cli.utils.contao_backend import ContaoBackendError
from .cli_health import _session_name as _session_arg
from .helpers import _get_backend, _output


@click.group("contao")
def contao_group():
    """Contao core operations."""


@contao_group.command("migrate")
@click.option("--dry-run", is_flag=True)
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def migrate(ctx, dry_run, as_json):
    """Run database migrations."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.migrate(b, dry_run), as_json or ctx.obj.get("as_json"))


@contao_group.command("install")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def install(ctx, as_json):
    """Install required Contao directories."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.install(b), as_json or ctx.obj.get("as_json"))


@contao_group.command("symlinks")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def symlinks(ctx, as_json):
    """Symlink public resources."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.symlinks(b), as_json or ctx.obj.get("as_json"))


@contao_group.command("filesync")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def filesync(ctx, as_json):
    """Synchronize DBAFS with virtual filesystem."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.filesync(b), as_json or ctx.obj.get("as_json"))


@contao_group.command("cron")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def cron_run(ctx, as_json):
    """Run cron jobs."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.cron_run(b), as_json or ctx.obj.get("as_json"))


@contao_group.command("cron-list")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def cron_list(ctx, as_json):
    """List available cron jobs."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.cron_list(b), as_json or ctx.obj.get("as_json"))


@contao_group.command("maintenance")
@click.argument("action", type=click.Choice(["enable", "disable", "status"]))
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def maintenance(ctx, action, as_json):
    """Manage maintenance mode (enable/disable/status)."""
    b = _get_backend(ctx.obj.get("session"))
    if action == "enable":
        _output(contao_ops.maintenance_enable(b), as_json or ctx.obj.get("as_json"))
    elif action == "disable":
        _output(contao_ops.maintenance_disable(b), as_json or ctx.obj.get("as_json"))
    else:
        _output(contao_ops.maintenance_status(b), as_json or ctx.obj.get("as_json"))


@contao_group.command("resize-images")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def resize_images(ctx, as_json):
    """Resize deferred images."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.resize_images(b), as_json or ctx.obj.get("as_json"))


@contao_group.command("crawl")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def crawl(ctx, as_json):
    """Crawl the website (rebuild search index)."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.crawl(b), as_json or ctx.obj.get("as_json"))


@contao_group.command("automator")
@click.argument("task", default="")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def automator(ctx, task, as_json):
    """Run contao:automator tasks. TASK is optional (runs all if omitted)."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.automator(b, task), as_json or ctx.obj.get("as_json"))


def _scope_option(ctx, param, value):
    scopes = [s.strip() for s in (value or "").split(",") if s.strip()]
    bad = [s for s in scopes if s not in contao_update.SCOPES]
    if bad:
        raise click.BadParameter(f"unknown scope {', '.join(bad)}; known: {', '.join(contao_update.SCOPES)}")
    return set(scopes)


def _plan_text(plan: dict) -> str:
    """The plan as a person reads it; --json carries every field."""
    if plan.get("status") == "error":
        extra = [f"  blocked {b['package']}: {b['message']}" for b in plan.get("blocked") or []] + _follow_up_text(plan) \
            if update_run.is_jump(plan) else _removal_text(plan) if plan.get("usage") else []
        return "\n".join([f"[ERROR] {plan.get('message')}", *extra]) + (
            f"\n\n{plan['composer']}" if plan.get("composer") else "")
    if "available" in plan:
        return "\n".join(_available_text(plan))
    if "id" not in plan:
        lines = [plan.get("message", "")]
        sec, contao = plan.get("security"), plan.get("contao") or {}
        lines.append("security: " + ("not readable" if sec is None else
                                     f"{sec['findings']} finding(s) in {', '.join(sec['packages'])}"
                                     if sec["findings"] else "no known vulnerabilities"))
        lines.append(f"contao: {contao.get('installed')} (newest patch {contao.get('latestPatch') or 'unknown'})")
        return "\n".join(lines)
    lines = [f"Plan {plan['id']} via {plan['via']}" + (", with dependencies" if plan.get("withDependencies") else "")]
    if update_run.is_require(plan):
        lines += _extension_text(plan)
    elif update_run.is_jump(plan):
        lines += _jump_text(plan)
    elif update_run.is_raise(plan):
        lines += _raise_text(plan)
    elif update_run.is_remove(plan):
        lines += [f"composer remove {plan['package']}", *_removal_text(plan)]
    elif plan["list"]:  # a bare "composer update" would read as: update everything
        lines.append("composer update " + " ".join(plan["list"]))
    for c in plan["changes"]:
        lines.append(f"  {c['action']:<9} {c['package']} {c['from'] or ''} -> {c['to'] or ''}")
    for m in plan.get("branchChanges") or []:
        lines.append(f"  branch change {m['package']} {m['from']} -> {m['to']}")
    if not plan["changes"]:
        lines.append("  (no changes)")
    lines.append(f"fixes: {len(plan['fixes'])}, remaining: {len(plan['remaining'])}")
    for b in plan["blocked"]:
        lines.append(f"  blocked {b['package']}: {b['message']}")
    for n in plan.get("newerBranches") or []:
        lines.append(f"newer branch of {n['package']}: {', '.join(n['branches'])} ({n['command']})")
    if plan.get("notReloadable"):
        lines.append("not from Packagist: " + ", ".join(plan["notReloadable"]))
    if plan.get("managerUpdate"):
        lines.append(plan["managerUpdate"]["message"])
    if plan.get("message"):
        lines.append(plan["message"])
    return "\n".join(lines)


def _jump_text(plan: dict) -> list[str]:
    lines = [f"Contao {plan['from']} -> {plan['target']}"]
    lines += [f"  composer.json: {r['package']} {r['from'] or '(new)'} -> {r['to']}" for r in plan["require"]]
    return lines + [f"  note: {n}" for n in plan["notes"]] + _follow_up_text(plan)


def _raise_text(plan: dict) -> list[str]:
    lines = [f"  composer.json: {r['package']} {r['constraintFrom']} -> {r['constraintTo']}" for r in plan["raised"]]
    return lines + [f"  note: {n}" for n in plan["notes"]]


def _available_text(plan: dict) -> list[str]:
    lines = [plan["message"]]
    for entry in plan["available"]:
        lines.append(f"{entry['package']} {entry['installed']} (composer.json: {entry['constraint']})")
        lines += [f"  {b['newest']:<10} {b['command']}" + ("   may break: read the changelog" if b["breaking"] else "")
                  for b in entry["branches"] or []]
    return lines


def _follow_up_text(plan: dict) -> list[str]:
    todo = plan.get("followUp")
    if not todo:
        return []
    lines = [f"  own .html5 template, no effect in the new version: {t}" for t in todo["html5"]]
    lines += [f"  Twig template with a name the new version drops: {t}" for t in todo["twig"]]
    return lines + [f"  what changes for templates and own code ({todo['phpFiles']} PHP files here): {todo['upgradeNotes']}"]


def _removal_text(plan: dict) -> list[str]:
    """Where the extension is used, and what it stores."""
    lines = [f"  used: {contao_remove.usage_text(u)}" for u in plan["usage"]]
    fate = "deleted" if plan["dropData"] else "stays"
    lines += [f"  data, {fate}: table {t} ({n} rows)" for t, n in plan["data"]["tables"].items()]
    for table, columns in plan["data"]["columns"].items():
        filled = ", ".join(f"{c} ({n} filled)" if n else c for c, n in columns.items())
        lines.append(f"  data, {fate}: {table}: {filled}")
    # Contao's normal migration drops an index, whether the data stays or not.
    lines += [f"  index, deleted: {d}" for d in plan["drops"] if d.startswith("DROP INDEX ")]
    return lines + [f"  note: {n}" for n in plan.get("notes") or []]


def _extension_text(plan: dict) -> list[str]:
    info = plan["info"]
    lines = [f"composer require {plan['list'][0]}"]
    if info.get("description"):
        lines.append(f"  {info['description']}")
    lines.append(f"  source: {info.get('source') or 'unknown'}, licence: {', '.join(info.get('license') or []) or 'unknown'}, "
                 f"released: {(info.get('released') or 'unknown')[:10]}")
    return lines + [f"  note: {n}" for n in plan["notes"]]


@contao_group.command("update")
@click.option("--scope", callback=_scope_option, default="",
              help="What to update: security, contao, or both (security,contao)")
@click.option("--package", "packages", multiple=True, help="Update exactly this installed package (repeatable)")
@click.option("--allow-minor", "allow_minor", multiple=True,
              help="Let this package move to the next minor branch that fixes its vulnerability (repeatable, never saved)")
@click.option("--to", "to", metavar="X.Y", help="Plan the jump of Contao to this newer branch, such as 5.7")
@click.option("--with", "with_", multiple=True, metavar="VENDOR/PACKAGE[:CONSTRAINT]",
              help="With --to: raise this extension in the same plan (repeatable)")
@click.option("--raise", "raise_", multiple=True, metavar="VENDOR/PACKAGE[:CONSTRAINT]",
              help="Plan to raise this installed extension to a newer branch, such as acme/gallery:^3.2 (repeatable); "
                   "without a constraint: list the newer branches")
@click.option("--ignore-html5", is_flag=True,
              help="With --to: plan the jump although own .html5 templates stop working")
@click.option("--with-dependencies", is_flag=True,
              help="Let dependencies move to their newest allowed version too, as the Contao Manager does")
@click.option("--plan", "plan_id", help="Carry out this plan (shows what would happen unless --yes)")
@click.option("--yes", is_flag=True, help="With --plan: really carry it out")
@click.option("--backup-dir", help="Folder on the server for the backup (outside the public folder)")
@click.option("--backup-level", type=click.Choice(update_backup.LEVELS), default=None,
              help="basic (database, composer.json/.lock), extended (+templates, config, src, contao), full (+files)")
@click.option("--check-url", "check_urls", multiple=True,
              help="Page to check before and after (repeatable); default: the domains of the root pages")
@click.option("--maintenance/--no-maintenance", default=None,
              help="Switch the maintenance mode on during the update (default: on)")
@click.option("--save", is_flag=True,
              help="Save --scope, --backup-dir, --backup-level, --check-url and --maintenance for this site")
@click.option("--release-lock", is_flag=True,
              help="Remove the lock of a cut-off run (only once you are sure nothing runs)")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def update(ctx, scope, packages, allow_minor, to, with_, raise_, ignore_html5, with_dependencies, plan_id, yes, backup_dir, backup_level, check_urls,
           maintenance, save, release_lock, as_json):
    """Plan an update of Contao and its packages, or carry out a plan with --plan ID --yes."""
    session_path = ctx.obj.get("session") or session_mod.DEFAULT_SESSION_FILE
    session = Path(session_path).stem
    as_json = as_json or ctx.obj.get("as_json")
    if to and (scope or packages or allow_minor or with_dependencies or save or plan_id or yes or release_lock):
        raise click.UsageError("--to plans a jump on its own; only --with and --ignore-html5 go with it. Carry the plan out "
                               "with --plan ID --yes.")
    if raise_ and (to or scope or packages or allow_minor or with_dependencies or save or plan_id or yes or release_lock):
        raise click.UsageError("--raise plans on its own. Carry the plan out with --plan ID --yes.")
    if not to and (with_ or ignore_html5):
        raise click.UsageError("--with and --ignore-html5 belong to --to X.Y.")
    given = {"scope": sorted(scope) or None, "backupDir": backup_dir, "backupLevel": backup_level,
             "checkUrls": list(check_urls) or None, "maintenance": maintenance}
    if save and allow_minor:
        _output({"status": "error", "message": "--allow-minor cannot be saved; name it in each call that plans with it."},
                as_json)
        ctx.exit(1)
    if save:
        try:
            saved = contao_update.save_settings(session_path, given)
        except ValueError as e:
            _output({"status": "error", "message": str(e)}, as_json)
            ctx.exit(1)
        _output({"status": "ok", "update": saved,
                 "message": "Saved. They fill in what a call leaves out; nothing runs because of them."}, as_json)
        return
    settings = contao_update.resolve_settings(contao_update.load_settings(session_path), given)
    b = _get_backend(session_path)
    if release_lock:
        update_run.release_lock(b)
        result = {"status": "ok", "message": "Lock removed."}
    elif plan_id:
        plan = contao_update.load_plan(plan_id)
        jump = bool(plan) and update_run.is_jump(plan)
        raising = bool(plan) and update_run.is_raise(plan)
        if (jump or raising) and not backup_level and settings["backupLevel"] == "basic":
            settings = {**settings, "backupLevel": "extended"}
        result = _carry_out(b, plan_id, yes, session, ctx.obj.get("session"), settings)
        if jump and yes and result.get("changes"):
            result.update(_after_jump(b, session_path, _session_arg(ctx.obj.get("session"))))
        if raising and yes and result.get("changes"):
            result.update(_after_install(b, result, session_path, _session_arg(ctx.obj.get("session"))))
    elif to:
        result = contao_jump.build_plan(b, to, with_=with_, ignore_html5=ignore_html5)
        if result["executable"]:
            contao_update.add_manager_hint(result, manager_mod.manager_state(b))
            result["planFile"] = contao_update.save_plan(result, session)
    elif raise_:
        result = contao_raise.build_plan(b, raise_)
        if result["executable"]:
            contao_update.add_manager_hint(result, manager_mod.manager_state(b))
            result["planFile"] = contao_update.save_plan(result, session)
    elif not settings["scope"] and not packages and not allow_minor:
        result = contao_update.situation_report(b)
    else:
        result = contao_update.build_plan(b, scope=set(settings["scope"]) if not packages or scope else set(),
                                          packages=packages, with_dependencies=with_dependencies,
                                          allow_minor=allow_minor)
        contao_update.add_manager_hint(result, manager_mod.manager_state(b))
        if result.get("executable"):
            result["planFile"] = contao_update.save_plan(result, session)
    _output(result if as_json or plan_id or release_lock else {"output": _plan_text(result)}, as_json)
    if result.get("status") == "error":
        ctx.exit(1)


@contao_group.command("require")
@click.argument("package", metavar="VENDOR/PACKAGE[:CONSTRAINT]")
@click.option("--plan", "plan_id", help="Carry out this plan for PACKAGE (shows what would happen unless --yes)")
@click.option("--yes", is_flag=True, help="With --plan: really carry it out")
@click.option("--backup-dir", help="Folder on the server for the backup (outside the public folder)")
@click.option("--backup-level", type=click.Choice(update_backup.LEVELS), default="extended", show_default=True,
              help="basic (database, composer.json/.lock), extended (+templates, config, src, contao), full (+files)")
@click.option("--check-url", "check_urls", multiple=True,
              help="Page to check before and after (repeatable); default: the domains of the root pages")
@click.option("--maintenance/--no-maintenance", default=None,
              help="Switch the maintenance mode on during the installation (default: on)")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def require(ctx, package, plan_id, yes, backup_dir, backup_level, check_urls, maintenance, as_json):
    """Plan the installation of one new Contao extension, or carry out a plan with --plan ID --yes."""
    session_path = ctx.obj.get("session") or session_mod.DEFAULT_SESSION_FILE
    session = Path(session_path).stem
    as_json = as_json or ctx.obj.get("as_json")
    if yes and not plan_id:
        raise click.UsageError("--yes needs --plan ID: plan first, show the plan, then carry out exactly that one.")
    given = {"backupDir": backup_dir, "backupLevel": backup_level, "checkUrls": list(check_urls) or None,
             "maintenance": maintenance}
    settings = contao_update.resolve_settings(contao_update.load_settings(session_path), given)
    b = _get_backend(session_path)
    if plan_id:
        problem = _wrong_package(contao_update.load_plan(plan_id), package)
        result = {"status": "error", "code": 1, "planId": plan_id, "message": problem} if problem else _carry_out(
            b, plan_id, yes, session, ctx.obj.get("session"), settings, contao_require.KIND)
        if yes and result.get("package"):
            result.update(_after_install(b, result, session_path, _session_arg(ctx.obj.get("session"))))
    else:
        result = contao_require.build_plan(b, package)
        if result["executable"]:
            contao_update.add_manager_hint(result, manager_mod.manager_state(b))
            result["planFile"] = contao_update.save_plan(result, session)
    _output(result if as_json or plan_id else {"output": _plan_text(result)}, as_json)
    if result.get("status") == "error":
        ctx.exit(1)


@contao_group.command("remove")
@click.argument("package", metavar="VENDOR/PACKAGE")
@click.option("--drop-data", is_flag=True, help="Plan to delete the extension's tables and columns too (default: they stay)")
@click.option("--ignore-usage", is_flag=True, help="Plan the removal although the extension is still used on the site")
@click.option("--plan", "plan_id", help="Carry out this plan for PACKAGE (shows what would happen unless --yes)")
@click.option("--yes", is_flag=True, help="With --plan: really carry it out")
@click.option("--backup-dir", help="Folder on the server for the backup (outside the public folder)")
@click.option("--backup-level", type=click.Choice(update_backup.LEVELS), default="extended", show_default=True,
              help="basic (database, composer.json/.lock), extended (+templates, config, src, contao), full (+files)")
@click.option("--check-url", "check_urls", multiple=True,
              help="Page to check before and after (repeatable); default: the domains of the root pages")
@click.option("--maintenance/--no-maintenance", default=None,
              help="Switch the maintenance mode on during the removal (default: on)")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def remove(ctx, package, drop_data, ignore_usage, plan_id, yes, backup_dir, backup_level, check_urls, maintenance, as_json):
    """Plan the removal of one Contao extension, or carry out a plan with --plan ID --yes."""
    session_path = ctx.obj.get("session") or session_mod.DEFAULT_SESSION_FILE
    session = Path(session_path).stem
    as_json = as_json or ctx.obj.get("as_json")
    if yes and not plan_id:
        raise click.UsageError("--yes needs --plan ID: plan first, show the plan, then carry out exactly that one.")
    if plan_id and (drop_data or ignore_usage):
        raise click.UsageError("--drop-data and --ignore-usage belong to the planning; a plan holds what was chosen then.")
    given = {"backupDir": backup_dir, "backupLevel": backup_level, "checkUrls": list(check_urls) or None,
             "maintenance": maintenance}
    settings = contao_update.resolve_settings(contao_update.load_settings(session_path), given)
    b = _get_backend(session_path)
    if plan_id:
        plan = contao_update.load_plan(plan_id)
        if plan and update_run.is_remove(plan) and plan["package"] != package:
            result = {"status": "error", "code": 1, "planId": plan_id,
                      "message": f"This plan removes {plan['package']}, not {package}. Nothing was changed."}
        else:
            result = _carry_out(b, plan_id, yes, session, ctx.obj.get("session"), settings, contao_remove.KIND)
        if yes and result.get("package"):
            result.update(_after_removal(b, result, session_path, _session_arg(ctx.obj.get("session"))))
    else:
        result = contao_remove.build_plan(b, package, drop_data=drop_data, ignore_usage=ignore_usage)
        if result["executable"]:
            contao_update.add_manager_hint(result, manager_mod.manager_state(b))
            result["planFile"] = contao_update.save_plan(result, session)
    _output(result if as_json or plan_id else {"output": _plan_text(result)}, as_json)
    if result.get("status") == "error":
        ctx.exit(1)


def _wrong_package(plan, spec) -> str | None:
    """The package is named again to carry a plan out: that is the confirmation of its exact name."""
    try:
        name, constraint = contao_require.parse_spec(spec)
    except ValueError as e:
        return str(e)
    if plan is None or not update_run.is_require(plan):
        return None  # check_plan has the message for these
    if name != plan["package"] or constraint not in (None, plan["constraint"]):
        return f"This plan installs {plan['list'][0]}, not {spec}. Nothing was changed."
    return None


def _refresh_schemas(b, tables, session_path) -> tuple[list[str], list[str]]:
    synced, failed = [], []
    for table in tables:
        try:
            dca_schema.sync_table(b, table, session_path)
            synced.append(table)
        except (ContaoBackendError, OSError, ValueError):
            failed.append(table)
    return synced, failed


def _after_jump(b, session_path, session_arg) -> dict:
    """A new Contao has other fields everywhere: read every cached schema again."""
    synced, failed = _refresh_schemas(b, dca_schema.cached_tables(session_path), session_path)
    return {"schemaSynced": synced, "nextSteps": [
        {"command": f"{cli_prefix(session_arg)} schema sync {t}", "optional": False,
         "reason": f"The cached schema of {t} is from the older Contao and could not be refreshed."} for t in failed]}


def _after_removal(b, result, session_path, session_arg) -> dict:
    """The extension's tables have no schema any more; other tables have fewer fields."""
    cached = set(dca_schema.cached_tables(session_path))
    gone = sorted(cached & set(result["data"]["tables"]))
    for table in gone:
        dca_schema.forget(table, session_path)
    synced, failed = _refresh_schemas(b, sorted(cached & set(result["data"]["columns"])), session_path)
    prefix = cli_prefix(session_arg)
    return {"schemaSynced": synced, "schemaForgotten": gone, "nextSteps": [
        {"command": f"{prefix} schema sync {t}", "optional": False,
         "reason": f"The extension's fields are gone from {t}; its cached schema could not be refreshed."} for t in failed]}


def _after_install(b, result, session_path, session_arg) -> dict:
    """Refresh the cached schema of changed tables, and say what is left to do."""
    changed = (result.get("migrate") or {}).get("tables", {}).get("changed", [])
    synced, failed = _refresh_schemas(
        b, [t for t in changed if dca_schema.load_schema(t, session_path) is not None], session_path)
    prefix = cli_prefix(session_arg)
    steps = [{"command": f"{prefix} schema sync {t}", "optional": False,
              "reason": f"The extension changed {t}; its cached schema could not be refreshed."} for t in failed]
    if result.get("newCommands"):
        steps.append({"command": f"{prefix} ext list", "optional": True,
                      "reason": "The extension brought console commands of its own."})
    return {"schemaSynced": synced, "nextSteps": steps}


def _carry_out(b, plan_id, yes, session, session_arg, settings, kind="update"):
    plan = contao_update.load_plan(plan_id)
    problem = update_run.check_plan(plan, session, kind)
    if problem:
        return {"status": "error", "code": 1, "planId": plan_id, "message": problem}
    backup_dir = settings["backupDir"]
    if not backup_dir:
        return {"status": "error", "code": 1, "planId": plan_id, "suggestedBackupDir": update_backup.suggest_location(b),
                "message": "No backup folder set; nothing starts without one. Ask the user where "
                           "backups of this site belong (outside the public folder), then pass --backup-dir "
                           + ("(`contao update --backup-dir ... --save` keeps it for this site)."
                              if kind != "update" else "(with --save to keep it for this site).")}
    options = {"backupDir": backup_dir, "backupLevel": settings["backupLevel"], "maintenance": settings["maintenance"]}
    urls = settings["checkUrls"] or site_check.default_urls(b)
    if not yes:
        return {**update_run.preview(plan, options), "checkUrls": urls}
    return update_run.execute(b, plan, backup_dir=backup_dir, backup_level=options["backupLevel"], check_urls=urls,
                              maintenance=options["maintenance"], session=_session_arg(session_arg))


@contao_group.command("setup")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def contao_setup(ctx, as_json):
    """Run post-install Contao setup."""
    b = _get_backend(ctx.obj.get("session"))
    _output(contao_ops.setup(b), as_json or ctx.obj.get("as_json"))
