"""What belongs to an extension, and where it is used (core/extension_probe.py, v1.26.0)."""
import json
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

from contao_ai_cli.core import extension_probe as ep
from contao_ai_cli.utils.contao_backend import ContaoBackendError

FULL = {"bundles": ["Core", "Gallery"], "content": ["text", "gallery"], "module": ["login", "gallery_list"], "form": ["text"],
        "page": ["regular"], "commands": ["cache:clear", "gallery:sync"], "schema": [], "templates": ["fe_page", "js_gallery"]}
DROPS = ["DROP TABLE tl_gallery", "ALTER TABLE tl_page DROP galleryId, DROP galleryMode", "DROP INDEX gallery ON tl_page"]
WITHOUT = {**FULL, "bundles": ["Core"], "content": ["text"], "module": ["login"], "commands": ["cache:clear"], "schema": DROPS, "templates": ["fe_page"]}
FOUND = {"usage": [{"table": "tl_module", "id": 7, "pid": 1, "type": "gallery_list", "name": "List", "layouts": [3], "elements": []}],
         "tables": {"tl_gallery": 4}, "columns": {"tl_page": {"galleryId": 2, "galleryMode": 0}}, "inside": {"tl_gallery": 3}, "code": ["src/X.php"],
         "templates": []}


def backend(full=FULL, without=WITHOUT, found=FOUND):
    b = MagicMock(php_path="php")
    b.asked = []

    def run_raw(command, stdin_data=None, **kwargs):
        def line(v):
            return "" if v is None else f"Notice: x\n@@probe {json.dumps(v)}\n"
        out = ""
        if "@@probe-next" in command:
            out = line(full) + "@@probe-next\n" + line(without)
        elif " inspect" in command:
            b.asked.append(json.loads(stdin_data))
            out = line(found)
        return {"returncode": 0, "stdout": out, "stderr": ""}
    b.run_raw.side_effect = run_raw
    return b


def test_the_difference_belongs_to_the_extension():
    b = backend()
    r = ep.probe(b, ["acme/gallery", "acme/helper"])
    assert r["seen"] and r["types"] == {"content": ["gallery"], "module": ["gallery_list"], "page": [], "form": []}
    assert r["commands"] == ["gallery:sync"] and r["drops"] == DROPS and r["pendingDrops"] == []
    assert r["data"]["inside"] == {"tl_gallery": 3} and r["data"]["tables"] == {"tl_gallery": 4} and r["usage"][0]["layouts"] == [3]
    assert b.asked == [{"types": {"tl_content": ["gallery"], "tl_module": ["gallery_list"], "tl_page": [], "tl_form_field": []},
                        "tables": ["tl_gallery"], "columns": {"tl_page": ["galleryId", "galleryMode"]},
                        "packages": ["acme/gallery", "acme/helper"], "templates": ["js_gallery"]}]


def test_what_was_pending_before_is_not_the_extensions():
    old = "DROP TABLE tl_old"
    r = ep.probe(backend({**FULL, "schema": [old]}, {**WITHOUT, "schema": [old, *DROPS]}), ["acme/gallery"])
    assert r["drops"] == DROPS and r["pendingDrops"] == [old]


@pytest.mark.parametrize("full, without, found, reason", [
    ({"error": "broken"}, WITHOUT, FOUND, "site-does-not-boot"),
    (FULL, {"error": 'no extension able to load the configuration for "gallery"'}, FOUND, "needed-by-config"),
    (None, WITHOUT, FOUND, "probe-failed"), (FULL, None, FOUND, "probe-failed"), (FULL, WITHOUT, None, "probe-failed"),
    (FULL, {k: v for k, v in WITHOUT.items() if k != "schema"}, FOUND, "probe-failed"),
    (FULL, WITHOUT, {"error": "SQL"}, "probe-failed")])
def test_no_guess_when_contao_does_not_answer(full, without, found, reason):
    b = backend(full, without, found)
    with pytest.raises(ep.ProbeError) as e:
        ep.probe(b, ["acme/gallery"])
    assert e.value.reason == reason
    assert b.run_raw.call_args.args[0].startswith("rm -rf var/contao-ai-probe-")


def test_the_folder_goes_also_when_the_connection_breaks():
    b = backend()
    b.run_raw.side_effect = [ContaoBackendError("gone"), {"stdout": ""}]
    with pytest.raises(ContaoBackendError):
        ep.probe(b, ["acme/gallery"])
    assert "rm -rf var/contao-ai-probe-" in b.run_raw.call_args.args[0]


def test_nothing_seen_without_a_bundle():
    assert ep.probe(backend(without=FULL, found={**FOUND, "usage": []}), ["acme/old"])["seen"] is False


def test_drop_statements_are_read():
    assert ep.dropped([*DROPS, "ALTER TABLE `tl_x` DROP INDEX a, DROP `b`", "DROP TABLE `tl_y`"]) == (
        ["tl_gallery", "tl_y"], {"tl_page": ["galleryId", "galleryMode"], "tl_x": ["b"]})
    assert not ep.is_drop("ALTER TABLE tl_page CHANGE a b INT") and all(map(ep.is_drop, DROPS))


@pytest.mark.skipif(not shutil.which("php"), reason="no PHP here")
def test_the_script_is_valid_php():
    r = subprocess.run(["php", "-l"], input=ep._PHP, capture_output=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
