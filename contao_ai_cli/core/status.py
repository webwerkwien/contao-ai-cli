"""
The state of a session: CLI, Contao, both bundles, bridge.

Built once and shared: `health` prints it, `connect` answers with it and derives
`next_steps` from it, and the update notice compares it (agent-driven
onboarding). Before, the wizard in `connect` asked its own questions and `health`
collected its own state, and the two could not agree on what "update available"
meant.
"""
from contao_ai_cli.cli.helpers import (
    BACKEND_BUNDLE, CONTAO_CORE_BUNDLE, CORE_BUNDLE, check_cli_update,
    detect_contao_manager, get_installed_package_versions, is_newer_version,
)
from contao_ai_cli.core import backend_bridge as bridge_mod, session as session_mod
from contao_ai_cli.core.manager import latest_version as manager_latest_version, manager_state
from contao_ai_cli.core.bundles import (
    composer_command, get_bundle_latest_version, get_package_releases, is_plain_release, newer_branches,
    newest_patch,
)
from contao_ai_cli.utils.contao_backend import ContaoBackend, ContaoBackendError

WARNING = (
    "contao-ai-cli can change or delete data on this site irreversibly. "
    "Make sure a current backup exists before anything is written."
)


def _bridge_state(installed: bool | None, configured: bool) -> str:
    """
    Boil "is the bundle there" and "does the session have a token" down to one word.

    Two separate conditions used to collapse into one message: `health` reported
    "not configured" whether the bundle was missing or merely keyless. That reads
    like "installed, needs a key" and sends you off to set a key that has nothing
    to install it into. So a missing bundle outranks everything, including a
    session that does carry a token - that combination is a real misconfiguration
    and worth saying out loud rather than hiding behind "ready".
    """
    if installed is False:
        return "not_installed"
    if configured:
        return "ready"
    if installed is True:
        return "not_configured"
    return "unknown"


def contao_release_state(installed: str | None) -> dict:
    """The installed Contao against the newest patch of its branch (v1.21.0).

    `latestPatch` and `update_available` stay null when the installed version cannot
    be read or compared, or Packagist cannot be reached: an unknown is never "current".
    A newer branch goes into `newerBranches` only; it is a version jump, not an update.
    """
    state = {"installed": installed, "latestPatch": None,
             "update_available": None, "newerBranches": None}
    if not is_plain_release(installed):
        return state
    releases = get_package_releases(CONTAO_CORE_BUNDLE)
    if releases is None:
        return state
    state["newerBranches"] = newer_branches(installed, releases)
    latest = newest_patch(installed, releases)
    if latest is not None:
        state["latestPatch"] = latest
        state["update_available"] = is_newer_version(latest, installed)
    return state


def collect_status(session_path: str) -> dict:
    """
    Gather the full picture for one session in a single call.

    Moved here unchanged in behaviour from `cli_health.py`: `health`,
    `connect` and the update notice all need exactly this, and a second copy is
    how "update available" used to mean two different things in two places.
    """
    cli_update = check_cli_update()
    cli_status = {
        "installed": cli_update["current"],
        "latest": cli_update["latest"],
        "up_to_date": not cli_update["update_available"],
    }
    # Always present, never omitted: a missing key would read as "no Contao
    # here", which is never the case - only "could not look".
    core_status: dict = {"reachable": False}
    contao_status: dict = contao_release_state(None)
    backend_status: dict = {"installed": None, "latest": None, "update_available": False}
    # How Composer is reached on this site. Reported because nothing else we ship
    # tells a caller how to install an extension this CLI does not manage, and
    # guessing it wrong on a Managed Edition means going behind the manager's back
    # (issue #58). `via` is None only when we could not look.
    composer_status: dict = {"via": None, "command": None,
                             "managerPhar": None, "managerBundle": None}
    # The Contao Manager's own version (v1.21.0). present None = could not look.
    manager_status: dict = {"present": None, "installed": None, "latest": None, "update_available": None}
    # None = could not look, which is not the same as "not installed".
    backend_installed: bool | None = None

    # Use ContaoBackend.from_session directly instead of _get_backend so a
    # missing/incomplete session doesn't sys.exit() - status must be reportable
    # even without an active SSH session.
    try:
        backend = ContaoBackend.from_session(session_path)
        # All three in one round-trip; they live in the same installed.json.
        versions = get_installed_package_versions(backend, [CORE_BUNDLE, BACKEND_BUNDLE, CONTAO_CORE_BUNDLE])
        installed = versions[CORE_BUNDLE]
        # Read before contao_status: a test double that hands back an
        # incomplete dict (missing CONTAO_CORE_BUNDLE) must not erase a
        # backend-bundle reading that was already made.
        backend_installed = versions[BACKEND_BUNDLE] is not None
        contao_status = contao_release_state(versions.get(CONTAO_CORE_BUNDLE))
        latest = get_bundle_latest_version(CORE_BUNDLE)
        core_status = {
            "reachable": True,
            "installed": installed,
            "latest": latest,
            "update_available": is_newer_version(latest, installed),
            "up_to_date": installed is not None and latest is not None
                          and not is_newer_version(latest, installed),
        }
        backend_latest = get_bundle_latest_version(BACKEND_BUNDLE)
        backend_status = {
            "installed": versions[BACKEND_BUNDLE],
            "latest": backend_latest,
            "update_available": is_newer_version(backend_latest, versions[BACKEND_BUNDLE]),
        }
        manager = detect_contao_manager(backend)
        phar = manager["phar_path"] if manager["available"] else None
        composer_status = {
            "via": "contao-manager" if phar else "composer",
            "command": composer_command(backend, phar),
            # The raw signals, because `via` alone cannot tell "no manager anywhere"
            # from "a manager that cannot be driven from here" (issue #59). Detection
            # stays as it is: `install_bundle` decides the same way, and the reported
            # command has to be the one that would actually run.
            "managerPhar": manager["phar_path"],
            "managerBundle": manager["manager_bundle"],
        }
        manager_status = manager_state(backend, latest_lookup=manager_latest_version)
        if manager["phar_path"] and not manager["available"]:
            composer_status["note"] = (
                "A Contao Manager phar is present but its config directory is missing, so "
                "the passthrough cannot be used from here. On a Managed Edition a plain "
                "`composer require` writes into composer.json past the manager -- open the "
                "manager once in the browser, or install through it."
            )
        elif not manager["phar_path"] and manager["manager_bundle"]:
            composer_status["note"] = (
                "Managed Edition (contao/manager-bundle is in the lock file) with no Contao "
                "Manager installed. Plain composer is the only route here and the right one."
            )
    except ContaoBackendError as e:
        core_status = {"reachable": False, "reason": f"no active session ({e})"}
    except Exception as e:  # noqa: BLE001 - a status must never kill the command that asks
        core_status = {"reachable": False, "reason": str(e)}

    cfg = session_mod.load_session(session_path)
    configured = bool(cfg.get("bridge_url") and cfg.get("bridge_token"))
    bridge_status = {
        "state": _bridge_state(backend_installed, configured),
        "installed": backend_installed,
        "configured": configured,
    }
    if configured:
        bridge_status["url"] = cfg["bridge_url"]
        bridge_status["token"] = bridge_mod.mask_token(cfg["bridge_token"])

    return {"cli": cli_status, "contao": contao_status, "core": core_status,
            "backend": backend_status, "bridge": bridge_status,
            "composer": composer_status, "manager": manager_status,
            "update": {k: v for k, v in (cfg.get("update") or {}).items()} if isinstance(cfg.get("update"), dict) else {}}


def next_steps(state: dict, session_name: str | None, always_backup: bool = True) -> list[dict]:
    """What to do after `connect`, in order. The agent confirms each one in chat.

    `health` asks too (v1.8.0) with `always_backup=False`: a backup leads the list only
    when a `bundle` step follows, not on every look at the status.
    """
    prefix = cli_prefix(session_name)
    backup = {"command": f"{prefix} backup create", "optional": False,
              "reason": "A database backup before anything is written."}
    steps = [backup]

    core = state.get("core", {})
    if core.get("reachable"):
        installed = core.get("installed")
        if installed is None:
            steps.append({"command": f"{prefix} bundle install core", "optional": False,
                          "reason": "contao-ai-core-bundle is missing; without it only Contao's own console commands work."})
        elif core.get("update_available") and not str(installed).startswith("dev-"):
            steps.append({"command": f"{prefix} bundle update core", "optional": False,
                          "reason": f"contao-ai-core-bundle {installed} -> {core.get('latest')}."})

    cli = state.get("cli", {})
    if not cli.get("up_to_date", True):
        steps.append({"command": "contao-ai-cli self-update", "optional": False,
                      "reason": f"contao-ai-cli {cli.get('installed')} -> {cli.get('latest')}."})

    manager = state.get("manager", {})
    if manager.get("update_available"):
        # Never part of a Contao update and needs no database backup: one file is swapped,
        # and the manager keeps the old one. First, because it brings its own Composer.
        steps.append({"command": f"{prefix} manager update --yes", "optional": True,
                      "reason": f"Contao Manager {manager.get('installed')} -> {manager.get('latest')}. "
                                "Separate from Contao; it brings its own Composer, so update it before "
                                "Contao. Ask the user."})

    bridge = state.get("bridge", {})
    if core.get("reachable") and state.get("backend", {}).get("installed") is None:
        steps.append({"command": f"{prefix} bundle install backend", "optional": True,
                      "reason": "Only for bulk jobs: clone page trees, rewrite or translate whole archives in one call. Ask the user."})
    elif bridge.get("state") == "not_configured":
        steps.append(bridge_step(prefix))

    # Of the steps above only `bundle …` writes on the server; self-update and the bridge do not.
    # Before an optional install only, the backup is optional too.
    if not always_backup:
        bundles = [s for s in steps if s["command"].startswith(f"{prefix} bundle ")]
        if not bundles:
            steps.remove(backup)
        elif all(s["optional"] for s in bundles):
            backup["optional"] = True
    return steps


def cli_prefix(session_name: str | None) -> str:
    """`contao-ai-cli --session <name>` for a suggested command, quoted when the name or
    path has a space -- a Windows user directory often does. Double quotes
    work in bash, PowerShell and cmd alike."""
    if not session_name:
        return "contao-ai-cli"
    arg = f'"{session_name}"' if any(c.isspace() for c in session_name) else session_name
    return f"contao-ai-cli --session {arg}"


def bridge_step(prefix: str = "contao-ai-cli") -> dict:
    """The optional second half of the bridge (v1.8.0).

    Generating the token in the back end looked like the whole setup: `health` then said
    `not_configured` and nothing said what was missing.
    Optional, and said why: only `bridge clone`/`bridge rewrite` from the terminal use it
    -- the back-end chat and every SSH command work without it. The token goes on stdin,
    not into the command line, where the process list would show it.
    """
    return {"command": f"{prefix} bridge configure --url https://<site> --token-stdin --test", "optional": True,
            "reason": "Only needed for `bridge clone` / `bridge rewrite` from the terminal; the back-end chat and "
                      "all other commands work without it. The user generates the token in the back end (User "
                      "profile -> AI agent -> CLI bridge token -> Generate), then either runs the same command "
                      "without --token-stdin in a terminal (hidden prompt) or pastes it in chat for you to pipe in."}
