"""
manager group -- the Contao Manager's own version, and updating it (v1.21.0).

Separate from Contao on purpose: `manager update` swaps one phar file and touches
neither Contao, its packages nor the database. The manager brings its own Composer,
so updating it first is the recommended order before a Contao update.
"""
import click

from contao_ai_cli.core import manager as manager_mod, session as session_mod
from .helpers import _get_backend, _output


def _backend(ctx):
    return _get_backend(ctx.obj.get("session") or session_mod.DEFAULT_SESSION_FILE)


def _finish(ctx, result, as_json):
    _output(result, as_json or ctx.obj.get("as_json"))
    if result["status"] == "error":
        ctx.exit(1)


@click.group()
def manager():
    """Show or update the Contao Manager on the connected site (separate from Contao)."""


@manager.command("status")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def manager_status(ctx, as_json):
    """Installed and newest version of the Contao Manager (read-only)."""
    _finish(ctx, manager_mod.status_report(_backend(ctx)), as_json)


@manager.command("update")
@click.option("--yes", is_flag=True, help="Run the update. Without it, only show what would happen.")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def manager_update(ctx, yes, as_json):
    """Update the Contao Manager with its own self-update, then read the version back."""
    _finish(ctx, manager_mod.update(_backend(ctx), yes=yes), as_json)
