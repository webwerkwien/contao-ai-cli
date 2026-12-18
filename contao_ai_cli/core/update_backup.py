"""The backup before `contao update` (v1.22.0).

Always: the database (Contao's own `contao:backup:create`), composer.json and
composer.lock, copied into a folder the user chose -- Contao prunes var/backups on its
own, so a copy there alone is not a backup. vendor/ is never saved: it is installed
again from composer.lock.

Levels:
  basic     database, composer.json, composer.lock
  extended  plus templates/, config/, src/, contao/ (those that exist) as a tar archive
  full      plus files/

The folder is checked before anything is changed: it must exist or be creatable, be
writable, have room, and lie outside the public folder -- also through a symlink --
and outside var/cache, which a cache clear empties.
"""
import json
import re
import shlex

from contao_ai_cli.utils.contao_backend import ContaoBackendError

LEVELS = ("basic", "extended", "full")
MIN_FREE = 100 * 1024 * 1024
BACKUP_TIMEOUT = 900
EXTENDED_DIRS = ("templates", "config", "src", "contao")

# PHP read from stdin (`php -- args`): line endings do not matter to PHP, and the code
# needs no shell quoting.
_CHECK_PHP = r"""<?php
[, $root, $dir, $publicDir] = $argv; $dirs = array_filter(explode(',', $argv[4] ?? ''));
$target = str_starts_with($dir, '/') ? $dir : $root.'/'.$dir;
$probe = rtrim($target, '/'); $rest = '';
while ($probe !== '' && $probe !== '/' && !file_exists($probe)) { $rest = '/'.basename($probe).$rest; $probe = dirname($probe); }
$real = realpath($probe === '' ? '/' : $probe);
$resolved = $real === false ? null : rtrim($real, '/').$rest;
$inside = function ($base) use ($resolved) { $b = realpath($base); return $b !== false && $resolved !== null && ($resolved === $b || str_starts_with($resolved.'/', rtrim($b, '/').'/')); };
$largest = 0; foreach (glob($root.'/var/backups/*.sql.gz') ?: [] as $f) { $largest = max($largest, (int) filesize($f)); }
// the archives of the extended and full levels need room too: their uncompressed size is the bound
$archive = 0;
foreach ($dirs as $d) {
  if (!is_dir($root.'/'.$d)) continue;
  $it = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($root.'/'.$d, FilesystemIterator::SKIP_DOTS));
  foreach ($it as $f) { if ($f->isFile() && !$f->isLink()) $archive += $f->getSize(); }
}
echo json_encode([
  'archiveBytes' => $archive,
  'resolved' => $resolved, 'exists' => is_dir($target), 'existingParent' => $real,
  'isDir' => $real !== false && is_dir($real),
  'writable' => $real !== false && is_writable($real),
  'free' => $real !== false ? @disk_free_space($real) : null,
  'inPublic' => $inside($root.'/'.$publicDir), 'inCache' => $inside($root.'/var/cache'),
  'isRoot' => $resolved !== null && $resolved === realpath($root),
  'largestDump' => $largest,
]);
"""

_COPY_PHP = r"""<?php
[, $root, $target, $dump, $level, $dirs] = $argv;
$out = ['dir' => $target, 'files' => [], 'archives' => [], 'errors' => []];
if (!is_dir($target) && !@mkdir($target, 0700, true)) { $out['errors'][] = "cannot create $target"; echo json_encode($out); exit; }
foreach (['var/backups/'.$dump, 'composer.json', 'composer.lock'] as $rel) {
  $src = $root.'/'.$rel; $dst = $target.'/'.basename($rel);
  if (!is_file($src)) { $out['errors'][] = "missing $rel"; continue; }
  if (!@copy($src, $dst)) { $out['errors'][] = "cannot copy $rel"; continue; }
  $a = hash_file('sha256', $src); $b = hash_file('sha256', $dst);
  $out['files'][] = ['name' => basename($rel), 'size' => filesize($dst), 'sha256' => $b, 'same' => $a === $b];
}
$tables = 0; $g = @gzopen($target.'/'.$dump, 'rb'); $tail = '';
// an 11-byte overlap (one less than the needle) counts a match across two chunks once
if ($g) { while (!gzeof($g)) { $chunk = $tail.gzread($g, 1 << 20); $tables += substr_count($chunk, 'CREATE TABLE'); $tail = substr($chunk, -11); } gzclose($g); }
$out['tables'] = $tables;
if ($level !== 'basic') {
  $want = array_filter(explode(',', $dirs), fn ($d) => $d !== '' && is_dir($root.'/'.$d));
  if ($want) {
    $file = $target.'/'.$level.'.tar.gz';
    exec('tar -czf '.escapeshellarg($file).' -C '.escapeshellarg($root).' '.implode(' ', array_map('escapeshellarg', $want)).' 2>&1', $lines, $rc);
    $out['archives'][] = ['name' => basename($file), 'dirs' => array_values($want), 'size' => is_file($file) ? filesize($file) : 0, 'exit' => $rc, 'output' => implode("\n", array_slice($lines, -5))];
  }
}
echo json_encode($out);
"""


def _php(backend, code: str, *args, timeout: int = 60) -> dict | None:
    command = f"{shlex.quote(backend.php_path)} -- " + " ".join(shlex.quote(str(a)) for a in args)
    result = backend.run_raw(command, stdin_data=code, timeout=timeout, check=False)
    m = re.search(r"\{.*\}", result["stdout"], re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return None


def public_dir(backend) -> str:
    """composer.json's extra.public-dir, `public` when unset."""
    try:
        out = backend.run_raw(f"{shlex.quote(backend.php_path)} -r "
                              "'$j=json_decode(@file_get_contents(\"composer.json\"),true);"
                              " echo $j[\"extra\"][\"public-dir\"]??\"public\";'", check=False)["stdout"]
    except ContaoBackendError:
        return "public"
    value = out.strip().splitlines()[-1] if out.strip() else "public"
    return value if re.fullmatch(r"[A-Za-z0-9_.-]+", value) else "public"


def suggest_location(backend) -> str:
    """A place to propose, never to use unasked: ISPConfig has a `private/` beside the web root."""
    out = backend.run_raw("[ -d ../private ] && [ -w ../private ] && echo private", check=False)["stdout"]
    return "../private/contao-ai-backups" if "private" in out else "var/contao-ai-backups"


def archive_dirs(level: str) -> list[str]:
    return [] if level == "basic" else list(EXTENDED_DIRS) + (["files"] if level == "full" else [])


def check_location(backend, directory: str, public: str | None = None, level: str = "basic") -> dict:
    """{"ok": bool, "problems": [...], ...}: whether `directory` can take the backup."""
    if not directory:
        return {"ok": False, "problems": ["No backup folder set."]}
    facts = _php(backend, _CHECK_PHP, backend.contao_root, directory, public or public_dir(backend),
                 ",".join(archive_dirs(level)), timeout=BACKUP_TIMEOUT)
    if facts is None:
        return {"ok": False, "problems": ["The backup folder could not be checked on the server."]}
    problems = []
    if facts.get("resolved") is None or not facts.get("isDir"):
        problems.append(f"{directory} does not exist and has no existing parent folder.")
    if facts.get("inPublic"):
        problems.append(f"{directory} lies inside the public folder (resolved: {facts.get('resolved')}); "
                        f"a database dump there could be downloaded.")
    if facts.get("inCache"):
        problems.append(f"{directory} lies inside var/cache, which a cache clear empties.")
    if facts.get("isRoot"):
        problems.append(f"{directory} is the Contao root itself; use a subfolder.")
    if not facts.get("writable"):
        problems.append(f"{directory} is not writable (checked: {facts.get('existingParent')}).")
    required = max(2 * int(facts.get("largestDump") or 0), MIN_FREE) + int(facts.get("archiveBytes") or 0)
    free = facts.get("free")
    if free is None:
        problems.append("Free space could not be read.")
    elif free < required:
        problems.append(f"Only {free // 2**20} MB free, {required // 2**20} MB needed.")
    return {"ok": not problems, "problems": problems, "resolved": facts.get("resolved"),
            "free": free, "required": required}


def create(backend, directory: str, level: str = "basic") -> dict:
    """Make the backup and read it back. {"status": "ok"|"error", ...}; nothing else is changed."""
    if level not in LEVELS:
        raise ValueError(f"unknown backup level {level!r}")
    check = check_location(backend, directory, level=level)
    if not check["ok"]:
        return {"status": "error", "stage": "location", "problems": check["problems"],
                "message": "Backup folder not usable: " + " ".join(check["problems"])}
    try:
        created = backend.run("contao:backup:create --format=json", timeout=BACKUP_TIMEOUT)["stdout"]
        dump = json.loads(created[created.find("{"):])
    except (ContaoBackendError, ValueError) as e:
        return {"status": "error", "stage": "database", "message": f"contao:backup:create failed: {e}"}
    name = dump.get("name") or ""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.sql\.gz", name):
        return {"status": "error", "stage": "database", "message": f"Unexpected backup name {name!r}."}
    stamp = re.sub(r"\D", "", name)[-14:] or "now"
    dirs = archive_dirs(level)
    target = f"{check['resolved'].rstrip('/')}/contao-ai-{stamp}"
    copied = _php(backend, _COPY_PHP, backend.contao_root, target, name, level, ",".join(dirs), timeout=BACKUP_TIMEOUT)
    if copied is None:
        return {"status": "error", "stage": "copy", "database": name,
                "message": f"Copying the backup to {target} gave no readable answer."}
    problems = list(copied.get("errors") or [])
    problems += [f"{f['name']} differs from its source after copying" for f in copied["files"] if not f.get("same")]
    problems += [f"{f['name']} is empty" for f in copied["files"] if not f.get("size")]
    if not copied.get("tables"):
        problems.append(f"{name} contains no table")
    for a in copied.get("archives") or []:
        if a.get("exit") or not a.get("size"):
            problems.append(f"{a['name']} failed (exit {a.get('exit')}): {a.get('output')}")
    result = {"status": "error" if problems else "ok", "dir": target, "level": level, "database": name,
              "tables": copied.get("tables"), "files": copied["files"], "archives": copied.get("archives") or []}
    if problems:
        result.update(stage="verify", message="Backup incomplete: " + "; ".join(problems))
    return result
