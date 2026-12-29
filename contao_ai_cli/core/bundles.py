"""Installing and updating the contao-ai bundles on a site (moved out of the connect wizard)."""
import json
import re
import shlex
import urllib.request

from contao_ai_cli.cli.helpers import (
    BACKEND_BUNDLE, CORE_BUNDLE, COMPOSER_TIMEOUT,
    detect_contao_manager, get_installed_package_versions,
    get_missing_allow_plugins, is_newer_version, set_allow_plugins, version_tuple,
)
from contao_ai_cli.utils.contao_backend import ContaoBackendError, stderr_excerpt

BUNDLES = {"core": CORE_BUNDLE, "backend": BACKEND_BUNDLE}

# The constraint written into composer.json -- per bundle, the range its README recommends.
# A plain `composer require <pkg>` would write `^0.x`, and `^<latest>` (v0.21.0-v0.21.1)
# overwrote `>=0.2 <1.0`: either caps the next minor for the Contao Manager
# and `composer update`.
# v1.0.0: the core bundle is 1.x, where `^1.0` reaches every minor; a site still on
# `>=0.2 <1.0` gets it on its next `bundle update core`. The backend bundle is still 0.x,
# so its range stays open across 0.x and into a later 1.x.
CONSTRAINTS = {"core": "^1.0", "backend": ">=0.1 <2.0"}
REQUIREMENTS = {name: f"{BUNDLES[name]}:{CONSTRAINTS[name]}" for name in BUNDLES}

# A bundle brings its own dependencies along. Without -w Composer may change only the
# named package, so a release that raises one of them (backend v0.11.0 needs symfony/ai
# ^0.14) resolved to the old version instead. -w, not -W: root
# requirements -- Contao itself -- stay where they are. --minimal-changes moves only the
# transitive packages that have to move; Composer knows it since 2.7, older ones get -w alone.
WITH_DEPENDENCIES = "--update-with-dependencies"
MINIMAL_CHANGES = "--minimal-changes"
_NO_MINIMAL_CHANGES = '"--minimal-changes" option does not exist'
# installed.json keeps a package's pretty name, case included (Composer 1 allowed capitals).
_PACKAGE_NAME = re.compile(r"[a-z0-9_.-]+/[a-z0-9_.-]+", re.IGNORECASE)


def get_package_releases(package: str) -> list[str] | None:
    """Every version Packagist's /p2/ metadata lists for a package, or None when unreachable.

    /p2/ is the source Composer resolves against. None and [] stay apart: "could not
    look" must never read as "nothing newer".
    """
    try:
        req = urllib.request.Request(f"https://repo.packagist.org/p2/{package}.json",
                                     headers={"User-Agent": "contao-ai-cli"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
        return [str(r["version"]) for r in data["packages"][package] if "version" in r]
    except Exception:  # noqa: BLE001
        return None


def get_bundle_latest_version(package: str) -> str | None:
    """Latest stable version from Packagist's /p2/ metadata (the source Composer resolves against)."""
    releases = get_package_releases(package)
    stable = [v for v in releases or [] if "dev" not in v]
    return stable[0].lstrip("v") if stable else None


# A plain x.y.z tag. Release candidates, betas and dev branches never count as a patch.
_STABLE_RELEASE = re.compile(r"v?\d+\.\d+\.\d+")


def _stable_releases(releases) -> list[str]:
    return [v.lstrip("v") for v in releases if _STABLE_RELEASE.fullmatch(v)]


def is_plain_release(version) -> bool:
    """Exactly x.y.z (a leading v allowed). Anything else -- 5.7, 5.7.19.1, an RC, a dev
    branch -- is not judged at all, so it can never be called current or outdated."""
    return bool(_STABLE_RELEASE.fullmatch(str(version or "").strip()))


def newest_patch(version, releases) -> str | None:
    """The highest stable release on the branch (major.minor) of `version`, or None.

    A newer branch is never the answer: moving from 5.7 to 6.0 is a version jump,
    not a patch, and reporting it as "update available" would invite one.
    """
    if not is_plain_release(version):
        return None
    current = version_tuple(version)
    same = [v for v in _stable_releases(releases) if version_tuple(v)[:2] == current[:2]]
    return max(same, key=version_tuple) if same else None


def newer_branches(version, releases) -> list[str]:
    """The newest stable release of every branch above the one `version` is on, oldest first."""
    if not is_plain_release(version):
        return []
    current = version_tuple(version)
    best: dict[tuple, str] = {}
    for v in _stable_releases(releases):
        branch = version_tuple(v)[:2]
        if branch > current[:2] and (branch not in best or version_tuple(v) > version_tuple(best[branch])):
            best[branch] = v
    return [best[b] for b in sorted(best)]


def composer_command(backend, phar_path: str | None) -> str:
    """How Composer is reached on this site: the manager's passthrough, or plain composer.

    One implementation, because `health` now reports this string for a caller to
    use by hand (issue #58) and `composer_bundle` runs it. Two copies would be a
    documented command that is not the one we execute.
    """
    if phar_path:
        return f"{shlex.quote(backend.php_path)} {shlex.quote(phar_path)} composer"
    return "composer"


def composer_bundle(backend, requirement: str, action: str, phar_path: str | None = None,
                    timeout: int = COMPOSER_TIMEOUT) -> dict:
    """composer require|update through the Contao Manager's passthrough when there is one."""
    if action not in ("require", "update"):
        raise ValueError(f"Unsupported composer action: {action!r}")
    composer = composer_command(backend, phar_path)
    target = requirement if action == "require" else requirement.split(":", 1)[0]
    command = f"{composer} {action} {shlex.quote(target)} --no-interaction"
    if action != "require":
        return backend.run_raw(command, timeout=timeout)
    try:
        return backend.run_raw(f"{command} {WITH_DEPENDENCIES} {MINIMAL_CHANGES}", timeout=timeout)
    except ContaoBackendError as e:
        # Matched on Composer's own wording, not on the flag: the flag can also show up in
        # the report of a real resolution failure, and that must not be retried with the
        # looser flags.
        if _NO_MINIMAL_CHANGES not in f"{e} {e.stderr or ''}":
            raise
    return backend.run_raw(f"{command} {WITH_DEPENDENCIES}", timeout=timeout)


def installed_snapshot(backend) -> dict[str, str] | None:
    """Every installed package and its version, or None when no package could be read."""
    php_code = (
        'if(($d=json_decode(@file_get_contents("vendor/composer/installed.json"),true))'
        '&&isset($d["packages"])){'
        'foreach($d["packages"] as $p)echo $p["name"]," ",$p["version"],"\\n";}'
    )
    # Any failure means "unknown", like get_installed_package_versions: the snapshot only
    # adds to the answer and must never be what breaks an install.
    try:
        out = backend.run_raw(f"{shlex.quote(backend.php_path)} -r '{php_code}'")["stdout"]
    except Exception:  # noqa: BLE001
        return None
    # Only lines that look like a package: a start-up warning on stdout (e.g. imagick) is a
    # "name version" line too, and two identical warning sets would read as {} -- "nothing
    # else moved" -- where the truth is "unknown".
    snapshot = {}
    for line in out.splitlines():
        name, _, version = line.strip().partition(" ")
        if _PACKAGE_NAME.fullmatch(name) and version:
            snapshot[name] = version
    return snapshot or None


def dependency_changes(before: dict | None, after: dict | None, package: str) -> dict | None:
    """What moved besides the bundle: {name: {"from": old, "to": new}}, None = not readable.

    With -w a bundle update can move shared packages (symfony/*), so the answer names
    them instead of leaving the caller to diff the lock file. None and {} are kept
    apart on purpose: "could not tell" must not read as "nothing else changed".
    """
    if before is None or after is None:
        return None
    return {name: {"from": before.get(name), "to": after.get(name)}
            for name in sorted(before.keys() | after.keys())
            if name != package and before.get(name) != after.get(name)}


# A migration dumps the database first; on a large site that alone outlasts run()'s 60 s.
MIGRATE_TIMEOUT = 600


_TABLE_STATEMENT = re.compile(r"^\s*(CREATE|ALTER) TABLE (?:IF NOT EXISTS )?`?(\w+)`?", re.I)


def _touched_tables(events) -> dict:
    """{"created": [...], "changed": [...]} from the schema statements that went through."""
    found = {"CREATE": set(), "ALTER": set()}
    for e in events:
        m = _TABLE_STATEMENT.match(str(e.get("command") or ""))
        if m and e.get("type") == "schema-result" and e.get("isSuccessful"):
            found[m.group(1).upper()].add(m.group(2))
    return {"created": sorted(found["CREATE"]), "changed": sorted(found["ALTER"] - found["CREATE"])}


def run_migrations(backend, tables: bool = False) -> dict:
    """`contao:migrate` after Composer (v1.7.0), and what it did.

    Until then `bundle install backend` answered ok while the bundle's columns in tl_user
    were still missing. Run, not merely reported: Contao
    dumps the database before it migrates (`backup`, skipped when there is nothing to
    do), and without interaction it leaves out DROP statements -- columns and tables are
    added, nothing is deleted. ndjson is the same on 5.3, 5.7 and 6.0.

    Read from Contao's MigrateCommand: `error`/`problem` come with
    exit 1, and the reason is on stdout -- hence `check=False`. A migration that fails
    yields `isSuccessful: false` and Contao carries on with exit 0; that is an error here
    too. Not a restart: "Expected … got …" (UnexpectedPendingMigrationException) makes
    Contao run the migrations again. A failed schema statement is retried; one that
    still fails ends the run with exit 1 and no error event -- its own `schema-result`
    carries the reason.

    `tables=True` adds the tables the schema update created or changed. `unreadable` is set when
    the output held no event at all: the zeros then say nothing about the database.
    """
    command = f"{shlex.quote(backend.php_path)} bin/console contao:migrate --no-interaction --format=ndjson"
    try:
        result = backend.run_raw(command, timeout=MIGRATE_TIMEOUT, check=False)
    except ContaoBackendError as e:
        return {"error": str(e)}

    events = []
    for line in result["stdout"].splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)

    report = {
        "migrations": sum(1 for e in events if e.get("type") == "migration-result" and e.get("isSuccessful")),
        "schemaChanges": sum(1 for e in events if e.get("type") == "schema-result" and e.get("isSuccessful")),
        "backup": next((e.get("name") for e in events if e.get("type") == "backup-result"), None),
    }
    if not events:  # Contao reports what is pending even when that is nothing
        report["unreadable"] = True
    if tables:
        report["tables"] = _touched_tables(events)
    warnings = [str(e["message"]) for e in events if e.get("type") == "warning" and e.get("message")]
    if warnings:
        report["warnings"] = warnings

    problems = [str(e.get("message")) for e in events if e.get("type") in ("error", "problem") and e.get("message")]
    problems += [f"migration failed: {e.get('message')}" for e in events
                 if e.get("type") == "migration-result" and not e.get("isSuccessful")
                 and not str(e.get("message", "")).startswith("Expected ")]
    if result["returncode"] != 0:
        # A schema statement that still fails after Contao's retries exits 1 without an
        # error event; its reason is in the last failed schema-result.
        succeeded = {e.get("command") for e in events if e.get("type") == "schema-result" and e.get("isSuccessful")}
        failed = {}
        for e in events:
            if e.get("type") == "schema-result" and not e.get("isSuccessful") and e.get("command") not in succeeded:
                failed[e.get("command")] = f"schema change failed: {e.get('command')}: {e.get('message', '')}".rstrip(": ")
        problems += list(failed.values())
    if result["returncode"] != 0 and not problems:
        problems.append(f"exit {result['returncode']}" + (f": {stderr_excerpt(result['stderr'])}" if result["stderr"] else ""))
    if problems:
        report["error"] = "; ".join(problems)
    return report


def install_bundle(backend, name: str, action: str, allow_plugins: bool = False) -> dict:
    """
    Install or update a bundle and report only what can be read back afterwards.

    Moved out of the connect wizard. Writing allow-plugins into the project
    composer.json was a yes/no question there; here it is the explicit --allow-plugins,
    so an agent has to ask the user before it passes it.
    """
    package = BUNDLES[name]
    base = {"bundle": name, "package": package}

    # Probed before anything else: every helper below this
    # catches ContaoBackendError on its own and answers "nothing found", so an
    # unreachable server used to read as "composer.json does not allow
    # <plugins>" -- a refusal about the wrong thing entirely.
    try:
        backend.run("--version")
    except ContaoBackendError as e:
        return {**base, "status": "error", "code": 1, "message": f"server not reachable: {e}"}

    before = get_installed_package_versions(backend, [package])[package]

    if action == "install" and before is not None:
        return {**base, "status": "ok", "changed": False, "installed": before,
                "message": f"{package} is already installed ({before})."}
    latest = None
    if action == "update":
        if before is None:
            return {**base, "status": "error", "code": 1,
                    "message": f"{package} is not installed. Use: bundle install {name}"}
        latest = get_bundle_latest_version(package)
        if latest is None:
            return {**base, "status": "error", "code": 1,
                    "message": "Could not reach Packagist, nothing was changed."}
        if not str(before).startswith("dev-") and not is_newer_version(latest, before):
            return {**base, "status": "ok", "changed": False, "installed": before,
                    "message": f"{package} {before} is up to date."}

    requirement = REQUIREMENTS[name]
    manager = detect_contao_manager(backend)
    written: list[str] = []
    try:
        if not manager["available"]:
            missing = get_missing_allow_plugins(backend)
            if missing and not allow_plugins:
                return {**base, "status": "error", "code": 1, "missingAllowPlugins": missing,
                        "message": "No Contao Manager found, and composer.json does not allow "
                                   f"{', '.join(missing)}. Nothing was changed. Pass --allow-plugins "
                                   "to write them into the project composer.json (ask the user first)."}
            if missing:
                set_allow_plugins(backend, missing)
                written = missing
        # Both install and update run `require` with the range -- `composer update`
        # never leaves the constraint already on disk, which is exactly the boundary
        # an update needs to cross (see CONSTRAINTS).
        snapshot_before = installed_snapshot(backend)
        composer_bundle(backend, requirement, "require",
                        manager["phar_path"] if manager["available"] else None)
        backend.run("cache:warmup --env=prod")
    except ContaoBackendError as e:
        failed = {**base, "status": "error", "code": 1, "allowPluginsWritten": written,
                  "message": f"{action} failed: {e}"}
        # The message carries an excerpt; Composer's whole report goes along
        # (v1.1.1), so a caller does not depend on what the excerpt kept.
        if e.stderr:
            failed["stderr"] = e.stderr
        return failed

    after = get_installed_package_versions(backend, [package])[package]
    also_changed = dependency_changes(snapshot_before, installed_snapshot(backend), package)
    if after is None:
        # What moved instead is the most useful thing to know here.
        return {**base, "status": "error", "code": 1, "allowPluginsWritten": written,
                "dependenciesChanged": also_changed,
                "message": f"Composer finished, but {package} is not installed afterwards."}

    migrate = run_migrations(backend)

    if action == "update" and str(after).lstrip("v") != str(latest).lstrip("v"):
        # Composer exits 0 with an older version when something else holds the newest back
        # (a PHP requirement, a locked dependency) -- and has rewritten composer.json and the
        # lock by then. Say so (it used to answer "nothing else was changed").
        return {**base, "status": "error", "code": 1, "allowPluginsWritten": written,
                "installed": after, "previous": before, "changed": after != before,
                "constraint": CONSTRAINTS[name], "dependenciesChanged": also_changed, "migrate": migrate,
                "message": f"Composer resolved {package} to {after}, not the newest {latest} -- another "
                           f"requirement (e.g. the PHP version or a locked dependency) holds it back. "
                           f"composer.json now requires {CONSTRAINTS[name]} and the lock file was updated."}

    result = {**base, "status": "ok", "changed": after != before, "installed": after,
              "previous": before, "via": "contao-manager" if manager["available"] else "composer",
              "constraint": CONSTRAINTS[name], "dependenciesChanged": also_changed, "migrate": migrate}
    if written:
        result["allowPluginsWritten"] = written
    if "error" in migrate:
        # The package is in place, the database is not: not ok, but say what is done.
        result.update(status="error", code=1,
                      message=f"{package} {after} is installed, but contao:migrate failed: {migrate['error']} "
                              f"-- run `contao-ai-cli contao migrate` once the cause is fixed"
                              + (f" (Contao dumped the database first: {migrate['backup']})." if migrate.get("backup") else "."))
    return result
