"""What Packagist says about a package: type, licence, source, age (v1.24.0).

Used by `contao require` to show what would come onto a site. Nothing is judged here, and
"could not look" stays apart from an answer: a package that is not on Packagist, or not
readable, has `known: False` and no values.
"""
import json
import re
import urllib.request

_NAME = re.compile(r"[a-z0-9]([_.-]?[a-z0-9]+)*/[a-z0-9](([_.]|-{1,2})?[a-z0-9]+)*")


def is_package_name(name: str) -> bool:
    return bool(_NAME.fullmatch(name or ""))


def _fetch(url: str) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "contao-ai-cli"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.read()
    except Exception:  # noqa: BLE001
        return None


def expand(releases: list[dict]) -> list[dict]:
    """Undo Packagist's minified format: each release lists only what differs from the one before."""
    out, current = [], {}
    for entry in releases:
        current = {**current, **entry}
        current = {k: v for k, v in current.items() if v != "__unset"}
        out.append(current)
    return out


def releases_of(package: str, dev: bool = False, fetch=_fetch) -> list[dict] | None:
    """Every release with its metadata, newest first; None when Packagist has no answer."""
    raw = fetch(f"https://repo.packagist.org/p2/{package}{'~dev' if dev else ''}.json")
    try:
        data = json.loads(raw)
        releases = data["packages"][package]
        return expand(releases) if data.get("minified") else releases
    except (TypeError, ValueError, KeyError):
        return None


def _plain(version) -> str:
    return str(version or "").split(" ")[0].lstrip("v")


def describe(package: str, version: str, releases=releases_of) -> dict:
    """{"package", "version", "known", "type", "license", "source", ...} of one release."""
    base = {"package": package, "version": version, "known": False, "type": None, "license": None}
    found = releases(package, "dev" in _plain(version))
    match = next((r for r in found or [] if _plain(r.get("version")) == _plain(version)), None)
    if match is None:
        return base
    abandoned = match.get("abandoned") or False
    return {**base, "known": True, "type": match.get("type") or "library", "license": match.get("license") or [],
            "description": match.get("description"), "source": (match.get("source") or {}).get("url"),
            "released": match.get("time"), "abandoned": abandoned,
            "managerPlugin": "contao-manager-plugin" in (match.get("extra") or {})}
