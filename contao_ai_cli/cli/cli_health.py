"""
health command — show update status for the CLI itself, the core-bundle on
the connected server, and the bridge. Read-only; reports only.

To install updates use `contao-ai-cli self-update` and `contao-ai-cli bundle update`
(since v0.21.0; before, a re-connect ran a wizard) — `health` is a passive view to
decide whether you need to.

The bridge line reports three states rather than two, because "not configured"
used to cover both a missing contao-ai-backend-bundle and a present one without
a token, and the two need opposite next steps.
"""
import click

from contao_ai_cli.core import session as session_mod
from contao_ai_cli.core.bundles import is_plain_release
from pathlib import Path

from contao_ai_cli.core.status import _bridge_state, collect_status, next_steps  # noqa: F401 - _bridge_state kept importable here for test_health.py
from .helpers import BACKEND_BUNDLE, _output


def _session_name(session_path: str | None) -> str | None:
    """What `--session` should say in a suggested command: the name for a session in the
    default directory, the path for any other file, nothing for the default session."""
    if not session_path or Path(session_path) == Path(session_mod.DEFAULT_SESSION_FILE):
        return None
    if Path(session_path).parent == Path(session_mod.DEFAULT_SESSION_FILE).parent:
        return Path(session_path).stem
    return session_path


@click.command()
# Also after the command (v1.11.1): the guide and README wrote `health --json` since v1.1.0,
# and only the global form before the command worked — found following the guide.
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def health(ctx, as_json):
    """Show CLI, core-bundle and bridge status (read-only)."""
    as_json = as_json or (ctx.obj or {}).get("as_json")

    session_path = ctx.obj.get("session") or session_mod.DEFAULT_SESSION_FILE
    result = collect_status(session_path)
    cli_status, contao_status = result["cli"], result["contao"]
    core_status, bridge_status = result["core"], result["bridge"]

    if as_json:
        # The same list `connect` answers with (v1.8.0): `not_configured` alone did not say
        # what to do, nor that it is optional.
        _output({**result, "nextSteps": next_steps(result, _session_name(ctx.obj.get("session")),
                                                    always_backup=False)}, True)
        return

    # Pretty text output
    click.echo()
    click.echo(click.style("contao-ai-cli health", bold=True))
    # ASCII separator — Unicode box-drawing chars (─) blow up under
    # Windows cp1252 default console encoding.
    click.echo("-" * 50)

    cli_color = "green" if cli_status["up_to_date"] else "yellow"
    cli_msg = f"  CLI       v{cli_status['installed']}"
    if not cli_status["up_to_date"] and cli_status["latest"]:
        cli_msg += f"   -> update available: v{cli_status['latest']}"
    elif cli_status["latest"] is None:
        cli_msg += "   (could not reach GitHub)"
    else:
        cli_msg += "   up to date"
    click.echo(click.style(cli_msg, fg=cli_color))

    # The Contao our three parts sit on, against the newest patch of its branch
    # (v1.21.0). A newer branch is mentioned, never offered as the update.
    if contao_status["installed"] is None:
        click.echo(click.style("  Contao    unknown (could not read composer)", fg="yellow"))
    else:
        line = f"  Contao    {contao_status['installed']}"
        if contao_status.get("update_available"):
            click.echo(click.style(f"{line}   -> update available: {contao_status['latestPatch']}", fg="yellow"))
        elif contao_status.get("update_available") is False:
            click.echo(click.style(f"{line}   up to date", fg="green"))
        elif contao_status.get("newerBranches") is None and is_plain_release(contao_status["installed"]):
            click.echo(f"{line}   (could not reach Packagist)")
        else:
            click.echo(line)
        if contao_status.get("newerBranches"):
            click.echo(f"            newer branches: {', '.join(contao_status['newerBranches'])}   "
                       f"(a version jump: contao update --to X.Y)")

    if not core_status["reachable"]:
        reason = core_status.get("reason", "unreachable")
        click.echo(click.style(f"  Core      unreachable ({reason})", fg="red"))
    elif core_status.get("installed") is None:
        click.echo(click.style("  Core      not installed", fg="yellow"))
    else:
        installed = core_status["installed"]
        latest    = core_status.get("latest")
        if installed.startswith("dev-"):
            click.echo(f"  Core      {installed}   (development version, no update check)")
        elif core_status.get("up_to_date"):
            click.echo(click.style(f"  Core      {installed}   up to date", fg="green"))
        elif latest and core_status.get("update_available"):
            click.echo(click.style(
                f"  Core      {installed}   -> update available: v{latest}",
                fg="yellow",
            ))
        else:
            click.echo(f"  Core      {installed}   (could not reach Packagist)")

    # Not an update line: it answers "how would I install something this CLI does
    # not manage" before anyone has to guess it. See status.collect_status.
    composer_status = result["composer"]
    if composer_status["via"] == "contao-manager":
        click.echo(f"  Composer  via Contao Manager: {composer_status['command']}")
    elif composer_status["via"] == "composer":
        # "no Contao Manager found" was wrong in two different ways, both of them
        # quiet: a phar that cannot be driven, and a Managed Edition without the
        # tool. status.collect_status writes the distinction into `note` (issue #59).
        click.echo("  Composer  plain composer")
    if composer_status.get("note"):
        click.echo(click.style(f"            {composer_status['note']}", fg="yellow"))

    # The Contao Manager's own version (v1.21.0), separate from Contao.
    manager = result.get("manager", {})
    if manager.get("present") is False:
        click.echo("  Manager   not installed")
    elif manager.get("present") and manager.get("installed") is None:
        click.echo(click.style("  Manager   present, version not readable", fg="yellow"))
    elif manager.get("present"):
        line = f"  Manager   {manager['installed']}"
        if manager.get("update_available"):
            click.echo(click.style(f"{line}   -> update available: {manager['latest']}", fg="yellow"))
        elif manager.get("update_available") is False:
            click.echo(click.style(f"{line}   up to date", fg="green"))
        else:
            click.echo(f"{line}   (could not reach download.contao.org)")

    state = bridge_status["state"]
    if state == "ready":
        line = f"  Bridge    ready: {bridge_status['url']}   token: {bridge_status['token']}"
        if bridge_status["installed"] is None:
            line += "   (server not reached, install state unverified)"
        click.echo(click.style(line, fg="green"))
    elif state == "not_installed":
        click.echo(click.style(
            f"  Bridge    not installed ({BACKEND_BUNDLE})", fg="yellow",
        ))
        if bridge_status["configured"]:
            click.echo(click.style(
                "            this session has a bridge token, but there is nothing on the "
                "server to answer it", fg="red",
            ))
    elif state == "not_configured":
        # Not yellow: nothing is missing for the chat or any SSH command (v1.8.0).
        click.echo("  Bridge    installed, not configured (optional, only for bridge clone/rewrite)")
        click.echo("            -> token in the back end: User profile -> AI agent -> CLI bridge token,")
        click.echo("               then: contao-ai-cli bridge configure --url https://<site> --token-stdin --test")
    else:
        click.echo(click.style(
            "  Bridge    not configured   (server not reached, install state unknown)",
            fg="yellow",
        ))

    saved = result.get("update") or {}
    if saved:
        parts = [f"{k}={','.join(v) if isinstance(v, list) else v}" for k, v in saved.items()]
        click.echo(f"  Update    saved settings: {'  '.join(parts)}")
    else:
        click.echo("  Update    no saved settings (contao update --save)")

    click.echo()
    if not cli_status["up_to_date"] or (
        core_status.get("reachable")
        and core_status.get("update_available")
        and not (core_status.get("installed") or "").startswith("dev-")
    ):
        # ASCII only — non-ASCII chars get mangled into ? on Windows cp1252 stdout.
        click.echo(click.style(
            "  Tip: 'contao-ai-cli self-update' / 'contao-ai-cli bundle update core' install updates.",
            fg="cyan",
        ))
    if manager.get("update_available"):
        click.echo(click.style("  Tip: 'contao-ai-cli manager update' updates the Contao Manager.", fg="cyan"))
