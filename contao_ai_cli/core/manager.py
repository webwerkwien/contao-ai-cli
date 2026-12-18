"""
The Contao Manager itself: which version is installed, which is the newest (v1.21.0).

Kept apart from Contao on purpose. The manager is one phar file with its own
release cycle, and it brings the Composer that every passthrough run uses. Updating
it touches neither the database nor a package, so it never shares a run with a
Contao update.
"""
import json
import re
import shlex
import urllib.request

from contao_ai_cli.cli.helpers import MANAGER_PHAR_CANDIDATES, is_newer_version
from contao_ai_cli.core.bundles import is_plain_release
from contao_ai_cli.utils.contao_backend import ContaoBackendError, stderr_excerpt

# The channel the manager's own self-update reads for a release build.
VERSION_URL = "https://download.contao.org/contao-manager/stable/contao-manager.version"

# `--version` prints this line; PHP start-up warnings can come before it. A development
# build prints a placeholder instead of a number, which counts as unreadable.
_VERSION_LINE = re.compile(r"^Contao Manager (\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?)\s*$", re.M)
_VERSION = re.compile(r"\d+\.\d+\.\d+(?:-[a-z0-9-]+)?")


def parse_version(output: str) -> str | None:
    match = _VERSION_LINE.search(output or "")
    return match.group(1) if match else None


def locate(backend) -> dict:
    """The manager's phar and its version, in one round trip.

    `present` is None when the server could not be asked: "could not look" must not
    read as "no manager here".
    """
    php = shlex.quote(backend.php_path)
    candidates = " ".join(shlex.quote(p) for p in MANAGER_PHAR_CANDIDATES)
    probe = (f'( for p in {candidates}; do if [ -f "$p" ]; then echo "phar=$p"; '
             f'{php} "$p" --version --no-ansi 2>&1; break; fi; done; true )')
    try:
        out = backend.run_raw(probe)["stdout"]
    except ContaoBackendError:
        return {"present": None, "phar": None, "installed": None}
    phar = next((line.strip()[5:] for line in out.splitlines() if line.strip().startswith("phar=")), None)
    if not phar:
        return {"present": False, "phar": None, "installed": None}
    return {"present": True, "phar": phar, "installed": parse_version(out)}


def latest_version() -> str | None:
    """The newest release on the stable channel, or None when it cannot be read."""
    try:
        req = urllib.request.Request(VERSION_URL, headers={"User-Agent": "contao-ai-cli"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
        version = str(data["version"])
    except Exception:  # noqa: BLE001 - any failure is "unknown"
        return None
    return version if _VERSION.fullmatch(version) else None


def manager_state(backend, latest_lookup=None) -> dict:
    """`manager` in `health --json`: present, installed, latest, update_available.

    `update_available` is null whenever one side is unknown, never false: a lookup that
    failed must not read as "current". Without a manager it is false -- there is
    nothing to update.
    """
    return _state(locate(backend), latest_lookup)


def _state(found: dict, latest_lookup=None) -> dict:
    state = {"present": found["present"], "installed": found["installed"],
             "latest": None, "update_available": None}
    if found["present"] is False:
        state["update_available"] = False
        return state
    if found["present"] is None:
        return state
    state["latest"] = (latest_lookup or latest_version)()
    # A pre-release on either side cannot be compared; unknown, not "current".
    if is_plain_release(state["installed"]) and is_plain_release(state["latest"]):
        state["update_available"] = is_newer_version(state["latest"], state["installed"])
    return state


def status_report(backend, latest_lookup=None) -> dict:
    """`manager status`: the state from `health`, with the phar it was read from."""
    found = locate(backend)
    if found["present"] is None:
        return {"status": "error", "code": 1, "present": None,
                "message": "Server not reachable, the Contao Manager could not be looked for."}
    report = {"status": "ok", **_state(found, latest_lookup), "phar": found["phar"]}
    if report["present"] and report["update_available"] is None:
        report["message"] = ("Whether an update is available is unknown: "
                             + ("the installed version could not be read or compared."
                                if not is_plain_release(report["installed"])
                                else "the newest version could not be read from download.contao.org."
                                if report["latest"] is None
                                else f"the newest version {report['latest']} cannot be compared."))
    return report


# The manager downloads about 25 MB and checks its hash; generous, as for Composer.
SELF_UPDATE_TIMEOUT = 300


def backup_path(phar: str) -> str:
    """Where `self-update` leaves the old phar: the manager's config directory, `-old` added."""
    name = phar.rsplit("/", 1)[-1]
    for extension in (".phar.php", ".phar"):
        if name.endswith(extension):
            return f"contao-manager/{name[:-len(extension)]}-old{extension}"
    return f"contao-manager/{name}-old"


def _backup_version(backend, path: str) -> str | None:
    php = shlex.quote(backend.php_path)
    try:
        out = backend.run_raw(f"[ -f {shlex.quote(path)} ] && {php} {shlex.quote(path)} --version --no-ansi 2>&1; true",
                              check=False)["stdout"]
    except ContaoBackendError:
        return None
    return parse_version(out)


def update(backend, yes: bool = False, latest_lookup=None) -> dict:
    """`manager update`: the manager's own `self-update`, then the version read back.

    Success is the new version reading back, not the exit code: `self-update` exits 0
    with "Already up-to-date." while its cached newest version (kept up to an hour)
    is behind. Without `yes` nothing is run on the server.
    """
    found = locate(backend)
    if found["present"] is None:
        return {"status": "error", "code": 1, "changed": False,
                "message": "Server not reachable, nothing was changed."}
    if not found["present"]:
        return {"status": "error", "code": 1, "changed": False,
                "message": "No Contao Manager on this site, so there is nothing to update. "
                           "Composer is used directly here."}
    phar, previous = found["phar"], found["installed"]
    if previous is None:
        return {"status": "error", "code": 1, "changed": False, "phar": phar,
                "message": f"The version of {phar} could not be read, nothing was changed."}
    latest = (latest_lookup or latest_version)()
    if latest is None:
        return {"status": "error", "code": 1, "changed": False, "phar": phar, "previous": previous,
                "message": "Could not read the newest version from download.contao.org, nothing was changed."}

    if not (is_plain_release(previous) and is_plain_release(latest)):
        return {"status": "error", "code": 1, "changed": False, "phar": phar, "previous": previous,
                "latest": latest, "message": f"Cannot compare {previous} with {latest} (not both x.y.z "
                                             "releases), nothing was changed."}

    result = {"status": "ok", "changed": False, "previous": previous, "installed": previous,
              "latest": latest, "backup": None, "phar": phar}
    if not is_newer_version(latest, previous):
        return {**result, "message": f"Contao Manager {previous} is up to date."}
    if not yes:
        return {**result, "dryRun": True,
                "message": f"Would update the Contao Manager {previous} -> {latest} with its own "
                           "self-update. Contao, its packages and the database are not touched. "
                           "Nothing was changed; run again with --yes."}

    php = shlex.quote(backend.php_path)
    try:
        run = backend.run_raw(f"{php} {shlex.quote(phar)} self-update --no-interaction --no-ansi",
                              timeout=SELF_UPDATE_TIMEOUT, check=False)
    except ContaoBackendError as e:
        return {**result, "status": "error", "code": 1, "installed": None,
                "message": f"self-update did not finish ({e}). Read the version with "
                           "`manager status` before trying again."}

    after = locate(backend)["installed"]
    backup = backup_path(phar)
    output = "\n".join(part for part in (run["stdout"].strip(), run["stderr"].strip()) if part)
    result.update(installed=after, changed=after is not None and after != previous,
                  backup=backup if _backup_version(backend, backup) == previous else None)

    if after == latest:
        return {**result, "message": f"Contao Manager updated from {previous} to {after}."}
    failed = {**result, "status": "error", "code": 1}
    if output:
        failed["stderr"] = output
    if run["returncode"] != 0:
        failed["message"] = f"self-update failed: {stderr_excerpt(output)}"
    elif "Already up-to-date" in output and after == previous:
        failed["message"] = (f"The Contao Manager answered \"Already up-to-date\" although {latest} is "
                             "out: it keeps the newest version it saw for up to an hour. Nothing was "
                             "changed; try again later.")
    elif after is None:
        failed["message"] = "self-update finished, but the manager's version could not be read back."
    else:
        failed["message"] = f"self-update finished, but the manager reports {after}, not {latest}."
    return failed
