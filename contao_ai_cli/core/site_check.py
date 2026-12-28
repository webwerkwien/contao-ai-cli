"""Checking a site before and after an update (v1.22.0).

Pages are fetched from the user's machine, which is what visitors see. A page that
cannot be reached from here is "not checked" -- never "fine" and never "broken": a
password, an IP block or an agent without network access looks the same. Such a page is
then asked for through the Contao kernel on the server, which also gets past the
maintenance mode (it is handled in public/index.php only).

Only a change for the worse is a finding: a page that was broken before and still is
says nothing about the update.
"""
import json
import re
import shlex
import ssl
import urllib.error
import urllib.request

from contao_ai_cli.utils.contao_backend import ContaoBackendError
from contao_ai_cli.utils.table_parser import parse_table

FETCH_TIMEOUT = 20
MAX_DEFAULT_URLS = 5
_TITLE = re.compile(rb"<title[^>]*>(.*?)</title>", re.I | re.S)

_KERNEL_PHP = r"""<?php
use Contao\ManagerBundle\HttpKernel\ContaoKernel;
use Symfony\Component\HttpFoundation\Request;
[, $root, $url] = $argv;
chdir($root); require 'vendor/autoload.php';
$out = [];
try {
  $request = Request::create($url);
  $kernel = ContaoKernel::fromRequest(getcwd(), $request);
  $response = $kernel->handle($request);
  $body = (string) $response->getContent();
  preg_match('~<title[^>]*>(.*?)</title>~is', $body, $m);
  $out[$url] = ['status' => $response->getStatusCode(), 'title' => isset($m[1]) ? trim(html_entity_decode($m[1])) : null, 'size' => strlen($body)];
  $kernel->terminate($request, $response);
} catch (\Throwable $e) {
  $out[$url] = ['status' => null, 'error' => get_class($e).': '.$e->getMessage()];
}
echo json_encode($out);
"""


def default_urls(backend) -> list[str]:
    """One URL per published root page with a domain, at most MAX_DEFAULT_URLS."""
    sql = "SELECT dns, useSSL FROM tl_page WHERE type='root' AND published='1' AND dns<>''"
    try:
        rows = parse_table(backend.run(f"dbal:run-sql {shlex.quote(sql)}")["stdout"])
    except (ContaoBackendError, TypeError, KeyError, AttributeError):
        return []  # finding pages to check must never stop the update it belongs to
    urls = []
    for row in rows if isinstance(rows, list) else []:
        dns = str(row.get("dns") or "").strip()
        if not dns or not re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", dns):
            continue
        scheme = "http" if str(row.get("useSSL")).strip() in ("", "0") else "https"
        url = f"{scheme}://{dns}/"
        if url not in urls:
            urls.append(url)
    return urls[:MAX_DEFAULT_URLS]


def _fetch(url: str, opener=urllib.request.urlopen) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "contao-ai-cli site check"})
    try:
        with opener(request, timeout=FETCH_TIMEOUT) as response:
            body = response.read()
            status, headers = response.status, response.headers
    except urllib.error.HTTPError as e:
        body, status, headers = e.read() or b"", e.code, e.headers
    except (urllib.error.URLError, OSError, ssl.SSLError, ValueError) as e:
        return {"url": url, "checked": False, "error": str(getattr(e, "reason", e))}
    m = _TITLE.search(body)
    return {"url": url, "checked": True, "via": "http", "status": status,
            "title": " ".join(m.group(1).decode("utf-8", "replace").split()) if m else None,
            "size": len(body), "contaoCache": headers.get("Contao-Cache") if headers else None}


def kernel_snapshot(backend, urls) -> dict:
    """The same pages through the Contao kernel on the server; {url: entry}.

    One PHP process per page: Contao keeps state in the process, and the second page in it answers 500.
    """
    out = {}
    for url in urls:
        command = " ".join(shlex.quote(a) for a in (backend.php_path, "--", backend.contao_root, url))
        try:
            result = backend.run_raw(command, stdin_data=_KERNEL_PHP, timeout=120, check=False)
            m = re.search(r"\{.*\}", result["stdout"], re.S)
            data = json.loads(m.group(0)) if m else {}
        except (ContaoBackendError, ValueError):
            data = {}
        entry = data.get(url) if isinstance(data, dict) else None
        if not isinstance(entry, dict) or entry.get("status") is None:
            out[url] = {"url": url, "checked": False, "via": "kernel",
                        "error": (entry or {}).get("error") or "no answer from the kernel"}
        else:
            out[url] = {"url": url, "checked": True, "via": "kernel", "status": entry["status"],
                        "title": entry.get("title"), "size": entry.get("size"), "contaoCache": None}
    return out


def snapshot(urls, backend=None, opener=urllib.request.urlopen) -> list[dict]:
    """Status, <title> and size of each page; unreachable ones through the kernel when a backend is given."""
    pages = [_fetch(url, opener) for url in urls]
    missing = [p["url"] for p in pages if not p["checked"]]
    if missing and backend is not None:
        via_kernel = kernel_snapshot(backend, missing)
        pages = [via_kernel.get(p["url"], p) if not p["checked"] and via_kernel.get(p["url"], {}).get("checked")
                 else p for p in pages]
    return pages


def _ok(page: dict) -> bool:
    return bool(page.get("checked")) and page.get("status") is not None and page["status"] < 400


def compare(before: list[dict], after: list[dict]) -> dict:
    """{"worse": [...], "notChecked": [...], "changed": [...]}: only what the update may have made worse."""
    old = {p["url"]: p for p in before or []}
    worse, not_checked, changed = [], [], []
    for page in after or []:
        prev = old.get(page["url"])
        if not page.get("checked") or not prev or not prev.get("checked"):
            not_checked.append(page["url"])
            continue
        if _ok(prev) and not _ok(page):
            worse.append({"url": page["url"], "before": prev.get("status"), "after": page.get("status")})
        elif _ok(prev) and prev.get("title") != page.get("title"):
            changed.append({"url": page["url"], "titleBefore": prev.get("title"), "titleAfter": page.get("title")})
    return {"worse": worse, "notChecked": not_checked, "changed": changed}


# --- the prod log ---------------------------------------------------------------------------

_LOG_PHP = r"""<?php
[, $root] = $argv;
$files = glob($root.'/var/logs/prod-*.log') ?: []; sort($files);
$out = ['files' => [], 'errors' => []];
foreach (array_slice($files, -2) as $file) {
  $n = 0; $h = @fopen($file, 'r'); if (!$h) continue;
  while (($line = fgets($h)) !== false) {
    $n++;
    if (preg_match('/^\[[^\]]+\] [\w.-]+\.(ERROR|CRITICAL|ALERT|EMERGENCY): /', $line) && count($out['errors']) < 500) {
      $out['errors'][] = ['file' => basename($file), 'line' => $n, 'text' => substr(rtrim($line), 0, 400)];
    }
  }
  fclose($h); $out['files'][basename($file)] = $n;
}
echo json_encode($out);
"""

_STAMP = re.compile(r"^\[[^\]]+\]\s*")
_NUMBERS = re.compile(r"\d+")


def signature(line: str) -> str:
    """A log line without its time and numbers, so a repeated error counts as known."""
    return _NUMBERS.sub("#", _STAMP.sub("", line))[:200]


def log_state(backend) -> dict | None:
    """Line counts and error lines of the two newest prod logs; None when unreadable."""
    command = f"{shlex.quote(backend.php_path)} -- {shlex.quote(backend.contao_root)}"
    try:
        result = backend.run_raw(command, stdin_data=_LOG_PHP, timeout=120, check=False)
        m = re.search(r"\{.*\}", result["stdout"], re.S)
        data = json.loads(m.group(0)) if m else None
    except (ContaoBackendError, ValueError):
        return None
    return data if isinstance(data, dict) and "files" in data else None


def new_errors(before: dict | None, after: dict | None, always: str | None = None) -> list[str] | None:
    """Error lines written since `before` whose kind was not in the log before. None: unknown.

    `always`: a pattern of lines that count even when the log had their kind before.
    """
    if before is None or after is None:
        return None
    known = {signature(e["text"]) for e in before.get("errors") or [] if not (always and re.search(always, e["text"]))}
    seen_lines = before.get("files") or {}
    out = []
    for e in after.get("errors") or []:
        if e["line"] <= seen_lines.get(e["file"], 0):
            continue
        sig = signature(e["text"])
        if sig not in known:
            known.add(sig)
            out.append(e["text"])
    return out
