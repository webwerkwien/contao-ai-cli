"""
`health` must name the Contao it is sitting on.

Until now it reported our three parts — CLI, core bundle, bridge — and said
nothing about the Contao underneath, although the SSH session can read it from
composer.lock at any time. During one advisory round (eleven
advisories, patched in 5.3.50 / 5.7.12) the question "is any of our sessions on
a vulnerable Contao?" therefore had to be answered by logging in past `health`
and reading the file by hand. That is precisely the question the command exists
to answer, and a site where an AI agent *writes* is the last place an outdated
Contao should sit unnoticed.

Since v1.21.0 it also says whether the branch has a newer patch. The yardstick is
Packagist's list of releases on the installed branch (major.minor), not a guessed
minimum: a newer branch is reported apart and never counts as "update available",
and a lookup that fails is null -- never "current".
"""
import json
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from contao_ai_cli.cli.cli_health import health
from contao_ai_cli.cli.helpers import BACKEND_BUNDLE, CONTAO_CORE_BUNDLE, CORE_BUNDLE
from contao_ai_cli.core.bundles import newer_branches, newest_patch

BASE_SESSION = {"host": "example.com", "user": "deploy", "contao_root": "/web"}


def run_health(tmp_path, installed_versions, as_json=True, releases=None):
    session_path = tmp_path / "s.json"
    session_path.write_text(json.dumps(BASE_SESSION), encoding="utf-8")

    with patch("contao_ai_cli.core.status.ContaoBackend.from_session",
               return_value=MagicMock(php_path="php")), \
         patch("contao_ai_cli.core.status.get_installed_package_versions",
               return_value=installed_versions) as versions, \
         patch("contao_ai_cli.core.status.get_bundle_latest_version",
               return_value="0.2.14"), \
         patch("contao_ai_cli.core.status.get_package_releases",
               return_value=releases) as lookup, \
         patch("contao_ai_cli.core.status.check_cli_update",
               return_value={"current": "0.5.2", "latest": "0.5.2",
                             "update_available": False}):
        result = CliRunner().invoke(
            health, obj={"as_json": as_json, "session": str(session_path)}
        )

    assert result.exit_code == 0, result.output
    run_health.lookup = lookup
    return result, versions


def all_present(contao="5.7.11"):
    return {CORE_BUNDLE: "0.2.14", BACKEND_BUNDLE: "0.7.0", CONTAO_CORE_BUNDLE: contao}


class TestContaoVersionInHealth:
    def test_it_is_asked_for_in_the_same_round_trip(self, tmp_path):
        """The call for the bundle versions already goes there — no second one."""
        _, versions = run_health(tmp_path, all_present())

        requested = versions.call_args[0][1]
        assert CONTAO_CORE_BUNDLE in requested
        assert versions.call_count == 1

    def test_the_version_appears_in_the_json(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7.11"))

        payload = json.loads(result.output)
        assert payload["contao"]["installed"] == "5.7.11"

    def test_an_unreadable_version_is_reported_as_unknown_not_omitted(self, tmp_path):
        """A missing key would read as 'no Contao', which is never the case."""
        result, _ = run_health(tmp_path, all_present(contao=None))

        payload = json.loads(result.output)
        assert "contao" in payload
        assert payload["contao"]["installed"] is None

    def test_no_up_to_date_verdict_beside_update_available(self, tmp_path):
        result, _ = run_health(tmp_path, all_present())

        payload = json.loads(result.output)
        assert "up_to_date" not in payload["contao"]

    def test_the_text_output_shows_it_too(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7.11"), as_json=False)

        assert "5.7.11" in result.output
        assert "Contao" in result.output


# Packagist lists tags as they are; Contao's carry no leading v.
RELEASES = ["6.0.7", "6.0.6", "5.7.19", "5.7.19-RC1", "5.7.18", "5.7.2", "5.8.0-beta1",
            "5.3.50", "dev-5.x", "5.7.x-dev", "5.8.1"]


class TestNewestPatch:
    def test_the_highest_release_on_the_same_branch(self):
        assert newest_patch("5.7.18", RELEASES) == "5.7.19"

    def test_numeric_not_textual_order(self):
        assert newest_patch("5.7.2", ["5.7.10", "5.7.9", "5.7.2"]) == "5.7.10"

    def test_release_candidates_and_dev_do_not_count(self):
        assert newest_patch("5.7.19", ["5.7.20-RC1", "5.7.x-dev", "dev-5.7", "5.7.19"]) == "5.7.19"

    def test_a_newer_branch_never_becomes_the_patch(self):
        assert newest_patch("5.3.40", RELEASES) == "5.3.50"
        assert newest_patch("6.0.7", RELEASES) == "6.0.7"

    def test_a_branch_without_releases_gives_none(self):
        assert newest_patch("4.13.1", RELEASES) is None

    def test_an_unreadable_installed_version_gives_none(self):
        assert newest_patch("dev-main", RELEASES) is None
        assert newest_patch(None, RELEASES) is None

    def test_a_leading_v_is_tolerated(self):
        assert newest_patch("5.7.18", ["v5.7.19"]) == "5.7.19"


class TestNewerBranches:
    def test_newest_release_of_each_higher_branch_oldest_first(self):
        assert newer_branches("5.7.18", RELEASES) == ["5.8.1", "6.0.7"]

    def test_none_above_the_newest_branch(self):
        assert newer_branches("6.0.1", RELEASES) == []

    def test_prereleases_do_not_open_a_branch(self):
        assert newer_branches("5.7.18", ["5.7.19", "5.8.0-beta1"]) == []


class TestContaoUpdateInHealth:
    def test_a_newer_patch_is_reported(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7.18"), releases=RELEASES)

        contao = json.loads(result.output)["contao"]
        assert contao == {"installed": "5.7.18", "latestPatch": "5.7.19",
                          "update_available": True, "newerBranches": ["5.8.1", "6.0.7"]}

    def test_on_the_newest_patch_there_is_no_update(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7.19"), releases=RELEASES)

        contao = json.loads(result.output)["contao"]
        assert contao["latestPatch"] == "5.7.19"
        assert contao["update_available"] is False

    def test_a_newer_branch_alone_is_no_update(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("6.0.7"), releases=RELEASES)

        contao = json.loads(result.output)["contao"]
        assert contao["update_available"] is False
        assert contao["newerBranches"] == []

    def test_packagist_unreachable_is_null_never_current(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7.18"), releases=None)

        contao = json.loads(result.output)["contao"]
        assert contao == {"installed": "5.7.18", "latestPatch": None,
                          "update_available": None, "newerBranches": None}

    def test_unknown_installed_version_is_not_looked_up(self, tmp_path):
        result, _ = run_health(tmp_path, all_present(contao=None), releases=RELEASES)

        contao = json.loads(result.output)["contao"]
        assert contao["update_available"] is None
        assert contao["latestPatch"] is None
        run_health.lookup.assert_not_called()

    def test_a_dev_installation_is_not_judged(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("dev-5.x"), releases=RELEASES)

        contao = json.loads(result.output)["contao"]
        assert contao["update_available"] is None
        assert contao["newerBranches"] is None

    def test_text_output_names_the_patch(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7.18"), as_json=False, releases=RELEASES)

        assert "Contao    5.7.18   -> update available: 5.7.19" in result.output

    def test_text_output_when_current(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7.19"), as_json=False, releases=RELEASES)

        assert "Contao    5.7.19   up to date" in result.output
        assert "update available" not in result.output.split("Contao", 1)[1].splitlines()[0]

    def test_text_output_when_packagist_is_unreachable(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7.18"), as_json=False, releases=None)

        line = [l for l in result.output.splitlines() if l.strip().startswith("Contao")][0]
        assert "could not reach Packagist" in line
        assert "up to date" not in line


class TestOnlyPlainReleasesAreJudged:
    """A version that is not exactly x.y.z gets no verdict, in either direction."""

    def test_two_and_four_part_versions_are_unknown(self, tmp_path):
        for installed in ("5.7", "5.7.19.1"):
            result, _ = run_health(tmp_path, all_present(installed), releases=RELEASES)
            contao = json.loads(result.output)["contao"]
            assert contao["update_available"] is None, installed
            assert contao["latestPatch"] is None, installed
            assert contao["newerBranches"] is None, installed

    def test_newest_patch_needs_three_parts(self):
        assert newest_patch("5.7", RELEASES) is None
        assert newest_patch("5.7.19.1", RELEASES) is None
        assert newer_branches("5.7", RELEASES) == []

    def test_text_output_does_not_blame_packagist_for_an_odd_version(self, tmp_path):
        result, _ = run_health(tmp_path, all_present("5.7"), as_json=False, releases=RELEASES)

        line = [l for l in result.output.splitlines() if l.strip().startswith("Contao")][0]
        assert "Packagist" not in line
        assert "up to date" not in line
