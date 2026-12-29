"""`contao update --raise vendor/package:^X.Y`: plan the move of installed extensions to a newer branch (v1.27.0).

`contao update --package` holds every package on its branch, and `contao require` is for new
ones only. A raise changes the constraint in composer.json, so Composer is asked with
`require`, and like every plan it is shown first and carried out exactly (core/update_run.py).

The branch is always the user's choice. Without a constraint `composer require` would take the
newest release across every branch and major version; so a bare name lists the newer branches
and plans nothing. Several packages can go into one plan, for extensions that only fit together.

First only the named packages move; if that cannot be resolved, their dependencies may, as few
as possible -- never Contao itself, never Symfony to another branch. A dependency that nothing
needs any more may go.
"""
import json
import shlex

from contao_ai_cli.cli.helpers import BACKEND_BUNDLE, CORE_BUNDLE, is_newer_version, version_tuple
from contao_ai_cli.core import contao_jump, contao_require, package_info, resolver
from contao_ai_cli.core.contao_update import DRY_RUN_TIMEOUT, not_reloadable, plan_id, read_situation

KIND = "raise"
OWN = {CORE_BUNDLE: "core", BACKEND_BUNDLE: "backend"}


def versions_on_server(backend, composer: str, package: str) -> list[str] | None:
    """Every release Composer itself sees, the site's private repositories included; None when unreadable."""
    out = backend.run_raw(f"{composer} show -a {shlex.quote(package)} --format=json --no-interaction 2>/dev/null",
                          timeout=DRY_RUN_TIMEOUT, check=False)["stdout"] or ""
    try:
        versions = json.loads(out[out.find("{"):])["versions"]
    except (ValueError, KeyError, TypeError):
        return None
    return [str(v) for v in versions] if isinstance(versions, list) else None


def _branch(version) -> tuple:
    """(major, minor), of a pre-release too."""
    return version_tuple(str(version or "").split("-")[0])[:2]


def breaking(old, new) -> bool:
    """A new major version, or below 1.0 a new minor version: its interface may have changed."""
    a, b = _branch(old), _branch(new)
    return a[:1] != b[:1] or (a[:1] == (0,) and a != b)


def newer_branches(installed, versions) -> list[str]:
    """The newest stable release of every branch above the installed one, oldest first.
    Any number of parts: private packages also count 1.1.3.12013."""
    best: dict[tuple, str] = {}
    for v in versions:
        branch = version_tuple(v)[:2]
        if len(branch) == 2 and branch > version_tuple(installed)[:2] and (branch not in best or is_newer_version(v, best[branch])):
            best[branch] = v
    return [best[b] for b in sorted(best)]


def _branches(package: str, installed: str, constraint: str, versions) -> dict:
    """What a bare name is answered with: the newer branches, and how to plan each."""
    entry = {"package": package, "installed": installed, "constraint": constraint, "branches": None}
    if versions is None:
        return entry
    return {**entry, "branches": [
        {"branch": resolver.branch_of(v), "newest": v.lstrip("v"), "breaking": breaking(installed, v),
         "command": f'contao update --raise "{package}:^{resolver.branch_of(v)}"'} for v in newer_branches(installed, versions)]}


def _refusal(package: str, lock, versions: dict, facts: dict) -> tuple[str, str] | None:
    """(reason, message) when this package is not raised here."""
    if package in OWN:
        return "own-bundle", f"{package} is updated with `bundle update {OWN[package]}`."
    if package.startswith(("contao/", "symfony/")) or package in resolver.contao_packages(lock):
        return "contao-package", (f"{package} is released together with others and moves with Contao: "
                                  f"`contao update --to X.Y` plans that.")
    if package not in versions:
        return "not-installed", f"{package} is not installed. To install it: contao require {package}"
    if package not in facts["require"]:
        parents = sorted(p for p, names in facts["needs"].items() if package in names)
        return "not-direct", (f"{package} is not required by the project itself"
                              + (f", it is installed for {', '.join(parents)}" if parents else "")
                              + ". Raise the extension that brings it.")
    if len(version_tuple(versions[package])) < 2:
        return "not-a-release", (f"{package} is installed as {versions[package]}, not as a stable release; which branch "
                                 f"is newer cannot be judged.")
    return None


def _notes(raised, changes, types: dict, php) -> list[str]:
    notes = []
    for r in raised:
        if r["breaking"]:
            kind = "a new major version" if _branch(r["from"])[:1] != _branch(r["to"])[:1] else (
                "a new branch below 1.0, where each may break its interface")
            notes.append(f"{r['package']} {r['from']} -> {r['to']} is {kind}: read its changelog"
                         + (f", also for {', '.join(r['skipped'])}" if r["skipped"] else "") + ".")
        elif r["skipped"]:
            notes.append(f"{r['package']} skips the branches {', '.join(r['skipped'])}: read their changelogs too.")
    gone = [c["package"] for c in changes if c["action"] == "remove"]
    if gone:
        notes.append("No longer needed and removed: " + ", ".join(gone))
    extensions = [p for p in gone if types.get(p) in resolver.CONTAO_TYPES]
    if extensions:
        notes.append(f"Among them Contao extension(s): {', '.join(extensions)}. If the site uses one itself, require it in "
                     f"composer.json first (its tables stay either way).")
    downgrades = [c["package"] for c in changes if c["action"] == "downgrade"]
    if downgrades:
        notes.append("Goes back to an older release: " + ", ".join(downgrades))
    return notes + ["Which migrations the new version brings is only known once it is installed; they drop no table or "
                    "column, but may drop an index. After them, code and database only go back together.",
                    f"Only the PHP of the shell was checked ({php or 'unknown'}); the website may run another version."]


def _unsafe_moves(lock, changes) -> list[str]:
    """As for a new extension, except that a dependency nobody needs any more may go."""
    kept = [c for c in changes if c["action"] != "remove" or c["package"].startswith("contao/")]
    return contao_require.unsafe_moves(lock, kept)


def build_plan(backend, specs, situation: dict | None = None, facts: dict | None = None,
               describe=package_info.describe) -> dict:
    """The plan to raise `specs` ("vendor/package:constraint"). Changes nothing on the site."""
    base = {"kind": KIND, "executable": False}

    def refuse(reason, message, **extra):
        return {**base, "status": "error", "code": 1, "reason": reason, "message": message, **extra}

    try:
        parsed = [contao_require.parse_spec(s) for s in specs]
    except ValueError as e:
        return refuse("bad-name", str(e))
    names = [n for n, _ in parsed]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        return refuse("named-twice", f"Named more than once: {', '.join(twice)}.")
    wanted = dict(parsed)
    base["packages"] = names

    situation = situation or read_situation(backend)
    lock, composer = situation["lock"], situation["composer"]
    base.update(via=situation["via"], lockHash=situation["lockHash"],
                requirements={"php": situation["php"], "composer": situation["composerVersion"]})
    if lock is None:
        return refuse("no-lock", "composer.lock could not be read; nothing to plan.")
    versions = resolver.locked_versions(lock)
    facts = facts or contao_jump.read_facts(backend)
    if facts is None:
        return refuse("unreadable", "composer.json could not be read on the server.")
    for name in names:
        refusal = _refusal(name, lock, versions, facts)
        if refusal:
            return refuse(*refusal, package=name)

    known = {n: versions_on_server(backend, composer, n) for n in names}
    bare = [n for n, c in parsed if c is None]
    if bare:
        listed = [_branches(n, versions[n], facts["require"][n], known[n]) for n in bare]
        unread = [e["package"] for e in listed if e["branches"] is None]
        newest = [e["package"] for e in listed if e["branches"] == []]
        return {**base, "status": "ok", "available": listed, "message": " ".join(filter(None, [
            "Nothing was planned: name the branch, as in `command`." if any(e["branches"] for e in listed) else "",
            f"No newer branch: {', '.join(newest)}." if newest else "",
            f"Composer did not list the releases of {', '.join(unread)}; a constraint can still be given." if unread else "",
            "Whether a branch fits this site only the plan says."]))}

    if situation["pendingMigrations"] is None:
        return refuse("migrations-unknown", "Whether migrations are open could not be read (contao:migrate --dry-run). A raise "
                                            "needs a database that is up to date.")
    still_open = contao_jump.open_migrations(situation["pendingMigrations"])
    if still_open:
        return refuse("pending-migrations", f"{len(still_open)} migration(s) or schema change(s) are open. Run `contao migrate` "
                                            f"first, then plan again.", pending=still_open)

    items = [f"{n}:{c}" for n, c in parsed]
    first, answer, flags = contao_require.resolve(backend, composer, items)
    text = answer["stdout"]
    if resolver.out_of_memory(text):
        return refuse("out-of-memory", contao_require.OUT_OF_MEMORY)
    if answer["returncode"] != 0 or resolver.unresolved(text):
        whys = [w for n in names for w in [resolver.require_refusal(first["stdout"], n) or resolver.require_refusal(text, n)] if w]
        start = first["stdout"].find("Problem")
        details = {"list": items, "composer": first["stdout"][start if start >= 0 else 0:][:3000]}
        if whys:
            return refuse(whys[0]["reason"], " ".join(w["message"] for w in whys), reasons=whys, **details)
        return refuse("unresolved", f"Composer cannot raise {', '.join(items)} on this site.", **details)

    changes = resolver.planned_changes(text)
    moves = {c["package"]: c for c in changes}
    raised = []
    for name in names:
        old, new = versions[name], (moves.get(name) or {}).get("to")
        if not new:
            return refuse("nothing-to-raise", f"{name} would stay at {old}: {wanted[name]} brings nothing newer for this site.",
                          changes=changes)
        if resolver.is_unstable(new):
            if not ("@" in wanted[name] or resolver.is_unstable(wanted[name])):
                return refuse("unstable", f"Only {new} of {name} fits this site, which is not a stable release.", release=new)
        elif not is_newer_version(new, old):
            return refuse("older", f"{wanted[name]} would take {name} from {old} back to {new}. The database does not go back "
                                   f"with it, so this is not planned here.", changes=changes)
        between = [resolver.branch_of(v) for v in newer_branches(old, known[name] or []) if is_newer_version(new, v)]
        raised.append({"package": name, "from": old, "to": new, "constraintFrom": facts["require"][name],
                       "constraintTo": wanted[name], "breaking": breaking(old, new),
                       "skipped": [b for b in between if b != resolver.branch_of(new)]})

    unsafe = _unsafe_moves(lock, changes)
    if unsafe:
        return refuse("moves-too-much", f"{', '.join(items)} cannot be raised on its own: {'; '.join(unsafe)}.", changes=changes)
    added = [c for c in changes if c["action"] == "install" and c["package"] not in versions]
    alongside, denied = contao_require.check_new_packages(backend, composer, added, describe)
    if denied:
        return refuse(denied.pop("reason"), denied.pop("message"), changes=changes, **denied)

    findings = situation["findings"] or {}
    after = {**versions, **{c["package"]: c["to"] for c in changes}}
    fixed, remaining = resolver.split_findings(findings, after) if findings else ([], [])
    return {**base, "status": "ok", "executable": True, "list": items, "requireFlags": flags, "raised": raised,
            "id": plan_id(situation["lockHash"], [KIND, *items, *flags], False, changes),
            "changes": changes, "alongside": alongside,
            "notes": _notes(raised, changes, resolver.locked_types(lock), situation["php"]),
            "branchChanges": [{"package": c["package"], "from": resolver.branch_of(c["from"]),
                               "to": resolver.branch_of(c["to"]), "fix": None}
                              for c in changes if c["from"] and c["to"]
                              and resolver.branch_of(c["from"]) != resolver.branch_of(c["to"])],
            "fixes": fixed, "remaining": remaining, "blocked": [], "rounds": [],
            "pendingMigrations": situation["pendingMigrations"], "notReloadable": not_reloadable(lock)}
