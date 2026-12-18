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
from contao_ai_cli.utils.contao_backend import ContaoBackendError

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
    found = locate(backend)
    state = {"present": found["present"], "installed": found["installed"],
             "latest": None, "update_available": None}
    if found["present"] is False:
        state["update_available"] = False
        return state
    if found["present"] is None:
        return state
    state["latest"] = (latest_lookup or latest_version)()
    if state["installed"] and state["latest"]:
        state["update_available"] = is_newer_version(state["latest"], state["installed"])
    return state
