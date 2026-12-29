"""`contao require`: plan the installation of one new Contao extension (v1.24.0).

Like `contao update`: the plan is built and shown first, nothing on the site changes, and
only that plan is ever carried out (core/update_run.py). One extension per plan, so the way
back stays clear.

Composer chooses the release: `composer require` takes the newest one that fits the site and
writes a constraint for it (`^3.2`), which is part of the plan because it ends up in
composer.json. First only new packages may come in. If that cannot be resolved, installed
dependencies may move, as few as possible -- never Contao itself, never Symfony to another
branch, and nothing is removed.
"""
import json
import shlex
from concurrent.futures import ThreadPoolExecutor

from contao_ai_cli.cli.helpers import BACKEND_BUNDLE, CORE_BUNDLE
from contao_ai_cli.core import package_info, resolver
from contao_ai_cli.core.contao_update import DRY_RUN_TIMEOUT, not_reloadable, plan_id, read_situation

KIND = "require"
MOVE_FLAGS = ("--update-with-dependencies", "--minimal-changes")
OUT_OF_MEMORY = ("Composer ran out of memory on the server while resolving. The Contao Manager resolves in the Contao "
                 "cloud and may get through; or raise PHP's memory_limit for the CLI.")
NO_MINIMAL_CHANGES = '"--minimal-changes" option does not exist'


def parse_spec(spec: str) -> tuple[str, str | None]:
    """"vendor/package" or "vendor/package:^2.0"; ValueError for anything else."""
    name, _, constraint = (spec or "").strip().partition(":")
    if not package_info.is_package_name(name):
        raise ValueError(f"{name!r} is not a package name; it reads vendor/package, all lower case.")
    if ":" in (spec or "") and not constraint.strip():
        raise ValueError(f"{spec!r} has an empty version constraint.")
    return name, constraint.strip() or None


def require_command(composer: str, requirement, flags, mode: str) -> str:
    """`requirement` is one "name:constraint" or a list of them; `mode` is --dry-run (planning, changes nothing) or --no-install (writes composer.json/.lock)."""
    extra = "".join(f" {f}" for f in flags or ())
    items = " ".join(shlex.quote(r) for r in ([requirement] if isinstance(requirement, str) else requirement))
    return f"{composer} require {items}{extra} {mode} --no-interaction --no-ansi 2>&1"


def dry_run(backend, composer: str, requirement, flags=()) -> dict:
    return backend.run_raw(require_command(composer, requirement, flags, "--dry-run"),
                           timeout=DRY_RUN_TIMEOUT, check=False)


def resolve(backend, composer: str, requirement) -> tuple[dict, dict, list[str]]:
    """(first answer, final answer, flags): the dry run with everything installed fixed, and only if that
    cannot be resolved once more with the dependencies free to move."""
    first = dry_run(backend, composer, requirement)
    if not resolver.unresolved(first["stdout"]):
        return first, first, []
    flags = list(MOVE_FLAGS)
    second = dry_run(backend, composer, requirement, flags)
    if NO_MINIMAL_CHANGES in second["stdout"]:  # Composer below 2.7
        flags = flags[:1]
        second = dry_run(backend, composer, requirement, flags)
    return first, second, flags


def allow_plugins(backend, composer: str):
    """`allow-plugins` as Composer sees it: a dict, a bool, or {} when nothing is set."""
    out = backend.run_raw(f"{composer} config allow-plugins --no-interaction 2>/dev/null", check=False)["stdout"]
    for line in reversed((out or "").strip().splitlines()):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, (dict, bool)):
            return value
        break
    return {}


def _type_on_server(backend, composer: str, package: str, version: str) -> str | None:
    """The package type from Composer itself: it also knows the site's private repositories."""
    out = backend.run_raw(f"{composer} show -a {shlex.quote(package)} {shlex.quote(version.split(' ')[0])}"
                          " --format=json --no-interaction 2>/dev/null", timeout=DRY_RUN_TIMEOUT, check=False)["stdout"]
    try:
        value = json.loads(out[out.find("{"):]).get("type")
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


def blocked_plugins(types: dict, allow) -> list[str]:
    """New Composer plugins without an entry in allow-plugins: `composer install` would stop at them."""
    return sorted(p for p, t in types.items() if t in resolver.PLUGIN_TYPES and not resolver.plugin_allowed(p, allow))


def plugin_message(names) -> str:
    commands = ", ".join(f"`composer config allow-plugins.{n} true`" for n in names)
    return (f"Composer plugin without permission: {', '.join(names)}. A plugin runs code during every Composer call, "
            f"so the user has to decide; once they agree, allow it in the project ({commands}) and plan again.")


def unsafe_moves(lock, changes) -> list[str]:
    """What an extension may not do to the packages already installed."""
    contao = set(resolver.contao_packages(lock)) - {resolver.CONFLICTS}
    problems = []
    for c in changes:
        if c["action"] == "remove":
            problems.append(f"it would remove {c['package']} {c['from']}")
        elif c["from"] and c["package"] in contao:
            problems.append(f"it would move Contao itself ({c['package']} {c['from']} -> {c['to']})")
        elif c["from"] and c["package"].startswith(("contao/", "symfony/")) \
                and resolver.branch_of(c["from"]) != resolver.branch_of(c["to"]):
            problems.append(f"it would move {c['package']} to another branch ({c['from']} -> {c['to']})")
    return problems


def check_new_packages(backend, composer: str, added, describe=package_info.describe) -> tuple[list[dict], dict | None]:
    """(what is known about each new package, why they may not come in -- None when they may)."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        infos = list(pool.map(lambda c: describe(c["package"], c["to"]), added))
    for i in infos:
        if not i["known"]:
            i["type"] = _type_on_server(backend, composer, i["package"], i["version"])
    untyped = [i["package"] for i in infos if not i["type"]]
    if untyped:
        return infos, {"reason": "unknown-type",
                       "message": f"Neither Packagist nor Composer on the server says what {', '.join(untyped)} is; it "
                                  f"could be a Composer plugin. Plan again later, or check the package's repository."}
    types = {i["package"]: i["type"] for i in infos}
    if not any(t in resolver.PLUGIN_TYPES for t in types.values()):
        return infos, None
    denied = blocked_plugins(types, allow_plugins(backend, composer))
    return infos, {"reason": "plugin-not-allowed", "message": plugin_message(denied), "plugins": denied} if denied else None


def build_plan(backend, spec: str, situation: dict | None = None, describe=package_info.describe) -> dict:
    """The plan to install `spec`. Changes nothing on the site."""
    base = {"kind": KIND, "executable": False}

    def refuse(reason, message, **extra):
        return {**base, "status": "error", "code": 1, "reason": reason, "message": message, **extra}

    try:
        package, constraint = parse_spec(spec)
    except ValueError as e:
        return refuse("bad-name", str(e))
    base["package"] = package
    for short, own in (("core", CORE_BUNDLE), ("backend", BACKEND_BUNDLE)):
        if package == own:
            return refuse("own-bundle", f"{package} is installed with `bundle install {short}`.")

    situation = situation or read_situation(backend)
    lock, composer = situation["lock"], situation["composer"]
    base.update(via=situation["via"], lockHash=situation["lockHash"],
                requirements={"php": situation["php"], "composer": situation["composerVersion"]})
    if lock is None:
        return refuse("no-lock", "composer.lock could not be read; nothing to plan.")
    versions = resolver.locked_versions(lock)
    if package in versions:
        return refuse("already-installed", f"{package} {versions[package]} is already installed (maybe as a dependency "
                                           f"of another package). To update it: contao update --package {package}; "
                                           f"for a newer branch: contao update --raise {package}",
                      installed=versions[package])

    requirement = f"{package}:{constraint}" if constraint else package
    first, answer, flags = resolve(backend, composer, requirement)
    text, failed = answer["stdout"], answer["returncode"] != 0
    if resolver.out_of_memory(text):
        return refuse("out-of-memory", OUT_OF_MEMORY)
    if failed or resolver.unresolved(text):
        # The first answer names the installed versions; the second one, free to move them, does not.
        why = resolver.require_refusal(first["stdout"], package) or resolver.require_refusal(text, package)
        start = first["stdout"].find("Problem")
        details = {"composer": first["stdout"][start if start >= 0 else 0:][:3000]}
        if why:
            return refuse(why["reason"], why["message"], **{k: v for k, v in why.items() if k not in ("reason", "message")},
                          **details)
        return refuse("unresolved", f"Composer cannot install {requirement} on this site.", **details)

    changes = resolver.planned_changes(text)
    target = next((c["to"] for c in changes if c["package"] == package), None)
    written = constraint or resolver.chosen_constraint(text, package)
    if not target or not written:
        return refuse("unreadable", f"Composer's answer names no release of {package} to install.", composer=text[-3000:])
    if resolver.is_unstable(target) and not (constraint and ("@" in constraint or resolver.is_unstable(constraint))):
        return refuse("unstable", f"Only {target} fits this site, which is not a stable release. If the user wants it "
                                  f"anyway, name it: {package}:{target.split(' ')[0]}", release=target)

    unsafe = unsafe_moves(lock, changes)
    if unsafe:
        return refuse("moves-too-much", f"{package} {target} cannot be installed on its own: {'; '.join(unsafe)}.",
                      changes=changes)

    info = describe(package, target)
    if not info["known"]:
        info["type"] = _type_on_server(backend, composer, package, target)
    if info["type"] not in resolver.CONTAO_TYPES:
        kind = f"of type {info['type']!r}" if info["type"] else "of unknown type"
        return refuse("not-an-extension", f"{package} is {kind}, not a Contao extension; contao require installs those "
                                          f"only. Any other package goes through Composer: {composer} require {package}",
                      info=info)
    added = [c for c in changes if c["action"] == "install" and c["package"] != package and c["package"] not in versions]
    alongside, denied = check_new_packages(backend, composer, added, describe)
    if denied:
        return refuse(denied.pop("reason"), denied.pop("message"), **denied)

    notes = []
    if not info["known"]:
        notes.append(f"{package} is not on Packagist; source, licence and age are unknown.")
    if info.get("abandoned"):
        notes.append(f"{package} is abandoned" + (f"; its author suggests {info['abandoned']} instead."
                                                  if isinstance(info["abandoned"], str) else "."))
    if info["known"] and info["type"] == "contao-bundle" and not info["managerPlugin"]:
        notes.append(f"{package} has no Contao Manager plugin: Contao does not load the bundle on its own.")
    unknown = [i["package"] for i in alongside if not i["known"]]
    if unknown:
        notes.append("Not on Packagist, so nothing is known about: " + ", ".join(unknown))

    items = [f"{package}:{written}"]
    remaining = [{"package": p, **e} for p, entries in (situation["findings"] or {}).items() for e in entries]
    return {**base, "status": "ok", "executable": True, "constraint": written, "list": items, "requireFlags": flags,
            "id": plan_id(situation["lockHash"], [KIND, *items, *flags], False, changes),
            "changes": changes, "info": info, "alongside": alongside, "notes": notes,
            "branchChanges": [{"package": c["package"], "from": resolver.branch_of(c["from"]),
                               "to": resolver.branch_of(c["to"]), "fix": None}
                              for c in changes if c["from"] and c["to"]
                              and resolver.branch_of(c["from"]) != resolver.branch_of(c["to"])],
            "fixes": [], "remaining": remaining, "blocked": [], "rounds": [],
            "pendingMigrations": situation["pendingMigrations"], "notReloadable": not_reloadable(lock)}


# --- after resolving, before anything is installed ----------------------------------------------

# Compares composer.json with the copy in the backup: anything but the planned lines is a difference.
_JSON_DIFF_PHP = (
    '$a=json_decode(file_get_contents($argv[1]),true); $b=json_decode(file_get_contents("composer.json"),true);'
    ' if(!is_array($a)||!is_array($b)){echo json_encode(["error"=>"unreadable"]); exit;}'
    ' $d=[]; foreach(array_unique(array_merge(array_keys($a),array_keys($b))) as $k)'
    ' if($k!=="require" && (($a[$k]??null)!==($b[$k]??null) || isset($a[$k])!==isset($b[$k]))) $d[]=(string)$k;'
    ' $r=[]; $x=$a["require"]??[]; $y=$b["require"]??[];'
    ' foreach(array_unique(array_merge(array_keys($x),array_keys($y))) as $k)'
    ' if(($x[$k]??null)!==($y[$k]??null)) $r[$k]=$y[$k]??null;'
    ' echo json_encode(["other"=>$d,"require"=>(object)$r,"now"=>(object)$y]);'
)


def compare_json(backend, backup_dir: str) -> dict | None:
    """{other, require, now}: what differs between composer.json and its copy in the backup; None when unreadable."""
    out = backend.run_raw(f"{shlex.quote(backend.php_path)} -r '{_JSON_DIFF_PHP}' "
                          f"{shlex.quote(backup_dir + '/composer.json')}", check=False)["stdout"]
    try:
        diff = json.loads(out[out.find("{"):])
        return {"other": diff["other"], "require": dict(diff["require"]), "now": dict(diff.get("now") or diff["require"])}
    except (ValueError, KeyError, TypeError):
        return None


def json_differences(backend, backup_dir: str, plan: dict) -> list[str]:
    """[] when the planned requirements are the only change in composer.json, and are all there."""
    diff = compare_json(backend, backup_dir)
    if diff is None:
        return ["composer.json could not be compared with the backup"]
    other, require, now = diff["other"], diff["require"], diff["now"]
    problems = [f"composer.json: {k} changed, not in the plan" for k in other]
    for name, _, constraint in (item.partition(":") for item in plan["list"]):
        require.pop(name, None)
        if now.get(name) != constraint:
            problems.append(f"composer.json does not require {name} {constraint}")
    return problems + [f"composer.json: requirement of {k} changed, not in the plan" for k in require]


def lock_problems(backend, composer: str, lock: dict | None, before: dict) -> list[str]:
    """Composer plugins that came in without permission, by the types in the new composer.lock.
    A package without a type counts as a problem: Composer always writes one."""
    if lock is None:
        return ["composer.lock could not be read, so new Composer plugins could not be ruled out"]
    types = {p: t for p, t in resolver.locked_types(lock).items() if p not in before}
    untyped = sorted(p for p, t in types.items() if not t)
    if untyped:
        return [f"composer.lock gives no type for {', '.join(untyped)}; it could be a Composer plugin"]
    if not any(t in resolver.PLUGIN_TYPES for t in types.values()):
        return []
    denied = blocked_plugins(types, allow_plugins(backend, composer))
    return [plugin_message(denied)] if denied else []
