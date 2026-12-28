"""Package metadata from Packagist (core/package_info.py, v1.24.0)."""
import json

import pytest

from contao_ai_cli.core import package_info as pi

MINIFIED = {"minified": "composer/2.0", "packages": {"acme/gallery": [
    {"name": "acme/gallery", "version": "v2.1.0", "type": "contao-bundle", "license": ["MIT"],
     "description": "A gallery", "source": {"url": "https://example.com/gallery.git"}, "time": "2026-11-01T10:00:00+00:00",
     "extra": {"contao-manager-plugin": "Acme\\Plugin"}, "abandoned": "acme/new-gallery"},
    {"version": "2.0.0", "license": ["LGPL-3.0-or-later"], "extra": "__unset", "abandoned": "__unset"},
    {"version": "1.0.0", "type": "contao-module"},
]}}


def _releases(package, dev=False):
    return pi.releases_of(package, dev, fetch=lambda url: json.dumps(MINIFIED).encode())


def test_minified_releases_inherit_from_the_one_before():
    r = _releases("acme/gallery")
    assert r[1]["type"] == "contao-bundle" and r[1]["license"] == ["LGPL-3.0-or-later"]
    assert "extra" not in r[1] and "abandoned" not in r[2]
    assert r[2]["license"] == ["LGPL-3.0-or-later"]


def test_describe_reads_the_release_asked_for():
    new, old = pi.describe("acme/gallery", "2.1.0", _releases), pi.describe("acme/gallery", "v2.0.0", _releases)
    assert new["managerPlugin"] is True and new["abandoned"] == "acme/new-gallery"
    assert new["source"] == "https://example.com/gallery.git" and new["type"] == "contao-bundle"
    assert old["managerPlugin"] is False and old["abandoned"] is False


@pytest.mark.parametrize("raw", [None, b"", b"<html>", b"{}", b'{"packages": {}}'])
def test_no_answer_is_unknown_never_a_guess(raw):
    info = pi.describe("acme/private", "1.0.0", lambda p, dev=False: pi.releases_of(p, dev, fetch=lambda url: raw))
    assert info["known"] is False and info["type"] is None


def test_dev_versions_are_read_from_their_own_file():
    urls = []
    pi.releases_of("acme/gallery", True, fetch=lambda url: urls.append(url))
    assert urls == ["https://repo.packagist.org/p2/acme/gallery~dev.json"]


@pytest.mark.parametrize("name,ok", [("acme/gallery", True), ("acme/contao-x_y.z", True), ("gallery", False),
                                     ("acme/gallery:^2.0", False), ("--dev", False), ("a/b c", False), ("A/b", False)])
def test_package_names(name, ok):
    assert pi.is_package_name(name) is ok
