"""`contao remove`: plan the removal of one Contao extension (v1.26.0).

Like `contao require`: planned and shown first, and only that plan is ever carried out
(core/update_run.py). The plan says where the extension is still used and what it stores
(core/extension_probe.py).

Composer needs watching here. Asked to remove a package that composer.json does not name, or
that another package still needs, it updates everything else instead and reports success.
Both are refused before Composer is asked, and a plan holds removals only.

Tables and columns stay unless `--drop-data` was part of the plan. Contao's own migration
deletes them then, and only when its list is still the planned one.
"""
import json
import shlex

from contao_ai_cli.cli.helpers import CORE_BUNDLE
from contao_ai_cli.core import extension_probe, package_info, resolver
from contao_ai_cli.core.contao_update import DRY_RUN_TIMEOUT, not_reloadable, plan_id, read_situation
from contao_ai_cli.utils.contao_backend import ContaoBackendError

KIND = "remove"
FLAGS = ("--no-update-with-dependencies",)
# Contao itself, and the bundle this CLI works through.
KEPT = {resolver.CORE: "Contao itself", "contao/manager-bundle": "Contao itself", resolver.CONFLICTS: "part of Contao",
        CORE_BUNDLE: "what this CLI works through"}
DROP_TIMEOUT = 600
# What Contao logs for an element, module or form field whose type is gone. The page answers 200 all the same.
SHOWS_NOTHING = r'(Module|Content element|Form) class "[^"]*"( \([^)]*\))? does not exist'
BLIND_SPOTS = ("Insert tags and links in texts, and use from other extensions' tables, are not looked for; ask the user "
               "whether there are any.")

# Where composer.json names the package, and which installed packages need it.
_NEEDED_PHP = (
    '$p=$argv[1]; $j=json_decode(file_get_contents("composer.json"),true); $l=json_decode(file_get_contents("composer.lock"),true);'
    ' if(!is_array($j)||!is_array($l)){echo "{}"; exit;} $n=[];'
    ' foreach(array_merge($l["packages"]??[],$l["packages-dev"]??[]) as $q) if(isset($q["require"][$p])) $n[]=$q["name"];'
    ' echo json_encode(["root"=>isset($j["require"][$p]),"dev"=>isset($j["require-dev"][$p]),"neededBy"=>$n]);'
)


def remove_command(composer: str, package: str, mode: str) -> str:
    return f"{composer} remove {shlex.quote(package)} {' '.join(FLAGS)} {mode} --no-interaction --no-ansi 2>&1"


def dry_run(backend, composer: str, package: str) -> dict:
    return backend.run_raw(remove_command(composer, package, "--dry-run"), timeout=DRY_RUN_TIMEOUT, check=False)


def resolved(result: dict, package: str) -> bool:
    """Whether `composer remove --no-install` got through.

    Composer looks into vendor/ afterwards, finds the package there because nothing was to be
    installed, and ends with exit 2. composer.json and composer.lock are checked in any case.
    """
    return result["returncode"] == 0 or f"Removal failed, {package} is still present" in result["stdout"]


def _needed(backend, package: str) -> dict | None:
    out = backend.run_raw(f"{shlex.quote(backend.php_path)} -r '{_NEEDED_PHP}' {shlex.quote(package)}", check=False)["stdout"]
    try:
        value = json.loads(out[out.find("{"):])
        return value if isinstance(value["neededBy"], list) else None
    except (ValueError, KeyError, TypeError):
        return None


def id_items(plan: dict) -> list[str]:
    """What makes the plan this plan, besides lock and changes: an edited one no longer matches its id."""
    return [KIND, plan["package"], f"drop={bool(plan.get('dropData'))}", f"ignore={bool(plan.get('ignoreUsage'))}",
            *plan["drops"], json.dumps([plan[k] for k in ("usage", "data", "seen", "code", "templates")], sort_keys=True)]


def usage_text(entry: dict) -> str:
    text = f"{entry['table']} {entry['id']} ({entry['type']})" + (f" {entry['name']!r}" if entry.get("name") else "")
    where = [f"{word} {', '.join(map(str, entry[key]))}" for word, key in
             (("in layout", "layouts"), ("in element", "elements")) if entry.get(key)]
    return text + (f", {'; '.join(where)}" if where else "")


def build_plan(backend, package: str, drop_data: bool = False, ignore_usage: bool = False, situation: dict | None = None,
               probe=extension_probe.probe) -> dict:
    """The plan to remove `package`. Changes nothing on the site."""
    base = {"kind": KIND, "executable": False, "package": package}

    def refuse(reason, message, **extra):
        return {**base, "status": "error", "code": 1, "reason": reason, "message": message, **extra}

    if not package_info.is_package_name(package or ""):
        return refuse("bad-name", f"{package!r} is not a package name; it reads vendor/package, without a version.")
    if package in KEPT:
        return refuse("not-removable", f"{package} is {KEPT[package]} and cannot be removed here.")

    situation = situation or read_situation(backend)
    lock, composer = situation["lock"], situation["composer"]
    base.update(via=situation["via"], lockHash=situation["lockHash"],
                requirements={"php": situation["php"], "composer": situation["composerVersion"]})
    if lock is None:
        return refuse("no-lock", "composer.lock could not be read; nothing to plan.")
    if package not in resolver.locked_versions(lock):
        return refuse("not-installed", f"{package} is not installed.")
    needed = _needed(backend, package)
    if needed is None:
        return refuse("unreadable", "composer.json and composer.lock could not be read together; nothing to plan.")
    if needed["neededBy"]:
        names = ", ".join(needed["neededBy"])
        return refuse("still-needed", f"{package} is needed by {names}. Remove that first, if the user wants it gone.",
                      neededBy=needed["neededBy"])
    if not needed["root"]:
        return refuse("not-required", f"composer.json does not name {package} under `require`"
                                      + (", only under `require-dev`" if needed.get("dev") else "")
                                      + "; there is nothing contao remove could take out.")
    type_ = resolver.locked_types(lock).get(package)
    if type_ not in resolver.CONTAO_TYPES:
        return refuse("not-an-extension", f"{package} is of type {type_!r}, not a Contao extension; contao remove takes out "
                                          f"those only. Any other package goes through Composer: {composer} remove {package}")

    answer = dry_run(backend, composer, package)
    text = answer["stdout"]
    # The rest of the dry run may list every package of a site whose vendor/ is not installed.
    changes = resolver.planned_changes(text)
    if resolver.out_of_memory(text):
        return refuse("out-of-memory", "Composer ran out of memory on the server; raise PHP's memory_limit for the CLI.")
    if answer["returncode"] != 0 or resolver.unresolved(text) or package not in {c["package"] for c in changes}:
        return refuse("unresolved", f"Composer cannot remove {package}.", composer=text[-3000:])
    others = [c for c in changes if c["action"] != "remove"]
    if others:
        moved = ", ".join(f"{c['package']} {c['from'] or ''} -> {c['to']}" for c in others[:5])
        return refuse("moves-too-much", f"Removing {package} would also change other packages ({moved}"
                                        f"{', ...' if len(others) > 5 else ''}); that is not a removal.", changes=changes)

    try:
        found = probe(backend, [c["package"] for c in changes])
    except extension_probe.ProbeError as e:
        return refuse(e.reason, str(e), changes=changes)

    details = {k: found[k] for k in ("types", "commands", "usage", "data", "drops", "code", "templates")}
    details.update(changes=changes, list=[package], seen=found["seen"], dropData=drop_data, ignoreUsage=ignore_usage)
    if drop_data and not found["seen"]:
        return refuse("data-unknown", f"Contao does not show what {package} brings, so its tables cannot be told apart from "
                                      "others. Plan without --drop-data.", **details)
    if drop_data and found["pendingDrops"]:
        return refuse("other-data-pending", "Contao already lists other tables or columns for deletion; --drop-data would take "
                                            "them along. Decide on those first: " + "; ".join(found["pendingDrops"]),
                      pendingDrops=found["pendingDrops"], **details)
    if not ignore_usage and (found["usage"] or not found["seen"]):
        message = (f"{package} is still used in {len(found['usage'])} place(s); they would silently show nothing, and pages of "
                   "its types would be gone. " + ("A page that needs one of the chosen templates would answer 500. "
                                                  if any(u["type"].startswith("template ") for u in found["usage"]) else "")
                   + "Change them first, or plan with --ignore-usage to leave them behind."
                   if found["usage"] else
                   f"Contao does not show what {package} brings, so where it is used is unknown. Check that with the user, "
                   "then plan with --ignore-usage.")
        return refuse("in-use" if found["usage"] else "usage-unknown", message, **details)

    notes = [BLIND_SPOTS]
    if found["code"]:
        notes.append("Project files that name its classes, and may break: " + ", ".join(found["code"]))
    if found["templates"]:
        notes.append("Own templates with the name of one of its templates: " + ", ".join(found["templates"]))
    if found["drops"] and not drop_data:
        notes.append("Its tables and columns stay in the database; --drop-data plans to delete them. A later jump to "
                     "Contao 6 does not convert the texts in them.")
    if drop_data and found["data"]["inside"]:
        inside = ", ".join(f"{n} inside {t}" for t, n in found["data"]["inside"].items())
        notes.append(f"Content elements stay behind in tl_content without a parent: {inside}.")
    remaining = [{"package": p, **e} for p, entries in (situation["findings"] or {}).items() for e in entries]
    plan = {**base, **details, "status": "ok", "executable": True, "notes": notes, "branchChanges": [], "fixes": [],
            "remaining": remaining, "blocked": [], "rounds": [], "pendingMigrations": situation["pendingMigrations"],
            "notReloadable": not_reloadable(lock)}
    return {**plan, "id": plan_id(plan["lockHash"], id_items(plan), False, changes)}


def changed_since(plan: dict, found: dict) -> str | None:
    """Why the plan no longer describes the site; None when it does."""
    known = {extension_probe.usage_key(u): u for u in plan["usage"]}

    def more(now):
        then = known.get(extension_probe.usage_key(now))
        return then is None or then["type"] != now["type"] or any(
            set(now.get(k) or []) - set(then.get(k) or []) for k in ("layouts", "elements"))

    new = [u for u in found["usage"] if more(u)]
    if new:
        return "The extension is used in more places, or in another way, than the plan says: " + "; ".join(map(usage_text, new))
    if found["seen"] != plan["seen"]:
        return "Contao now shows something else of the extension than for the plan."
    if plan.get("dropData") and (sorted(found["drops"]) != sorted(plan["drops"]) or found["pendingDrops"]):
        return "What Contao would delete is no longer what the plan says."
    return None


def drop_data(backend, planned: list[str]) -> dict:
    """Let Contao delete exactly `planned`: `{dropped: [...]}`, `{kept: reason}`, or `{error: ...}` when it failed halfway."""
    base = f"{shlex.quote(backend.php_path)} bin/console contao:migrate --with-deletes --schema-only --no-interaction --format=ndjson"

    def events(command):
        result = backend.run_raw(command, timeout=DROP_TIMEOUT, check=False)
        out = []
        for line in result["stdout"].splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                out.append(event)
        return result["returncode"], out

    _, listed = events(base + " --dry-run")
    pending = next((e for e in listed if e.get("type") == "schema-pending"), None)
    digest = str((pending or {}).get("hash") or "")
    if pending is None or not digest.isalnum():
        return {"kept": "Contao did not say what it would delete."}
    commands = pending.get("commands") or []
    # The migration before this one leaves tables and columns alone, but drops an index itself.
    gone = [c for c in planned if c not in commands and not c.startswith("DROP INDEX ")]
    if gone or any(c not in planned for c in commands):
        return {"kept": "Contao's list is not the planned one: " + "; ".join(commands or ["nothing"])}
    if not commands:
        return {"dropped": []}
    code, ran = events(f"{base} --hash={digest}")
    done = [e.get("command") for e in ran if e.get("type") == "schema-result" and e.get("isSuccessful")]
    if code != 0 or set(done) != set(commands):
        why = [str(e.get("message")) for e in ran if e.get("message") and not e.get("isSuccessful")]
        return {"error": "; ".join(why) or f"exit {code}", "dropped": done}
    return {"dropped": done}


# --- after resolving, before anything is uninstalled ---------------------------------------------


def json_differences(backend, backup_dir: str, package: str, compare) -> list[str]:
    """[] when the line of `package` is the only change in composer.json. `compare`: contao_require.compare_json."""
    diff = compare(backend, backup_dir)
    if diff is None:
        return ["composer.json could not be compared with the backup"]
    problems = [f"composer.json: {k} changed, not in the plan" for k in diff["other"]]
    if package in diff["now"] or package not in diff["require"]:
        problems.append(f"composer.json still requires {package}")
    return problems + [f"composer.json: requirement of {k} changed, not in the plan" for k in diff["require"] if k != package]


def probe_again(backend, plan: dict) -> str | None:
    """The same question as for the plan, right before the run; the reason to stop, or None."""
    try:
        return changed_since(plan, extension_probe.probe(backend, [c["package"] for c in plan["changes"]]))
    except (extension_probe.ProbeError, ContaoBackendError) as e:
        return f"What belongs to the extension could not be read again: {e}"
