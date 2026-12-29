"""`contao update`: plan an update of Contao and its packages (v1.22.0).

A plan is built first and shown; only that plan is ever carried out. Building one reads
the site (composer.lock, `composer audit`, pending migrations), puts together the package
list for the requested scope, and lets Composer resolve it in a dry run -- adding the
partner packages Composer asks for, up to MAX_ROUNDS times. Nothing on the site changes.

Scopes:
  security  the packages `composer audit` reports, each held on its installed branch
  contao    contao/core-bundle, its self.version siblings and contao/conflicts -- the
            list the Contao Manager updates for Contao itself
  --package exactly these packages

Every listed package is held on its installed major.minor branch (`name:7.4.*`), even
where composer.json would allow a jump: a fix that exists only on a newer branch is
reported, not installed. Dependencies move only when Composer asks for them, unless
`--with-dependencies` is given -- then they go to the newest version allowed, as in
the Contao Manager.
"""
import datetime
import hashlib
import json
import os
import re
import shlex

from contao_ai_cli.cli.helpers import BACKEND_BUNDLE, CORE_BUNDLE, detect_contao_manager, is_newer_version
from contao_ai_cli.core import resolver
from contao_ai_cli.core.bundles import composer_command, get_package_releases, newer_branches, newest_patch
from contao_ai_cli.core.session import DEFAULT_SESSION_DIR
from contao_ai_cli.utils.contao_backend import ContaoBackendError

SCOPES = ("security", "contao")
MAX_ROUNDS = 3
DRY_RUN_TIMEOUT = 300
PLANS_DIR = os.path.join(DEFAULT_SESSION_DIR, "plans")
PLAN_FORMAT = 1

# One SSH round trip for the whole situation. The lock file is condensed on the server
# (it is 600-700 KB): per package name, version, its bonds by self.version and to contao/*, dist type, and
# whether Packagist serves it.
_LOCK_PHP = (
    '$f="composer.lock"; if(!is_file($f)){echo "{}"; exit;}'
    ' $l=json_decode(file_get_contents($f),true); if(!is_array($l)){echo "{}"; exit;}'
    ' $o=["hash"=>hash_file("sha256",$f),"packages"=>[]];'
    ' foreach(array_merge($l["packages"]??[],$l["packages-dev"]??[]) as $p){'
    ' $sv=[]; foreach(($p["require"]??[]) as $n=>$c){ if($c==="self.version"||str_starts_with($n,"contao/")) $sv[$n]=$c; }'
    ' $o["packages"][]=["name"=>$p["name"],"version"=>$p["version"],"require"=>(object)$sv,'
    '"type"=>$p["type"]??null,"dist"=>$p["dist"]["type"]??null,"packagist"=>str_contains($p["notification-url"]??"","packagist.org")]; }'
    ' echo json_encode($o);'
)


def _situation_script(php: str, composer: str) -> str:
    """One command line, not a script on stdin: Python writes text stdin with CRLF on Windows,
    and bash reads `set -f\r` as an invalid option."""
    return "; ".join([
        "set -f",
        f"comp(){{ {composer} \"$@\" </dev/null; }}",
        f"echo @@lock-begin; {php} -r '{_LOCK_PHP}' </dev/null; echo; echo @@lock-end",
        "echo @@audit-begin; comp audit --format=json --locked --no-interaction 2>/dev/null; echo; echo @@audit-end",
        f"echo @@migrate-begin; {php} bin/console contao:migrate --dry-run --format=ndjson --no-interaction"
        " </dev/null 2>/dev/null; echo @@migrate-end",
        f"echo @@env-begin; {php} -r 'echo PHP_VERSION, PHP_EOL;' </dev/null; comp --version --no-interaction 2>&1 | head -1;"
        " echo @@env-end",
    ])


def _block(text: str, tag: str) -> str:
    m = re.search(rf"@@{tag}-begin\n?(.*?)@@{tag}-end", text or "", re.S)
    return m.group(1).strip() if m else ""


def _pending(raw: str) -> dict | None:
    """Pending migrations and schema changes from `contao:migrate --dry-run --format=ndjson`."""
    names, commands, seen = [], [], False
    for line in (raw or "").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "migration-pending":
            seen = True
            names += [str(n) for n in event.get("names") or []]
        elif event.get("type") == "schema-pending":
            seen = True
            commands += [str(c) for c in event.get("commands") or []]
    return {"migrations": names, "schema": commands} if seen else None


def read_situation(backend) -> dict:
    """What the site has now: lock summary, audit findings, pending migrations, PHP and Composer."""
    manager = detect_contao_manager(backend)
    phar = manager["phar_path"] if manager["available"] else None
    composer = composer_command(backend, phar)
    out = backend.run_raw(_situation_script(shlex.quote(backend.php_path), composer),
                          timeout=DRY_RUN_TIMEOUT, check=False)["stdout"]
    try:
        lock = json.loads(_block(out, "lock") or "{}")
    except ValueError:
        lock = {}
    env = _block(out, "env").splitlines()
    m = re.search(r"Composer version (\S+)", "\n".join(env))
    return {
        "composer": composer,
        "via": "contao-manager" if phar else "composer",
        "lock": lock if lock.get("packages") else None,
        "lockHash": lock.get("hash"),
        "findings": resolver.audit_findings(_block(out, "audit")),
        "pendingMigrations": _pending(_block(out, "migrate")),
        "php": env[0].strip() if env and re.fullmatch(r"\d+\.\d+\.\d+\S*", env[0].strip()) else None,
        "composerVersion": m.group(1) if m else None,
    }


def _dry_run(backend, composer: str, items: list[str], with_dependencies: bool) -> str:
    args = " ".join(shlex.quote(i) for i in items)
    flags = " --with-dependencies" if with_dependencies else ""
    command = f"{composer} update {args}{flags} --dry-run --no-interaction --no-ansi 2>&1"
    result = backend.run_raw(command, timeout=DRY_RUN_TIMEOUT, check=False)
    return result["stdout"]


def _why_not(backend, composer: str, package: str, version: str) -> str:
    command = f"{composer} why-not {shlex.quote(package)} {shlex.quote(version)} --no-interaction --no-ansi 2>&1"
    return backend.run_raw(command, timeout=DRY_RUN_TIMEOUT, check=False)["stdout"]


def not_reloadable(lock: dict) -> list[str]:
    """Packages not served by Packagist (a local folder, a private repository).

    vendor/ is not part of the backup: going back means installing from composer.lock
    again, and these are the packages that may not be loadable then.
    """
    return sorted(p["name"] for p in (lock or {}).get("packages") or []
                  if p.get("dist") == "path" or not p.get("packagist"))


def plan_id(lock_hash: str, items: list[str], with_dependencies: bool, changes: list[dict]) -> str:
    """Same situation, same list, same result -> same id."""
    material = json.dumps({"lock": lock_hash, "list": items, "w": with_dependencies, "changes": changes},
                          sort_keys=True)
    return hashlib.sha256(material.encode()).hexdigest()[:12]


def id_of(plan: dict) -> str:
    """The id this plan's content gives. A saved plan that was edited no longer matches its own."""
    items = plan["list"]
    if plan.get("kind") == "remove":
        from contao_ai_cli.core import contao_remove  # it imports this module
        return plan_id(plan["lockHash"], contao_remove.id_items(plan), False, plan["changes"])
    if plan.get("kind") in ("require", "jump", "raise"):
        items = [plan["kind"], *items, *(plan.get("requireFlags") or [])]
    return plan_id(plan["lockHash"], items, plan.get("withDependencies", False), plan["changes"])


def _move_group(lock, package: str) -> list[str]:
    """`package` and the installed packages bound to it by self.version: they move together."""
    return [package, *sorted(resolver.self_version_siblings(lock, [package]) & set(resolver.locked_versions(lock)))]


def _move_refusal(lock, package: str, fix: str) -> str | None:
    """Why --allow-minor cannot move `package` to the branch of `fix`, naming the package at fault."""
    versions = resolver.locked_versions(lock)
    for name in _move_group(lock, package):
        refusal = resolver.branch_change_refusal(name, versions.get(name), fix)
        if refusal:
            return f"--allow-minor cannot move {name} to {fix}: {refusal}."
    return None


def _newer_branch_only(lock, package: str, fix: str) -> dict:
    """The `blocked` entry for a fix that exists only on a newer branch, with the call that allows it."""
    installed = resolver.locked_versions(lock).get(package)
    entry = {"package": package, "installed": installed, "reason": "newer-branch-only", "fix": fix}
    refusal = _move_refusal(lock, package, fix)
    message = f"Fixed only in {fix}, on a newer branch than {installed}. contao update holds the branch; "
    if refusal:
        return {**entry, "message": message + refusal}
    return {**entry, "message": message + f"--allow-minor {package} moves this package there.",
            "command": f"contao update --allow-minor {package}"}


def _branch_moves(lock, findings, allow_minor, releases) -> tuple[dict, list[dict], str | None]:
    """({package: new branch}, the same for the plan, why it is refused) for --allow-minor.

    Only to the nearest branch with a fix, so only for a package with a finding. Packages bound
    to it by self.version move along; Composer could not resolve the list otherwise.
    """
    versions = resolver.locked_versions(lock)
    moves, shown = {}, []
    # Packages with a finding first: one bound to them then needs none of its own, in any order.
    for package in sorted(allow_minor, key=lambda p: not findings.get(p)):
        if package in moves:
            continue
        if not findings.get(package):
            return {}, [], (f"{package} has no known vulnerability; --allow-minor moves a package only to the "
                            f"branch that fixes one.")
        rel = releases(package)
        if rel is None:
            return {}, [], f"Packagist could not be reached; the fixed version of {package} is unknown."
        fix = resolver.fix_versions(versions.get(package), findings[package], rel)
        if fix["sameBranch"]:
            return {}, [], (f"{package} is fixed in {fix['sameBranch']} on the installed branch; plan it with "
                            f"--scope security or --package, without --allow-minor.")
        target = fix["newerBranch"]
        if not target:
            return {}, [], f"No release of {package} fixes this yet."
        refusal = _move_refusal(lock, package, target)
        if refusal:
            return {}, [], refusal
        for name in _move_group(lock, package):
            if name not in moves:
                moves[name] = resolver.branch_of(target)
                shown.append({"package": name, "from": resolver.branch_of(versions.get(name)),
                              "to": moves[name], "fix": target})
    return moves, shown, None


def _newer_branches(versions: dict, packages, releases) -> list[dict]:
    """The newer branches of the named packages: this command holds the branch, so their absence is said."""
    out = []
    for package in packages:
        if package.startswith(("contao/", "symfony/")) or package in (CORE_BUNDLE, BACKEND_BUNDLE):
            continue
        newer = newer_branches(versions.get(package), releases(package) or [])
        if newer:
            out.append({"package": package, "installed": versions[package],
                        "branches": [resolver.branch_of(v) for v in newer], "command": f"contao update --raise {package}"})
    return out


def _security_list(lock, findings, releases):
    """The packages to update for the findings, and the findings that cannot be fixed on their branch."""
    versions = resolver.locked_versions(lock)
    packages, blocked = [], []
    for package, entries in sorted((findings or {}).items()):
        installed = versions.get(package)
        rel = releases(package)
        if rel is None:
            blocked.append({"package": package, "installed": installed, "reason": "packagist-unreachable",
                            "message": "Packagist could not be reached; the fixed version is unknown."})
            continue
        fix = resolver.fix_versions(installed, entries, rel)
        if fix["sameBranch"]:
            packages.append(package)
        elif fix["newerBranch"]:
            blocked.append(_newer_branch_only(lock, package, fix["newerBranch"]))
        else:
            blocked.append({"package": package, "installed": installed, "reason": "no-fix",
                            "message": "No release fixes this yet."})
    return packages, blocked


def build_plan(backend, scope=(), packages=(), with_dependencies: bool = False, releases=get_package_releases,
               situation: dict | None = None, allow_minor=()) -> dict:
    """The plan for `scope` and/or `packages`. Changes nothing on the site.

    Every package is held to its installed branch, except those in `allow_minor`.
    """
    situation = situation or read_situation(backend)
    lock, findings, composer = situation["lock"], situation["findings"], situation["composer"]
    base = {"via": situation["via"], "lockHash": situation["lockHash"],
            "requirements": {"php": situation["php"], "composer": situation["composerVersion"]},
            "scope": sorted(scope), "packages": list(packages), "withDependencies": with_dependencies,
            "allowMinor": list(allow_minor), "branchChanges": []}
    if lock is None:
        return {**base, "status": "error", "code": 1, "executable": False,
                "message": "composer.lock could not be read; nothing to plan."}
    if ("security" in scope or allow_minor) and findings is None:
        return {**base, "status": "error", "code": 1, "executable": False,
                "message": "composer audit gave no readable answer; without it no vulnerability can be planned for."}

    versions = resolver.locked_versions(lock)
    wanted, blocked = [], []
    if "security" in scope:
        wanted, blocked = _security_list(
            lock, {p: f for p, f in findings.items() if p not in allow_minor}, releases)
    if "contao" in scope:
        wanted += [p for p in resolver.contao_packages(lock) if p not in wanted]
    missing = [p for p in [*packages, *allow_minor] if p not in versions]
    if missing:
        return {**base, "status": "error", "code": 1, "executable": False,
                "message": f"Not installed: {', '.join(missing)}. contao update changes installed "
                           f"packages only; adding one is a step of its own."}
    moves = {}
    if allow_minor:
        moves, base["branchChanges"], refused = _branch_moves(lock, findings, allow_minor, releases)
        if refused:
            return {**base, "status": "error", "code": 1, "executable": False, "message": refused}
        blocked = [b for b in blocked if b["package"] not in moves]
    wanted += [p for p in [*packages, *moves] if p not in wanted]
    wanted += sorted(resolver.self_version_siblings(lock, wanted) - set(wanted))

    # Named packages whose only fix is on a newer branch: Composer refuses to hold them on the
    # installed one and its message does not say why.
    stuck = {}
    for package in packages:
        if package in moves or not (findings or {}).get(package):
            continue
        fix = resolver.fix_versions(versions.get(package), findings[package], releases(package) or [])
        if fix["newerBranch"] and not fix["sameBranch"]:
            stuck[package] = _newer_branch_only(lock, package, fix["newerBranch"])
    blocked += [b for p, b in stuck.items() if p not in {x["package"] for x in blocked}]

    core_target = None
    if "contao" in scope:
        rel = releases(resolver.CORE)
        core_target = newest_patch(versions.get(resolver.CORE), rel) if rel is not None else None

    rounds, notes, text = [], [], ""
    for _ in range(MAX_ROUNDS + 2):  # the partner rounds, plus one without the stuck packages
        items = resolver.branch_constraints(lock, wanted, moves)
        text = _dry_run(backend, composer, items, with_dependencies) if wanted else ""
        if resolver.out_of_memory(text):
            return {**base, "status": "error", "code": 1, "executable": False, "list": items,
                    "message": "Composer ran out of memory on the server while resolving. The Contao "
                               "Manager resolves in the Contao cloud and may get through; or raise PHP's "
                               "memory_limit for the CLI."}
        if resolver.unresolved(text):
            add = sorted(resolver.missing_partners(text) - set(wanted))
            if add and len(rounds) < MAX_ROUNDS:
                rounds.append({"added": add, "why": "Composer asked for them as partners"})
                wanted += add
                wanted += sorted(resolver.self_version_siblings(lock, wanted) - set(wanted))
                continue
            drop = (set(stuck) | resolver.self_version_siblings(lock, stuck)) & set(wanted) if stuck else set()
            if drop:
                wanted = [p for p in wanted if p not in drop]
                named = {b["package"] for b in blocked}
                blocked += [{"package": p, "installed": versions.get(p), "reason": "held-back",
                             "message": f"Bound by self.version to {', '.join(sorted(stuck))}, which cannot be "
                                        f"updated on the installed branch."}
                            for p in sorted(drop - named) if (findings or {}).get(p)]
                continue
            start = text.find("Problem")
            return {**base, "status": "error", "code": 1, "executable": False, "list": items, "rounds": rounds,
                    "blocked": blocked,
                    "message": "Composer cannot resolve this list on the "
                               + ("branches it names." if moves else "installed branches."),
                    "composer": text[start if start >= 0 else 0:][:3000]}
        changes = resolver.planned_changes(text)
        if core_target and resolver.CORE in wanted:
            reached = next((c["to"] for c in changes if c["package"] == resolver.CORE), versions.get(resolver.CORE))
            if is_newer_version(core_target, reached):
                why = _why_not(backend, composer, resolver.CORE, core_target)
                add = sorted(resolver.why_not_blockers(why) - set(wanted))
                if add and len(rounds) < MAX_ROUNDS:
                    rounds.append({"added": add, "why": f"{resolver.CORE} would stay at {reached}, "
                                                        f"{core_target} needs them"})
                    wanted += add
                    continue
                notes.append({"package": resolver.CORE, "reaches": reached, "newest": core_target,
                              "reasons": resolver.why_not_reasons(why)})
        break
    else:  # pragma: no cover - the loop always breaks or returns
        changes = []

    items = resolver.branch_constraints(lock, wanted, moves)
    after = {**versions, **{c["package"]: c["to"] for c in changes}}
    fixed, remaining = resolver.split_findings(findings, after) if findings else ([], [])
    held_back = [p for p in resolver.left_behind(wanted, changes, findings)]
    for package in held_back:
        rel = releases(package) or []
        fix = resolver.fix_versions(versions.get(package), findings[package], rel)
        if fix["sameBranch"]:
            blocked.append({"package": package, "installed": versions.get(package), "reason": "held-back",
                            "fix": fix["sameBranch"],
                            "message": f"{fix['sameBranch']} fixes it, but Composer keeps {versions.get(package)}.",
                            "reasons": resolver.why_not_reasons(_why_not(backend, composer, package,
                                                                         fix["sameBranch"]))})
    for note in notes:
        blocked.append({"package": note["package"], "installed": versions.get(note["package"]),
                        "reason": "below-newest-patch", "fix": note["newest"],
                        "message": f"Composer reaches {note['reaches']}, not {note['newest']}.",
                        "reasons": note["reasons"]})

    # A dependency that is not on the list (--with-dependencies) is not held; name it when it leaves its branch.
    base["branchChanges"] = base["branchChanges"] + [
        {"package": c["package"], "from": resolver.branch_of(c["from"]), "to": resolver.branch_of(c["to"]), "fix": None}
        for c in changes if c["package"] not in moves and resolver.branch_of(c["from"])
        and resolver.branch_of(c["to"]) and resolver.branch_of(c["from"]) != resolver.branch_of(c["to"])]

    plan = {**base, "status": "ok", "list": items, "rounds": rounds, "changes": changes,
            "fixes": fixed, "remaining": remaining, "blocked": blocked,
            "pendingMigrations": situation["pendingMigrations"], "notReloadable": not_reloadable(lock)}
    newer = _newer_branches(versions, [p for p in packages if p not in moves], releases)
    if newer:
        plan["newerBranches"] = newer
    plan["id"] = plan_id(situation["lockHash"], items, with_dependencies, changes)
    plan["executable"] = bool(changes)
    if not changes:
        plan["message"] = "Nothing to update for this scope." + (
            f" {len(remaining)} known vulnerabilities stay open; see `remaining` and `blocked`."
            if remaining and blocked else "")
    elif remaining and ("security" in scope or allow_minor):
        plan["message"] = (f"This plan closes {len(fixed) or 'none'} of the {len(fixed) + len(remaining)} known "
                           f"vulnerabilities; see `remaining` and `blocked`.")
    return plan


def add_manager_hint(plan: dict, manager_state: dict) -> dict:
    """Point at an open Contao Manager update; it is never part of the plan.

    The manager brings its own Composer, so updating it first is recommended -- with
    `manager update`, in a run of its own.
    """
    if manager_state and manager_state.get("update_available"):
        plan["managerUpdate"] = {
            "installed": manager_state.get("installed"), "latest": manager_state.get("latest"),
            "message": f"Contao Manager {manager_state.get('installed')} -> {manager_state.get('latest')} is "
                       f"available. It brings its own Composer; update it first with `manager update` "
                       f"(a separate step, ask the user).",
        }
    return plan


def situation_report(backend, situation: dict | None = None, releases=get_package_releases) -> dict:
    """No scope given: what could be done, without a plan."""
    situation = situation or read_situation(backend)
    versions = resolver.locked_versions(situation["lock"]) if situation["lock"] else {}
    core = versions.get(resolver.CORE)
    rel = releases(resolver.CORE) if core else None
    latest = newest_patch(core, rel) if rel is not None else None
    findings = situation["findings"]
    return {
        "status": "ok", "via": situation["via"],
        "security": None if findings is None else {
            "findings": sum(len(v) for v in findings.values()), "packages": sorted(findings)},
        "contao": {"installed": core, "latestPatch": latest,
                   "update_available": is_newer_version(latest, core) if latest else None,
                   "newerBranches": newer_branches(core, rel) if rel is not None else None},
        "pendingMigrations": situation["pendingMigrations"],
        "message": "No scope given, so no plan. Choose what to update: --scope security, --scope contao, "
                   "both (--scope security,contao), or --package <name>.",
    }


# --- storing plans ------------------------------------------------------------------------


def plan_path(plan_id_: str, directory: str = PLANS_DIR) -> str:
    if not re.fullmatch(r"[0-9a-f]{12}", plan_id_ or ""):
        raise ValueError(f"not a plan id: {plan_id_!r}")
    return os.path.join(directory, f"{plan_id_}.json")


def save_plan(plan: dict, session: str, directory: str = PLANS_DIR) -> str:
    """Kept apart from the session files (`session-list` reads *.json in the session folder)."""
    os.makedirs(directory, exist_ok=True)
    stored = {**plan, "format": PLAN_FORMAT, "session": session,
              "created": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    path = plan_path(plan["id"], directory)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(stored, f, indent=1)
    return path


def load_plan(plan_id_: str, directory: str = PLANS_DIR) -> dict | None:
    try:
        path = plan_path(plan_id_, directory)
    except ValueError:
        return None
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# --- settings per site (session field `update`) ------------------------------------------------

SETTING_KEYS = ("scope", "backupDir", "backupLevel", "checkUrls", "maintenance")


def load_settings(session_path: str) -> dict:
    """The saved `update` settings of a session; {} when none. They only fill in what a call
    leaves out: a saved setting never starts anything by itself."""
    from contao_ai_cli.core import session as session_mod
    saved = session_mod.load_session(session_path).get("update")
    return {k: v for k, v in saved.items() if k in SETTING_KEYS} if isinstance(saved, dict) else {}


def save_settings(session_path: str, values: dict) -> dict:
    """Merge `values` (None = not given) into the session's `update` field; returns the result.
    The rest of the session file, bridge token included, is written back unchanged."""
    from contao_ai_cli.core import session as session_mod
    config = session_mod.load_session(session_path)
    if not config:
        raise ValueError("No session file to save the settings in.")
    merged = {**load_settings(session_path), **{k: v for k, v in values.items() if k in SETTING_KEYS and v is not None}}
    config["update"] = merged
    session_mod.save_session(config, session_path)
    return merged


def resolve_settings(saved: dict, given: dict) -> dict:
    """What a call uses: given values first, then saved ones, then the defaults."""
    out = {"scope": [], "backupDir": None, "backupLevel": "basic", "checkUrls": [], "maintenance": True}
    for source in (saved, given):
        out.update({k: v for k, v in source.items() if k in SETTING_KEYS and v not in (None, [], "")})
    return out
