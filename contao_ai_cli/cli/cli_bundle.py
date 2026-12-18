"""
bundle group -- install or update contao-ai-core-bundle / contao-ai-backend-bundle.

Until v0.20.0 this lived inside the `connect` wizard as yes/no questions, so an agent
could not reach it at all.
"""
import click

from contao_ai_cli.core import bundles as bundles_mod, contao_update, session as session_mod, site_check
from contao_ai_cli.core.status import bridge_step, cli_prefix
from .cli_health import _session_name as _session_arg
from .helpers import _get_backend, _output


def _resolve(name: str, action: str = "install") -> str:
    """Accept `core`/`backend`, and point anything else somewhere useful.

    `click.Choice` used to do this, and answered `invalid choice: changelanguage`.
    That is a wall where a signpost belongs (issue #57): the group is called
    `bundle`, which reads as "any bundle", and a caller who wanted an extension
    installed learns only that this is not the way -- not what is.
    """
    if name in bundles_mod.BUNDLES:
        return name
    # A full package name for one of ours is an obvious thing to try.
    for short, package in bundles_mod.BUNDLES.items():
        if name == package:
            return short
    # `update` says update, and recommends `composer update`, not `require`.
    # The message named the wrong subcommand and the wrong Composer verb until
    # v1.1.0.
    verb = "update" if action == "update" else "require"
    raise click.UsageError(
        f"`bundle {action} {name}` -- this command manages the two contao-ai bundles only "
        f"({', '.join(sorted(bundles_mod.BUNDLES))}), because it knows their version "
        f"constraints and reads the installed version back afterwards. It knows none of "
        f"that for another package.\n\n"
        f"For any other extension, use the Contao Manager's Composer passthrough "
        f"over the same SSH connection -- a dry run first:\n\n"
        f"    php public/contao-manager.phar.php composer {verb} {name} --dry-run\n"
        f"    php public/contao-manager.phar.php composer {verb} {name}\n\n"
        f"`contao-ai-cli health --json` reports the exact command for the connected site "
        f"under `composer.command`. Afterwards, if the extension adds DCA fields, refresh "
        f"the cached schema: contao-ai-cli schema sync <table>."
    )


def _run(ctx, name, action, allow_plugins, as_json):
    name = _resolve(name, action)
    session_path = ctx.obj.get("session") or session_mod.DEFAULT_SESSION_FILE
    backend = _get_backend(session_path)
    # An update is checked against the pages before and after (v1.22.0); an install has no
    # "before" worth comparing with.
    urls = []
    if action == "update":
        urls = contao_update.load_settings(session_path).get("checkUrls") or site_check.default_urls(backend)
        before = site_check.snapshot(urls, backend) if urls else []
    result = bundles_mod.install_bundle(backend, name, action, allow_plugins)
    if action == "update":
        result["siteCheck"] = _site_check(backend, urls, before)
    # Installed is what counts, not ok: after a failed contao:migrate the core is there, and
    # a flag left false refused every core command as "not installed".
    if name == "core" and result.get("installed"):
        cfg = session_mod.load_session(session_path)
        cfg["core_bundle_available"] = True
        session_mod.save_session(cfg, session_path)
    # The backend bundle has a second, optional half (v1.8.0): the token for `bridge clone`
    # and `bridge rewrite`. Nothing said so after installing.
    if name == "backend" and result.get("installed"):
        cfg = session_mod.load_session(session_path)
        if not (cfg.get("bridge_url") and cfg.get("bridge_token")):
            result["nextSteps"] = [bridge_step(cli_prefix(_session_arg(ctx.obj.get("session"))))]
    _output(result, as_json or ctx.obj.get("as_json"))
    if result["status"] == "error":
        ctx.exit(1)


def _site_check(backend, urls, before) -> dict:
    """Pages before and after; a page that got worse is a note, `status` stays Composer's."""
    if not urls:
        return {"worse": [], "notChecked": [], "changed": [], "pages": [],
                "message": "No pages to check: no root page with a domain, and none saved "
                           "(contao update --check-url URL --save)."}
    after = site_check.snapshot(urls, backend)
    check = {**site_check.compare(before, after), "pages": after}
    if check["worse"]:
        check["message"] = "Worse than before the update: " + ", ".join(
            f"{w['url']} ({w['before']} -> {w['after']})" for w in check["worse"])
    return check


@click.group()
def bundle():
    """Install or update the contao-ai bundles on the connected site."""


@bundle.command("install")
@click.argument("name", metavar="[core|backend]")
@click.option("--allow-plugins", is_flag=True,
              help="Without a Contao Manager: write the needed allow-plugins into composer.json")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def bundle_install(ctx, name, allow_plugins, as_json):
    """Install a bundle (core or backend) with Composer or the Contao Manager."""
    _run(ctx, name, "install", allow_plugins, as_json)


@bundle.command("update")
@click.argument("name", metavar="[core|backend]")
@click.option("--allow-plugins", is_flag=True,
              help="Without a Contao Manager: write the needed allow-plugins into composer.json")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def bundle_update(ctx, name, allow_plugins, as_json):
    """Update a bundle (core or backend) to its newest release."""
    _run(ctx, name, "update", allow_plugins, as_json)
