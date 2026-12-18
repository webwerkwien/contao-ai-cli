"""
The Contao Manager's own version, and updating it (v1.21.0).

The manager brings its own Composer, so its version matters for every Composer run
that goes through it. `health` reports installed and newest version; `manager update`
runs the manager's own `self-update` and only calls it a success when the new
version reads back.

Read from the manager's source (1.10.21): `--version` prints `Contao Manager x.y.z`,
`self-update` answers "Already up-to-date." when its cached newest version (kept for
up to an hour) is not newer, throws when the server does not meet the next version's
requirements, and copies the old phar to `contao-manager/<name>-old.phar.php` first.
"""
import io
import json
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from contao_ai_cli.cli.cli_health import health
from contao_ai_cli.cli.helpers import BACKEND_BUNDLE, CONTAO_CORE_BUNDLE, CORE_BUNDLE
from contao_ai_cli.core import manager as manager_mod
from contao_ai_cli.core.status import next_steps
from contao_ai_cli.utils.contao_backend import ContaoBackendError

PHAR = "public/contao-manager.phar.php"


def fake_backend(phar=PHAR, version="1.10.20", noise=""):
    """A backend whose probe finds `phar` and prints its version."""
    backend = MagicMock(php_path="php")

    def run_raw(command, **kwargs):
        out = ""
        if phar:
            out = f"phar={phar}\n{noise}" + (f"Contao Manager {version}\n" if version else "")
        return {"returncode": 0, "stdout": out, "stderr": ""}

    backend.run_raw.side_effect = run_raw
    return backend


class TestInstalledVersion:
    def test_read_from_the_version_line(self):
        found = manager_mod.locate(fake_backend())
        assert found == {"present": True, "phar": PHAR, "installed": "1.10.20"}

    def test_php_start_up_messages_before_the_line_are_ignored(self):
        noise = "PHP Warning:  Module 'imagick' already loaded in Unknown on line 0\n"
        found = manager_mod.locate(fake_backend(noise=noise))
        assert found["installed"] == "1.10.20"

    def test_only_the_manager_line_counts(self):
        assert manager_mod.parse_version("Composer version 2.8.4\n") is None
        assert manager_mod.parse_version("Contao Manager @manager_version@\n") is None
        assert manager_mod.parse_version("Contao Manager 1.10.21\n") == "1.10.21"

    def test_no_phar_means_not_present(self):
        found = manager_mod.locate(fake_backend(phar=None))
        assert found == {"present": False, "phar": None, "installed": None}

    def test_a_phar_whose_version_cannot_be_read(self):
        found = manager_mod.locate(fake_backend(version=None))
        assert found == {"present": True, "phar": PHAR, "installed": None}

    def test_an_unreachable_server_is_unknown_not_absent(self):
        backend = MagicMock(php_path="php")
        backend.run_raw.side_effect = ContaoBackendError("ssh: connect to host")
        found = manager_mod.locate(backend)
        assert found["present"] is None

    def test_the_web_folder_of_older_installations_is_searched_too(self):
        found = manager_mod.locate(fake_backend(phar="web/contao-manager.phar.php"))
        assert found["phar"] == "web/contao-manager.phar.php"


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TestLatestVersion:
    def test_read_from_the_download_server(self):
        body = json.dumps({"version": "1.10.21", "sha1": "4c22810d97916050ca8fb0913a14e3c1f074accc",
                           "requires": {"php": "^8.1"}}).encode()
        with patch.object(manager_mod.urllib.request, "urlopen", return_value=FakeResponse(body)) as opened:
            assert manager_mod.latest_version() == "1.10.21"
        assert opened.call_args.kwargs["timeout"] == 5
        assert opened.call_args.args[0].full_url == manager_mod.VERSION_URL

    def test_unreachable_gives_none(self):
        with patch.object(manager_mod.urllib.request, "urlopen", side_effect=OSError("timed out")):
            assert manager_mod.latest_version() is None

    def test_a_malformed_answer_gives_none(self):
        with patch.object(manager_mod.urllib.request, "urlopen", return_value=FakeResponse(b"<html>")):
            assert manager_mod.latest_version() is None
        with patch.object(manager_mod.urllib.request, "urlopen",
                          return_value=FakeResponse(b'{"version": "latest"}')):
            assert manager_mod.latest_version() is None


class TestManagerState:
    def test_present_and_outdated(self):
        state = manager_mod.manager_state(fake_backend(), latest_lookup=lambda: "1.10.21")
        assert state == {"present": True, "installed": "1.10.20", "latest": "1.10.21",
                         "update_available": True}

    def test_current(self):
        state = manager_mod.manager_state(fake_backend(version="1.10.21"), latest_lookup=lambda: "1.10.21")
        assert state["update_available"] is False

    def test_no_manager(self):
        lookup = MagicMock(return_value="1.10.21")
        state = manager_mod.manager_state(fake_backend(phar=None), latest_lookup=lookup)
        assert state == {"present": False, "installed": None, "latest": None, "update_available": False}
        lookup.assert_not_called()

    def test_version_not_readable_is_unknown(self):
        state = manager_mod.manager_state(fake_backend(version=None), latest_lookup=lambda: "1.10.21")
        assert state["present"] is True
        assert state["update_available"] is None

    def test_download_server_unreachable_is_unknown_never_current(self):
        state = manager_mod.manager_state(fake_backend(), latest_lookup=lambda: None)
        assert state["latest"] is None
        assert state["update_available"] is None

    def test_server_unreachable(self):
        backend = MagicMock(php_path="php")
        backend.run_raw.side_effect = ContaoBackendError("ssh: connect to host")
        state = manager_mod.manager_state(backend, latest_lookup=lambda: "1.10.21")
        assert state["present"] is None
        assert state["update_available"] is None


BASE_SESSION = {"host": "example.com", "user": "deploy", "contao_root": "/web"}


def run_health(tmp_path, manager_state, as_json=True):
    session_path = tmp_path / "shop.json"
    session_path.write_text(json.dumps(BASE_SESSION), encoding="utf-8")
    with patch("contao_ai_cli.core.status.ContaoBackend.from_session",
               return_value=MagicMock(php_path="php")), \
         patch("contao_ai_cli.core.status.get_installed_package_versions",
               return_value={CORE_BUNDLE: "1.0.0", BACKEND_BUNDLE: "1.0.0", CONTAO_CORE_BUNDLE: "5.7.18"}), \
         patch("contao_ai_cli.core.status.get_bundle_latest_version", return_value="1.0.0"), \
         patch("contao_ai_cli.core.status.manager_state", return_value=manager_state), \
         patch("contao_ai_cli.core.status.check_cli_update",
               return_value={"current": "1.0.0", "latest": "1.0.0", "update_available": False}):
        result = CliRunner().invoke(health, obj={"as_json": as_json, "session": str(session_path)})
    assert result.exit_code == 0, result.output
    return result


OUTDATED = {"present": True, "installed": "1.10.20", "latest": "1.10.21", "update_available": True}


class TestManagerInHealth:
    def test_the_json_carries_it(self, tmp_path):
        payload = json.loads(run_health(tmp_path, OUTDATED).output)
        assert payload["manager"] == OUTDATED

    def test_an_update_is_an_optional_next_step(self, tmp_path):
        payload = json.loads(run_health(tmp_path, OUTDATED).output)
        steps = [s for s in payload["nextSteps"] if " manager update" in s["command"]]
        assert len(steps) == 1
        assert steps[0]["optional"] is True
        assert "1.10.20 -> 1.10.21" in steps[0]["reason"]

    def test_a_manager_update_alone_asks_for_no_database_backup(self, tmp_path):
        payload = json.loads(run_health(tmp_path, OUTDATED).output)
        assert not any("backup create" in s["command"] for s in payload["nextSteps"])

    def test_no_step_when_current_or_unknown(self):
        for manager in ({"present": True, "installed": "1.10.21", "latest": "1.10.21", "update_available": False},
                        {"present": True, "installed": "1.10.20", "latest": None, "update_available": None},
                        {"present": False, "installed": None, "latest": None, "update_available": False}):
            state = {"core": {"reachable": True, "installed": "1.0.0"}, "cli": {"up_to_date": True},
                     "manager": manager}
            assert not any("manager" in s["command"] for s in next_steps(state, "shop"))

    def test_text_output(self, tmp_path):
        output = run_health(tmp_path, OUTDATED, as_json=False).output
        assert "Manager   1.10.20   -> update available: 1.10.21" in output

    def test_text_output_unknown_latest(self, tmp_path):
        output = run_health(tmp_path, {"present": True, "installed": "1.10.20", "latest": None,
                                       "update_available": None}, as_json=False).output
        line = [l for l in output.splitlines() if l.strip().startswith("Manager")][0]
        assert "could not reach" in line
        assert "up to date" not in line

    def test_text_output_without_manager(self, tmp_path):
        output = run_health(tmp_path, {"present": False, "installed": None, "latest": None,
                                       "update_available": False}, as_json=False).output
        assert "Manager   not installed" in output


# --- manager update -------------------------------------------------------------------

class UpdatingServer:
    """A server with a manager that `self-update` moves from `before` to `after`."""

    def __init__(self, before="1.10.20", after="1.10.21", answer=None, returncode=0, stderr="",
                 backup_version="same", phar=PHAR):
        self.version = before
        self.before, self.after = before, after
        self.answer = answer if answer is not None else f"Updated from version {before} to version {after}.\n"
        self.returncode, self.stderr = returncode, stderr
        self.backup_version = before if backup_version == "same" else backup_version
        self.phar = phar
        self.commands = []
        self.backend = MagicMock(php_path="php")
        self.backend.run_raw.side_effect = self.run_raw

    def run_raw(self, command, **kwargs):
        self.commands.append(command)
        if "self-update" in command:
            if self.returncode == 0:
                self.version = self.after
            return {"returncode": self.returncode, "stdout": self.answer, "stderr": self.stderr}
        if "-old.phar.php" in command:
            out = f"Contao Manager {self.backup_version}\n" if self.backup_version else ""
            return {"returncode": 0, "stdout": out, "stderr": ""}
        out = f"phar={self.phar}\nContao Manager {self.version}\n" if self.phar else ""
        return {"returncode": 0, "stdout": out, "stderr": ""}

    def wrote(self):
        return any("self-update" in c for c in self.commands)


def update(server, yes=True, latest="1.10.21"):
    return manager_mod.update(server.backend, yes=yes, latest_lookup=lambda: latest)


class TestManagerUpdate:
    def test_success_reads_the_new_version_back(self):
        server = UpdatingServer()
        result = update(server)
        assert result["status"] == "ok"
        assert result["changed"] is True
        assert (result["previous"], result["installed"], result["latest"]) == ("1.10.20", "1.10.21", "1.10.21")
        assert result["backup"] == "contao-manager/contao-manager-old.phar.php"
        assert any("self-update --no-interaction" in c for c in server.commands)

    def test_the_backup_counts_only_when_it_holds_the_previous_version(self):
        # A copy left by an earlier update is still there when this one did not make one.
        result = update(UpdatingServer(backup_version="1.10.19"))
        assert result["backup"] is None
        assert update(UpdatingServer(backup_version=None))["backup"] is None

    def test_already_current_runs_nothing(self):
        server = UpdatingServer(before="1.10.21")
        result = update(server)
        assert result["status"] == "ok"
        assert result["changed"] is False
        assert not server.wrote()

    def test_the_hour_long_cache_is_an_error_not_ok(self):
        server = UpdatingServer(after="1.10.20", answer="Already up-to-date.\n")
        result = update(server)
        assert result["status"] == "error"
        assert result["changed"] is False
        assert "hour" in result["message"]

    def test_php_too_old_passes_the_managers_message_through(self):
        reason = "Your server does not meet the requirements of the next Contao Manager version."
        server = UpdatingServer(answer="", returncode=1, stderr=f"\n  In UpdateCommand.php line 40:\n\n  {reason}\n")
        result = update(server)
        assert result["status"] == "error"
        assert reason in result["message"]
        assert result["changed"] is False
        assert result["installed"] == "1.10.20"

    def test_success_needs_the_new_version_not_the_exit_code(self):
        server = UpdatingServer(after="1.10.20", answer="Updated from version 1.10.20 to version 1.10.21.\n")
        result = update(server)
        assert result["status"] == "error"

    def test_no_manager_is_said_plainly_and_nothing_is_offered(self):
        server = UpdatingServer(phar=None)
        result = update(server)
        assert result["status"] == "error"
        assert "No Contao Manager" in result["message"]
        assert "install" not in result["message"].lower()
        assert not server.wrote()

    def test_without_yes_nothing_is_written(self):
        server = UpdatingServer()
        result = update(server, yes=False)
        assert result["status"] == "ok"
        assert result["changed"] is False
        assert result["dryRun"] is True
        assert "--yes" in result["message"]
        assert not server.wrote()

    def test_unknown_newest_version_changes_nothing(self):
        server = UpdatingServer()
        result = update(server, latest=None)
        assert result["status"] == "error"
        assert not server.wrote()

    def test_unreadable_installed_version_changes_nothing(self):
        server = UpdatingServer(before=None)
        server.version = None
        server.run_raw = lambda command, **kw: {"returncode": 0, "stdout": f"phar={PHAR}\n", "stderr": ""}
        server.backend.run_raw.side_effect = server.run_raw
        result = update(server)
        assert result["status"] == "error"

    def test_unreachable_server(self):
        backend = MagicMock(php_path="php")
        backend.run_raw.side_effect = ContaoBackendError("ssh: connect to host")
        result = manager_mod.update(backend, yes=True, latest_lookup=lambda: "1.10.21")
        assert result["status"] == "error"
        assert "not reachable" in result["message"]


class TestManagerCommands:
    def invoke(self, tmp_path, args, server):
        from contao_ai_cli.contao_cli import cli
        session_path = tmp_path / "shop.json"
        session_path.write_text(json.dumps(BASE_SESSION), encoding="utf-8")
        with patch("contao_ai_cli.cli.cli_manager._get_backend", return_value=server.backend), \
             patch("contao_ai_cli.core.manager.latest_version", return_value="1.10.21"):
            return CliRunner().invoke(cli, ["--session", str(session_path), "--json", *args])

    def test_status(self, tmp_path):
        result = self.invoke(tmp_path, ["manager", "status"], UpdatingServer())
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert payload["installed"] == "1.10.20"
        assert payload["update_available"] is True
        assert payload["phar"] == PHAR

    def test_update_without_yes_only_shows(self, tmp_path):
        server = UpdatingServer()
        result = self.invoke(tmp_path, ["manager", "update"], server)
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)["dryRun"] is True
        assert not server.wrote()

    def test_update_with_yes(self, tmp_path):
        result = self.invoke(tmp_path, ["manager", "update", "--yes"], UpdatingServer())
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)["installed"] == "1.10.21"

    def test_a_failed_update_exits_non_zero(self, tmp_path):
        server = UpdatingServer(after="1.10.20", answer="Already up-to-date.\n")
        result = self.invoke(tmp_path, ["manager", "update", "--yes"], server)
        assert result.exit_code == 1


class TestPreReleasesAreNotJudged:
    """`is_newer_version` cannot compare a pre-release; that must read as unknown."""

    def test_installed_pre_release(self):
        state = manager_mod.manager_state(fake_backend(version="1.10.21-RC1"), latest_lookup=lambda: "1.10.21")
        assert state["update_available"] is None

    def test_latest_pre_release(self):
        state = manager_mod.manager_state(fake_backend(), latest_lookup=lambda: "1.10.22-RC1")
        assert state["update_available"] is None

    def test_update_refuses_instead_of_calling_it_current(self):
        server = UpdatingServer(before="1.10.21-RC1")
        result = update(server)
        assert result["status"] == "error"
        assert not server.wrote()

    def test_status_says_why_the_answer_is_unknown(self):
        result = manager_mod.status_report(fake_backend(), latest_lookup=lambda: None)
        assert result["update_available"] is None
        assert "unknown" in result["message"]
