"""Reading Composer's answers for `contao update` -- pure functions, no SSH.

Everything here works on text or parsed JSON that the caller fetched: `composer audit
--format=json`, a dry run, `composer why-not`, composer.lock and Packagist's release list.
"Could not tell" is kept apart from "nothing found" throughout: None is never an empty
answer, and an unknown version never counts as fixed.
"""
import fnmatch
import json
import re

from contao_ai_cli.cli.helpers import version_tuple

CORE = "contao/core-bundle"
CONFLICTS = "contao/conflicts"

# --- composer audit ---------------------------------------------------------------------


def _json_after_noise(raw: str):
    """The first JSON object in `raw`; PHP start-up warnings may stand before it."""
    start = (raw or "").find("{")
    if start < 0:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(raw[start:])
    except ValueError:
        return None
    return data


def audit_findings(raw: str) -> dict | None:
    """{package: [finding, ...]} from `composer audit --format=json`; {} when clean, None when unreadable.

    The return code of `composer audit` is not a verdict -- it is non-zero for abandoned
    packages alone -- so only the JSON counts. Composer writes "advisories": [] (a list)
    when there are none and an object keyed by package when there are some.
    """
    data = _json_after_noise(raw)
    if not isinstance(data, dict) or "advisories" not in data:
        return None
    advisories = data["advisories"]
    if isinstance(advisories, list):
        return {} if not advisories else None
    if not isinstance(advisories, dict):
        return None
    found = {}
    for package, entries in advisories.items():
        # Composer keys entries by index when it re-numbers them; accept both shapes.
        items = entries.values() if isinstance(entries, dict) else entries
        found[package] = [{
            "id": e.get("advisoryId"),
            "cve": e.get("cve"),
            "title": e.get("title"),
            "severity": e.get("severity"),
            "affected": e.get("affectedVersions"),
            "link": e.get("link"),
        } for e in items if isinstance(e, dict)]
    return found


# --- version constraints of an advisory -------------------------------------------------

_CONDITION = re.compile(r"^(>=|<=|==|!=|>|<|=)?\s*v?(\d+(?:\.\d+)*)$")


def _padded(t: tuple, width: int = 4) -> tuple:
    return t + (0,) * (width - len(t))


def version_matches(version, constraint) -> bool | None:
    """Does `version` fall into `constraint` ("a,b|c" or "a b||c")? None when either is unreadable.

    Only what advisories use: comparisons joined by `,` or space (and) and `|`/`||` (or),
    and `*`. Tilde, caret and wildcards in versions are not read -- None, not a guess.
    """
    v = version_tuple(version)
    text = str(constraint or "").strip()
    if not v or not text:
        return None
    v = _padded(v)
    for alternative in re.split(r"\|\|?", text):
        alternative = alternative.strip()
        if alternative == "*":
            return True
        parts = [p for p in re.split(r"[,\s]+", alternative) if p]
        if not parts:
            return None
        ok = True
        for part in parts:
            m = _CONDITION.match(part)
            if not m:
                return None
            op, bound = m.group(1) or "=", _padded(version_tuple(m.group(2)))
            ok = ok and {
                ">=": v >= bound, "<=": v <= bound, ">": v > bound, "<": v < bound,
                "=": v == bound, "==": v == bound, "!=": v != bound,
            }[op]
        if ok:
            return True
    return False


def _affected_by_any(version, findings) -> bool | None:
    verdicts = [version_matches(version, f.get("affected")) for f in findings]
    if any(v is True for v in verdicts):
        return True
    if any(v is None for v in verdicts):
        return None
    return False


_PLAIN = re.compile(r"v?\d+\.\d+\.\d+")


def fix_versions(installed, findings, releases) -> dict:
    """Where the findings of one package are fixed: the newest unaffected release on the
    installed branch, and the newest of the nearest newer branch that has one.

    The branch is held by `contao update`; `newerBranch` is only ever reported.
    """
    current = version_tuple(installed)
    stable = sorted({r.lstrip("v") for r in releases or [] if _PLAIN.fullmatch(r)}, key=version_tuple)
    clean = [r for r in stable if _affected_by_any(r, findings) is False]
    same = [r for r in clean if current and version_tuple(r)[:2] == current[:2] and version_tuple(r) > current]
    newer_branches = sorted({version_tuple(r)[:2] for r in clean if current and version_tuple(r)[:2] > current[:2]})
    newer = None
    if newer_branches:
        nearest = newer_branches[0]
        newer = max((r for r in clean if version_tuple(r)[:2] == nearest), key=version_tuple)
    return {"sameBranch": same[-1] if same else None, "newerBranch": newer}


def split_findings(findings: dict, versions: dict) -> tuple[list, list]:
    """(fixed, remaining) for the versions a package has after the change.

    A package whose version cannot be judged keeps its finding: "cannot tell" is never fixed.
    """
    fixed, remaining = [], []
    for package, entries in (findings or {}).items():
        version = versions.get(package)
        for entry in entries:
            item = {"package": package, **entry}
            (fixed if version_matches(version, entry.get("affected")) is False else remaining).append(item)
    return fixed, remaining


# --- Composer's refusals and results ----------------------------------------------------

_FIXED = re.compile(r"found (\S+?)\[([^\]]*)\] but the package is fixed to \S+ \(lock file version\) by a partial update")
# "conflicts with" for one version, "conflict with" for a list. Only an upper bound (<)
# can be lifted by updating the named package.
_CONFLICT = re.compile(r"conflicts? with ([a-z0-9_.-]+/[a-z0-9_.-]+) [^\n]*<")
_UNSTABLE = re.compile(r"(?i)dev|alpha|beta|rc\d*$|^\.\.\.$")
_CHANGE = re.compile(r"^\s+- (Upgrading|Downgrading|Installing|Removing) (\S+) \((.*?)\)\s*$", re.M)
_WHYNOT_BLOCKER = re.compile(r"does not require ([a-z0-9_.-]+/[a-z0-9_.-]+) \(but \S+ is installed\)")


def _has_stable(versions: str) -> bool:
    return any(v.strip() and not _UNSTABLE.search(v.strip()) for v in versions.split(","))


def missing_partners(text: str) -> set:
    """Packages Composer needs on the list before a partial update can resolve.

    A candidate offered only as BETA or dev is a dead branch, not a missing partner.
    """
    found = {m.group(1) for m in _FIXED.finditer(text or "") if _has_stable(m.group(2))}
    found |= {m.group(1) for m in _CONFLICT.finditer(text or "")}
    return found


def unresolved(text: str) -> bool:
    return "could not be resolved" in (text or "") or re.search(r"^\s*Problem \d+", text or "", re.M) is not None


def out_of_memory(text: str) -> bool:
    """Composer ran out of memory -- the Contao Manager resolves in its cloud and may get through."""
    text = text or ""
    return "Allowed memory size" in text or "#memory-limit-errors" in text


def planned_changes(text: str) -> list[dict]:
    """Each package operation of a dry run once (Composer prints lock and package operations)."""
    actions = {"Upgrading": "upgrade", "Downgrading": "downgrade", "Installing": "install", "Removing": "remove"}
    seen, out = set(), []
    for m in _CHANGE.finditer(text or ""):
        verb, package, versions = m.groups()
        if package == "dependencies" or package in seen:
            continue
        seen.add(package)
        if " => " in versions:
            old, new = versions.split(" => ", 1)
        elif verb == "Removing":
            old, new = versions, None
        else:
            old, new = None, versions
        out.append({"package": package, "action": actions[verb], "from": old, "to": new})
    return out


def why_not_blockers(text: str) -> set:
    """Packages `composer why-not` says the root would have to let move."""
    return {m.group(1) for m in _WHYNOT_BLOCKER.finditer(text or "")} - {CORE, "contao/manager-bundle"}


def why_not_reasons(text: str) -> list[str]:
    """The lines of `composer why-not` that say who holds a version back, spaces collapsed."""
    lines = []
    for line in (text or "").splitlines():
        line = " ".join(line.split())
        if line and ("requires" in line or "conflicts" in line or "does not require" in line) \
                and not line.startswith("Not finding"):
            lines.append(line)
    return lines


def left_behind(packages, changes, findings) -> list[str]:
    """Packages on the list that have findings and still do not move.

    Composer can leave a listed package where it is without a word when the fix needs
    something else that is held back; this names them.
    """
    moved = {c["package"] for c in changes or []}
    return [p for p in packages if (findings or {}).get(p) and p not in moved]


# --- composer require -------------------------------------------------------------------

CONTAO_TYPES = ("contao-bundle", "contao-module")
PLUGIN_TYPES = ("composer-plugin", "composer-installer")
_REQUIRES = re.compile(r"^\s*- (\S+?)(?:\[([^\]]*)\]| (\S+)) requires? (\S+) (.+?) -> (.*)$", re.M)
_FIXED_TO = re.compile(r"fixed to (\S+)")


def chosen_constraint(text: str, package: str) -> str | None:
    """The constraint `composer require` writes when none was given: "Using version ^3.2 for x/y"."""
    m = re.search(rf"^Using version (.+?) for {re.escape(package)}\s*$", text or "", re.M)
    return m.group(1).strip() if m else None


def is_unstable(version) -> bool:
    return bool(_UNSTABLE.search(str(version or "").split(" ")[0]))


def require_refusal(text: str, package: str) -> dict | None:
    """Why Composer cannot install `package`: {"reason", "message"}, or None when its text does not say.

    Composer explains every release back to the first one. Only what it says about the newest
    stable release counts; the older ones were passed over anyway.
    """
    flat = " ".join((text or "").split())
    if re.search(r"Could not find (?:a matching version of )?package " + re.escape(package) + r"(?![\w/-]|\.\w)", flat):
        return {"reason": "not-found",
                "message": f"Composer finds no installable release of {package}. Check the exact name; a package "
                           f"outside Packagist needs its repository in composer.json first."}
    found = []
    for m in _REQUIRES.finditer(text or ""):
        name, several, one, needs, constraint, rest = m.groups()
        if name != package or rest.startswith("satisfiable by"):
            continue
        stable = [v.strip() for v in (several or one or "").split(",") if _PLAIN.fullmatch(v.strip())]
        if stable:
            found.append((max(stable, key=version_tuple), needs, constraint, rest))
    if not found:
        return None
    newest = max((f[0] for f in found), key=version_tuple)
    _, needs, constraint, rest = next(f for f in found if f[0] == newest)
    entry = {"release": newest, "needs": needs, "constraint": constraint}
    fixed = _FIXED_TO.search(rest)
    has = f"; this site has {fixed.group(1)}" if fixed else ""
    if needs == "php":
        m = re.search(r"your php version \(([^;)]+)", rest)
        return {**entry, "reason": "php-version",
                "message": f"{package} {newest} needs PHP {constraint}" + (f"; this site has {m.group(1)}." if m else ".")}
    if needs.startswith("ext-"):
        return {**entry, "reason": "php-extension",
                "message": f"{package} {newest} needs the PHP extension {needs[4:]}, which is missing."}
    if needs.startswith("contao/"):
        return {**entry, "reason": "contao-version",
                "message": f"{package} {newest} needs {needs} {constraint}{has}."}
    return {**entry, "reason": "other-package", "message": f"{package} {newest} needs {needs} {constraint}{has}."}


def plugin_allowed(package: str, allow) -> bool:
    """Is a Composer plugin decided on in `allow-plugins`? An explicit false counts: Composer then
    skips the plugin; only one it finds no entry for stops the installation."""
    if isinstance(allow, bool):
        return True
    return any(fnmatch.fnmatchcase(package, pattern) for pattern in (allow or {}))


# --- composer.lock ----------------------------------------------------------------------


def _lock_packages(lock: dict) -> list[dict]:
    return [p for key in ("packages", "packages-dev") for p in (lock or {}).get(key) or [] if isinstance(p, dict)]


def locked_versions(lock: dict) -> dict:
    return {p.get("name"): p.get("version") for p in _lock_packages(lock) if p.get("name")}


def locked_types(lock: dict) -> dict:
    return {p.get("name"): p.get("type") for p in _lock_packages(lock) if p.get("name")}


def self_version_siblings(lock: dict, packages) -> set:
    """Packages bound to one of `packages` by `self.version`, in both directions, transitively.

    `self.version` stays literal in composer.lock, so the bond is exact: scheb/2fa-backup-code
    requires scheb/2fa-bundle at self.version and cannot move without it.
    """
    edges = {}
    for p in _lock_packages(lock):
        for target, constraint in (p.get("require") or {}).items():
            if constraint == "self.version":
                edges.setdefault(p["name"], set()).add(target)
                edges.setdefault(target, set()).add(p["name"])
    start = set(packages)
    seen, todo = set(start), list(start)
    while todo:
        for nxt in edges.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen - start


def contao_packages(lock: dict) -> list[str]:
    """The `contao` scope: the core bundle, its self.version siblings and contao/conflicts.

    The same list the Contao Manager updates for Contao itself. [] when the core is not locked.
    """
    versions = locked_versions(lock)
    if CORE not in versions:
        return []
    out = [CORE]
    if CONFLICTS in versions:
        out.append(CONFLICTS)
    return out + sorted(self_version_siblings(lock, [CORE]))


def branch_change_refusal(package: str, installed, fix) -> str | None:
    """Why `package` may not move alone to the branch of `fix`; None when it may.

    Contao's and Symfony's packages are released together, so moving one of them leaves a
    mixed state. Below 1.0 a new minor version may break its interface, like a new major.
    """
    if package.startswith(("contao/", "symfony/")):
        return "its packages are released together and must move together; that is a step of its own"
    if version_tuple(installed)[:1] == (0,):
        return "in 0.x versions a new minor version may break its interface"
    if version_tuple(installed)[:1] != version_tuple(fix)[:1]:
        return "that is a new major version"
    return None


def branch_of(version) -> str | None:
    t = version_tuple(version)
    return f"{t[0]}.{t[1]}" if len(t) >= 2 else None


def branch_constraints(lock: dict, packages, moves: dict | None = None) -> list[str]:
    """`name:major.minor.*` for every package with a release version, so Composer stays on its branch.

    A dev version or a package not in the lock goes on the list as it is. `moves` names the
    packages that change to another branch: {name: "major.minor"}.
    """
    versions = locked_versions(lock)
    out = []
    for name in packages:
        branch = (moves or {}).get(name) or branch_of(versions.get(name))
        out.append(f"{name}:{branch}.*" if branch else name)
    return out


# --- version jumps ------------------------------------------------------------------------

_WHY_CORE = re.compile(r"^(\S+) (\S+) (requires|conflicts) " + re.escape(CORE) + r" \((.+)\)$")


def _part_allows(part: str, v: tuple) -> bool | None:
    """One piece of a composer.json constraint: `^5.3`, `~5.3.0`, `5.3.*`, `>=5.3`, `5.7.20`, `*`."""
    part = re.sub(r"-(dev|stable)$", "", part)
    if part == "*":
        return True
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)\.[*xX]", part)
    if m:
        prefix = version_tuple(m.group(1))
        return v[:len(prefix)] == prefix
    m = re.fullmatch(r"([\^~])v?(\d+(?:\.\d+)*)", part)
    if not m:
        return version_matches(".".join(map(str, v)), part)
    low = version_tuple(m.group(2))
    if m.group(1) == "~":
        keep = max(len(low) - 1, 1)
    else:  # ^ holds everything up to the first number that is not 0
        keep = next((i + 1 for i, n in enumerate(low) if n), len(low))
    high = low[:keep - 1] + (low[keep - 1] + 1,)
    return _padded(low) <= _padded(v) < _padded(high)


def allows(constraint, version) -> bool | None:
    """Does a composer.json constraint allow this release? None when it cannot be read.

    Ranges with a hyphen and branch names are not read: None, not a guess.
    """
    v = version_tuple(version)
    text = str(constraint or "").strip()
    if not v or not text:
        return None
    verdicts = []
    for alternative in re.split(r"\s*\|\|?\s*", text):
        alternative = re.sub(r"@\w+", "", alternative).strip() or "*"
        if " - " in alternative:
            verdicts.append(None)
            continue
        alternative = re.sub(r"([<>=!]+)\s+", r"\1", alternative)
        parts = [_part_allows(p, v) for p in re.split(r"[,\s]+", alternative) if p]
        verdicts.append(False if False in parts else None if None in parts else True)
    return True if True in verdicts else None if None in verdicts else False


def raised_constraint(constraint, version) -> str:
    """The same notation for the branch of `version` when the constraint excludes it, else as it is.

    One that cannot be read stays too: Composer then says whether it fits.
    """
    if allows(constraint, version) is not False:
        return constraint
    branch = branch_of(version)
    if re.fullmatch(r"v?\d+\.\d+\.\*", constraint or ""):
        return f"{branch}.*"
    return f"~{branch}.0" if re.fullmatch(r"~v?\d+\.\d+\.\d+", constraint or "") else f"^{branch}"


def core_blockers(text: str, lock: dict, target: str) -> list[dict]:
    """Installed packages that exclude Contao `target`: [{"package", "installed", "constraint", "relation", "on"}].

    `composer why-not contao/core-bundle X` names those bound to the core, conflicts included. One that is bound
    only to another Contao package, such as contao/manager-bundle, is read from composer.lock.
    Contao's own packages move along, and the project's own constraints are rewritten by the plan.
    """
    versions, moving = locked_versions(lock), set(contao_packages(lock))
    out = {}
    for line in (text or "").splitlines():
        m = _WHY_CORE.match(" ".join(line.split()))
        if m and m.group(1) in versions and m.group(1) not in moving:
            out[m.group(1)] = {"package": m.group(1), "installed": versions[m.group(1)], "constraint": m.group(4),
                               "relation": m.group(3), "on": CORE}
    for p in lock.get("packages") or []:
        if p["name"] in out or p["name"] in moving:
            continue
        for name, constraint in (p.get("require") or {}).items():
            if name in moving and name != CONFLICTS and allows(constraint, target) is False:
                out[p["name"]] = {"package": p["name"], "installed": versions[p["name"]], "constraint": constraint,
                                  "relation": "requires", "on": name}
                break
    return list(out.values())
