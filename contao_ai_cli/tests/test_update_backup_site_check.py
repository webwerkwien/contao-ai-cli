"""Backup and site check around `contao update` (v1.22.0).

The PHP parts run on the server; these tests cover how their answers are judged.
"""
import io
import json
import urllib.error
from unittest.mock import MagicMock

import pytest

from contao_ai_cli.core import site_check as sc
from contao_ai_cli.core import update_backup as ub

MB = 2 ** 20


def facts(**over):
    base = {"resolved": "/srv/site/var/backups-ai", "exists": False, "existingParent": "/srv/site/var",
            "isDir": True, "writable": True, "free": 5000 * MB, "inPublic": False, "inCache": False,
            "isRoot": False, "largestDump": 10 * MB}
    return {**base, **over}


@pytest.fixture
def php_answers(monkeypatch):
    answers, calls = [], []

    def fake(backend, code, *args, timeout=60):
        calls.append(args)
        return answers.pop(0)

    monkeypatch.setattr(ub, "_php", fake)
    monkeypatch.setattr(ub, "public_dir", lambda backend: "public")
    return answers


class TestLocation:
    def test_a_good_folder(self, php_answers):
        php_answers.append(facts())
        assert ub.check_location(MagicMock(), "var/backups-ai")["ok"] is True

    def test_inside_public_is_refused_also_when_reached_through_a_symlink(self, php_answers):
        # the server resolves symlinks (realpath) before it compares with the public folder
        php_answers.append(facts(resolved="/srv/site/public/x", inPublic=True))
        result = ub.check_location(MagicMock(), "alias-to-public/x")
        assert result["ok"] is False and "public folder" in result["problems"][0]
        assert "/srv/site/public/x" in result["problems"][0]

    def test_inside_var_cache_is_refused(self, php_answers):
        php_answers.append(facts(inCache=True))
        assert "var/cache" in ub.check_location(MagicMock(), "var/cache/x")["problems"][0]

    def test_too_little_space(self, php_answers):
        php_answers.append(facts(free=50 * MB, largestDump=0))
        result = ub.check_location(MagicMock(), "var/backups-ai")
        assert result["ok"] is False and "100 MB needed" in result["problems"][0]

    def test_space_needed_is_twice_the_largest_dump(self, php_answers):
        php_answers.append(facts(free=300 * MB, largestDump=200 * MB))
        assert "400 MB needed" in ub.check_location(MagicMock(), "x")["problems"][0]

    def test_space_needed_includes_the_archive(self, php_answers):
        php_answers.append(facts(free=300 * MB, largestDump=0, archiveBytes=250 * MB))
        assert "350 MB needed" in ub.check_location(MagicMock(), "x", level="full")["problems"][0]

    def test_not_writable(self, php_answers):
        php_answers.append(facts(writable=False))
        assert "not writable" in ub.check_location(MagicMock(), "x")["problems"][0]

    def test_no_folder_set(self):
        assert ub.check_location(MagicMock(), "")["ok"] is False

    def test_unanswered_check_is_not_ok(self, php_answers):
        php_answers.append(None)
        assert ub.check_location(MagicMock(), "x")["ok"] is False


def copy_answer(tables=12, same=True, size=1000, archives=None, errors=None):
    files = [{"name": n, "size": size, "sha256": "x", "same": same}
             for n in ("backup__20261218120000.sql.gz", "composer.json", "composer.lock")]
    return {"dir": "/srv/x", "files": files, "archives": archives or [], "errors": errors or [], "tables": tables}


def backend_creating(name="backup__20261218120000.sql.gz"):
    backend = MagicMock(php_path="php", contao_root="/srv/site")
    backend.run.return_value = {"stdout": json.dumps({"name": name, "size": 1000}), "returncode": 0, "stderr": ""}
    return backend


class TestCreate:
    def test_backup_is_made_and_read_back(self, php_answers):
        php_answers += [facts(), copy_answer()]
        result = ub.create(backend_creating(), "var/backups-ai")
        assert result["status"] == "ok" and result["tables"] == 12
        assert result["dir"].endswith("/contao-ai-20261218120000")

    def test_an_empty_dump_is_an_error(self, php_answers):
        php_answers += [facts(), copy_answer(tables=0)]
        result = ub.create(backend_creating(), "x")
        assert result["status"] == "error" and "no table" in result["message"]

    def test_a_copy_that_differs_is_an_error(self, php_answers):
        php_answers += [facts(), copy_answer(same=False)]
        assert ub.create(backend_creating(), "x")["status"] == "error"

    def test_a_failed_archive_is_an_error(self, php_answers):
        php_answers += [facts(), copy_answer(archives=[{"name": "extended.tar.gz", "size": 0, "exit": 2, "output": "x"}])]
        assert ub.create(backend_creating(), "x", "extended")["status"] == "error"

    def test_a_bad_location_stops_before_the_database_backup(self, php_answers):
        php_answers.append(facts(inPublic=True))
        backend = backend_creating()
        result = ub.create(backend, "public/x")
        assert result["status"] == "error" and result["stage"] == "location"
        backend.run.assert_not_called()

    def test_unexpected_backup_name_is_not_used_in_a_path(self, php_answers):
        php_answers.append(facts())
        result = ub.create(backend_creating(name="../../etc/x"), "x")
        assert result["status"] == "error" and result["stage"] == "database"


# --- site check ---------------------------------------------------------------------------


class FakeResponse(io.BytesIO):
    def __init__(self, body, status=200, headers=None):
        super().__init__(body)
        self.status, self.headers = status, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_for(pages):
    def opener(request, timeout):
        answer = pages[request.full_url]
        if isinstance(answer, Exception):
            raise answer
        return answer
    return opener


class TestSnapshot:
    def test_status_title_size(self):
        pages = {"https://example.com/": FakeResponse(b"<html><title> Home </title></html>", 200,
                                                      {"Contao-Cache": "miss"})}
        snap = sc.snapshot(["https://example.com/"], opener=opener_for(pages))
        assert snap == [{"url": "https://example.com/", "checked": True, "via": "http", "status": 200,
                         "title": "Home", "size": 34, "contaoCache": "miss"}]

    def test_an_http_error_is_checked_with_its_status(self):
        err = urllib.error.HTTPError("https://example.com/", 503, "x", {}, io.BytesIO(b"down"))
        snap = sc.snapshot(["https://example.com/"], opener=opener_for({"https://example.com/": err}))
        assert snap[0]["checked"] is True and snap[0]["status"] == 503

    def test_unreachable_is_not_checked_never_ok_or_broken(self):
        err = urllib.error.URLError("no route")
        snap = sc.snapshot(["https://example.com/"], opener=opener_for({"https://example.com/": err}))
        assert snap[0]["checked"] is False and "status" not in snap[0]

    def test_unreachable_falls_back_to_the_kernel(self, monkeypatch):
        monkeypatch.setattr(sc, "kernel_snapshot", lambda backend, urls: {
            urls[0]: {"url": urls[0], "checked": True, "via": "kernel", "status": 200, "title": "Home", "size": 9}})
        err = urllib.error.URLError("no route")
        snap = sc.snapshot(["https://example.com/"], backend=MagicMock(),
                           opener=opener_for({"https://example.com/": err}))
        assert snap[0]["via"] == "kernel" and snap[0]["checked"] is True


def page(url, status=200, title="Home", checked=True):
    return {"url": url, "checked": checked, "status": status, "title": title}


class TestCompare:
    def test_ok_to_error_is_worse(self):
        result = sc.compare([page("a")], [page("a", 500)])
        assert result["worse"] == [{"url": "a", "before": 200, "after": 500}]

    def test_broken_before_and_after_is_no_finding(self):
        result = sc.compare([page("a", 500)], [page("a", 500)])
        assert result["worse"] == [] and result["changed"] == []

    def test_not_checked_on_either_side_is_said(self):
        result = sc.compare([page("a", checked=False)], [page("a")])
        assert result["notChecked"] == ["a"] and result["worse"] == []

    def test_a_changed_title_is_noted_not_worse(self):
        result = sc.compare([page("a")], [page("a", title="Other")])
        assert result["worse"] == [] and result["changed"][0]["titleAfter"] == "Other"


class TestDefaultUrls:
    def test_one_url_per_root_with_domain(self):
        table = (" ------------- -------- \n  dns            useSSL  \n ------------- -------- \n"
                 "  example.com    1       \n  example.org    0       \n  bad host!      1       \n"
                 " ------------- -------- \n")
        backend = MagicMock()
        backend.run.return_value = {"stdout": table}
        assert sc.default_urls(backend) == ["https://example.com/", "http://example.org/"]


class TestLog:
    def test_only_new_kinds_of_errors_after_the_known_lines(self):
        before = {"files": {"prod-2026-12-18.log": 10}, "errors": [
            {"file": "prod-2026-12-18.log", "line": 4, "text": "[2026-12-18T10:00:00] request.CRITICAL: Old thing 17"}]}
        after = {"files": {"prod-2026-12-18.log": 14}, "errors": before["errors"] + [
            {"file": "prod-2026-12-18.log", "line": 11, "text": "[2026-12-18T11:00:00] request.CRITICAL: Old thing 23"},
            {"file": "prod-2026-12-18.log", "line": 12, "text": "[2026-12-18T11:00:01] app.ERROR: New thing"},
            {"file": "prod-2026-12-18.log", "line": 13, "text": "[2026-12-18T11:00:02] app.ERROR: New thing"},
        ]}
        assert sc.new_errors(before, after) == ["[2026-12-18T11:00:01] app.ERROR: New thing"]

    def test_a_new_day_file_counts_from_its_first_line(self):
        before = {"files": {"prod-2026-12-18.log": 10}, "errors": []}
        after = {"files": {"prod-2026-12-19.log": 1},
                 "errors": [{"file": "prod-2026-12-19.log", "line": 1, "text": "[x] app.ERROR: boom"}]}
        assert sc.new_errors(before, after) == ["[x] app.ERROR: boom"]

    def test_unreadable_is_none_not_clean(self):
        assert sc.new_errors(None, {"files": {}, "errors": []}) is None


class TestBundleUpdateSiteCheck:
    """`bundle update` checks the pages before and after (task 12); status stays Composer's."""

    def _invoke(self, tmp_path, monkeypatch, after_status, saved_urls=None, composer_status="ok"):
        import json as _json
        from click.testing import CliRunner
        from contao_ai_cli.cli import cli_bundle
        from contao_ai_cli.core import bundles
        session = tmp_path / "site.json"
        session.write_text(_json.dumps({"host": "h", "update": {"checkUrls": saved_urls}} if saved_urls
                                       else {"host": "h"}))
        monkeypatch.setattr(cli_bundle, "_get_backend", lambda path: MagicMock())
        monkeypatch.setattr(sc, "default_urls", lambda b: ["https://example.com/"])
        snaps = [[page("https://example.com/")], [page("https://example.com/", after_status)]]
        seen = []
        monkeypatch.setattr(sc, "snapshot", lambda urls, backend=None: seen.append(urls) or snaps.pop(0))
        monkeypatch.setattr(bundles, "install_bundle", lambda b, n, a, p: {"status": composer_status, "installed": "v2"})
        result = CliRunner().invoke(cli_bundle.bundle, ["update", "core", "--json"], obj={"session": str(session)})
        return _json.loads(result.output), result.exit_code, seen

    def test_a_page_that_got_worse_is_reported_status_unchanged(self, tmp_path, monkeypatch):
        data, code, _ = self._invoke(tmp_path, monkeypatch, 500)
        assert data["status"] == "ok" and code == 0
        assert data["siteCheck"]["worse"][0]["after"] == 500 and "Worse" in data["siteCheck"]["message"]

    def test_unchanged_pages(self, tmp_path, monkeypatch):
        data, _, _ = self._invoke(tmp_path, monkeypatch, 200)
        assert data["siteCheck"]["worse"] == [] and data["siteCheck"]["pages"][0]["status"] == 200

    def test_saved_pages_go_before_the_root_pages(self, tmp_path, monkeypatch):
        _, _, seen = self._invoke(tmp_path, monkeypatch, 200, saved_urls=["https://example.org/a"])
        assert seen[0] == ["https://example.org/a"]


def test_every_page_asked_through_the_kernel_gets_its_own_process():
    """Contao keeps state in the process: from the second page on a shared one answers 500 for a page that is fine."""
    asked = []

    def run_raw(command, stdin_data=None, **kwargs):
        urls = [w for w in command.split() if w.startswith("https://")]
        asked.append(urls)
        return {"returncode": 0, "stderr": "", "stdout": json.dumps(
            {u: {"status": 200 if i == 0 else 500, "title": "T", "size": 9} for i, u in enumerate(urls)})}

    backend = MagicMock(php_path="php", contao_root="/srv/site")
    backend.run_raw.side_effect = run_raw
    pages = sc.kernel_snapshot(backend, ["https://example.com/", "https://example.com/b"])
    assert asked == [["https://example.com/"], ["https://example.com/b"]]
    assert {u: p["status"] for u, p in pages.items()} == {"https://example.com/": 200, "https://example.com/b": 200}


def test_a_page_the_kernel_does_not_answer_leaves_the_others_checked():
    backend = MagicMock(php_path="php", contao_root="/srv/site")
    backend.run_raw.side_effect = [
        {"returncode": 255, "stdout": "", "stderr": ""},
        {"returncode": 0, "stdout": '{"https://example.com/b":{"status":200,"title":"T","size":9}}', "stderr": ""}]
    pages = sc.kernel_snapshot(backend, ["https://example.com/", "https://example.com/b"])
    assert [p["checked"] for p in pages.values()] == [False, True]
