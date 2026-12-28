"""What belongs to an installed extension, as Contao itself sees it (v1.26.0).

Contao boots twice on the server, once as it is and once without the packages in question:
the Contao Manager's own `disabled_packages` keeps their bundles out. What only the first
one knows -- element, module, page and field types, templates, console commands, tables and
columns -- belongs to the extension. Each boot has a cache, build and log folder of its own below
var/, removed afterwards; the site's own cache is not touched and nothing is written to the
database.

The classes of the packages can still be loaded in the second boot, so project code that
uses them does not fail there. It is looked for in the files instead.
"""
import json
import re
import secrets
import shlex

from contao_ai_cli.utils.contao_backend import ContaoBackendError

TIMEOUT = 300
MARK = "@@probe"
KINDS = {"content": "tl_content", "module": "tl_module", "page": "tl_page", "form": "tl_form_field"}
_DROP_TABLE = re.compile(r"^DROP TABLE `?(\w+)`?$")
_ALTER_DROP = re.compile(r"^ALTER TABLE `?(\w+)`? (DROP .+)$")
_COLUMN = re.compile(r"^DROP (?!INDEX\b|PRIMARY\b|FOREIGN\b|CONSTRAINT\b|KEY\b)(?:COLUMN )?`?(\w+)`?$")

# argv: folder, packages to keep out (comma separated), "inspect" to answer the JSON on stdin.
_PHP = r"""<?php
use Contao\ManagerBundle\HttpKernel\ContaoKernel;
use Contao\ManagerPlugin\PluginLoader;
use Symfony\Bundle\FrameworkBundle\Console\Application;
use Symfony\Component\Console\Input\ArrayInput;
use Symfony\Component\Console\Output\BufferedOutput;

$root = getcwd();
require $root.'/vendor/autoload.php';

class ContaoAiProbeKernel extends ContaoKernel
{
    public static string $dir;
    public function getCacheDir(): string { return self::$dir; }
    public function getBuildDir(): string { return self::$dir; }
    public function getLogDir(): string { return self::$dir.'/log'; }
}

$out = [];
try {
    ContaoAiProbeKernel::$dir = $root.'/'.$argv[1];
    ContaoKernel::setProjectDir($root);
    (new ReflectionMethod(ContaoKernel::class, 'loadEnv'))->invoke(null, $root, 'prod');
    $kernel = new ContaoAiProbeKernel('prod', false);
    $config = $kernel->getManagerConfig()->all();
    $without = array_filter(explode(',', $argv[2] ?? ''));
    $loader = new PluginLoader();
    $loader->setDisabledPackages(array_values(array_unique(array_merge((array) ($config['contao_manager']['disabled_packages'] ?? []), $without))));
    $kernel->setPluginLoader($loader);
    $kernel->boot();
    $container = $kernel->getContainer();
    $container->get('contao.framework')->initialize();

    if ('inspect' === ($argv[3] ?? '')) {
        $ask = json_decode(stream_get_contents(STDIN), true, 512, JSON_THROW_ON_ERROR);
        $db = $container->get('database_connection');
        $q = static fn ($name) => '`'.str_replace('`', '', $name).'`';
        $existing = $db->fetchFirstColumn('SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()');
        $names = ['tl_module' => 'name', 'tl_page' => 'title', 'tl_form_field' => 'name'];
        $out['usage'] = [];
        foreach ($ask['types'] as $table => $types) {
            if (!$types || !in_array($table, $existing, true)) continue;
            $in = implode(',', array_map([$db, 'quote'], $types));
            $cols = 'id, pid, type'.(isset($names[$table]) ? ', '.$names[$table].' AS name' : ', ptable');
            foreach ($db->fetchAllAssociative("SELECT $cols FROM $table WHERE type IN ($in) ORDER BY id") as $row) {
                $out['usage'][] = ['table' => $table] + $row;
            }
        }
        $modules = [];
        foreach ($out['usage'] as $i => $row) if ('tl_module' === $row['table']) $modules[(int) $row['id']] = $i;
        if ($modules) {
            foreach ($modules as $i) $out['usage'][$i] += ['layouts' => [], 'elements' => []];
            foreach ($db->fetchAllAssociative('SELECT id, modules FROM tl_layout') as $layout) {
                foreach ((array) @unserialize((string) $layout['modules'], ['allowed_classes' => false]) as $entry) {
                    $id = (int) ($entry['mod'] ?? 0);
                    if (isset($modules[$id])) $out['usage'][$modules[$id]]['layouts'][] = (int) $layout['id'];
                }
            }
            $in = implode(',', array_keys($modules));
            foreach ($db->fetchAllAssociative("SELECT id, module FROM tl_content WHERE type = 'module' AND module IN ($in)") as $row) {
                $out['usage'][$modules[(int) $row['module']]]['elements'][] = (int) $row['id'];
            }
        }
        // A template chosen in a layout, module or element: without it the page answers 500.
        if ($ask['templates']) {
            $known = $chosen = [];
            foreach ($out['usage'] as $row) $known[$row['table'].'.'.$row['id']] = true;
            $fields = $db->fetchAllAssociative("SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME LIKE 'tl\\_%' AND DATA_TYPE REGEXP 'char|text|blob' AND (COLUMN_NAME REGEXP '(tpl|template|_layout)$' OR TABLE_NAME = 'tl_layout' AND COLUMN_NAME IN ('jquery', 'mootools', 'scripts', 'analytics')) ORDER BY TABLE_NAME, ORDINAL_POSITION");
            $withId = $db->fetchFirstColumn("SELECT TABLE_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME = 'id'");
            $in = implode(',', array_map([$db, 'quote'], $ask['templates']));
            foreach ($fields as ['t' => $table, 'c' => $column]) {
                if (!in_array($table, $withId, true) || in_array($table, $ask['tables'], true) || in_array($column, $ask['columns'][$table] ?? [], true)) continue;
                $where = $q($column).('tl_layout' === $table ? " <> ''" : " IN ($in)");
                foreach ($db->fetchAllAssociative('SELECT id, '.$q($column).' AS v FROM '.$q($table)." WHERE $where") as $row) {
                    $values = @unserialize((string) $row['v'], ['allowed_classes' => false]);
                    foreach (is_array($values) ? $values : [$row['v']] as $value) {
                        if (in_array($value, $ask['templates'], true) && !isset($known[$table.'.'.$row['id']])) $chosen[$table][(int) $row['id']][$value] = true;
                    }
                }
            }
            $names['tl_layout'] = 'name';
            foreach ($chosen as $table => $records) {
                ksort($records);
                foreach ($records as $id => $values) {
                    $entry = ['table' => $table, 'id' => $id, 'type' => 'template '.implode(', ', array_keys($values))];
                    if (isset($names[$table])) $entry['name'] = $db->fetchOne('SELECT '.$names[$table].' FROM '.$table.' WHERE id = '.$id);
                    $out['usage'][] = $entry;
                }
            }
        }
        $out['tables'] = $out['columns'] = [];
        foreach ($ask['tables'] as $table) {
            if (in_array($table, $existing, true)) $out['tables'][$table] = (int) $db->fetchOne('SELECT COUNT(*) FROM '.$q($table));
        }
        $out['inside'] = [];
        if ($ask['tables']) {
            $in = implode(',', array_map([$db, 'quote'], $ask['tables']));
            foreach ($db->fetchAllAssociative("SELECT ptable, COUNT(*) AS n FROM tl_content WHERE ptable IN ($in) GROUP BY ptable ORDER BY ptable") as $row) {
                $out['inside'][$row['ptable']] = (int) $row['n'];
            }
        }
        foreach ($ask['columns'] as $table => $columns) {
            if (!in_array($table, $existing, true)) continue;
            $defaults = array_column($db->fetchAllAssociative('SHOW COLUMNS FROM '.$q($table)), 'Default', 'Field');
            foreach ($columns as $column) {
                if (!array_key_exists($column, $defaults)) continue;
                $empty = array_unique(['', '0', 'a:0:{}', (string) $defaults[$column]]);
                $in = implode(',', array_map([$db, 'quote'], $empty));
                $out['columns'][$table][$column] = (int) $db->fetchOne('SELECT COUNT(*) FROM '.$q($table).' WHERE '.$q($column).' IS NOT NULL AND CAST('.$q($column)." AS BINARY) NOT IN ($in)");
            }
        }
        $needles = $templates = [];
        $lock = json_decode(file_get_contents($root.'/composer.lock'), true);
        $classmap = is_file($f = $root.'/vendor/composer/autoload_classmap.php') ? require $f : [];
        foreach ($lock['packages'] ?? [] as $package) {
            if (!in_array($package['name'], $ask['packages'], true)) continue;
            foreach (array_keys($package['autoload']['psr-4'] ?? []) as $namespace) {
                if ('' !== trim($namespace, '\\')) $needles[] = trim($namespace, '\\').'\\';
            }
            $dir = realpath($root.'/vendor/'.$package['name']);
            if (!$dir) continue;
            foreach ($classmap as $class => $file) {
                if (str_starts_with((string) realpath($file), $dir.DIRECTORY_SEPARATOR)) $needles[] = $class;
            }
            foreach (['/contao/templates', '/src/Resources/contao/templates', '/templates'] as $sub) {
                if (!is_dir($dir.$sub)) continue;
                foreach (new RecursiveIteratorIterator(new RecursiveDirectoryIterator($dir.$sub, FilesystemIterator::SKIP_DOTS)) as $file) {
                    if ('.' !== $file->getFilename()[0]) $templates[$file->getFilename()] = true;
                }
            }
        }
        $needles = array_values(array_unique($needles));
        $out['code'] = $out['templates'] = [];
        foreach (['src', 'contao', 'config', 'templates'] as $sub) {
            if (!is_dir($root.'/'.$sub)) continue;
            foreach (new RecursiveIteratorIterator(new RecursiveDirectoryIterator($root.'/'.$sub, FilesystemIterator::SKIP_DOTS)) as $file) {
                if (!$file->isFile() || $file->getSize() > 1000000) continue;
                $path = str_replace('\\', '/', substr($file->getPathname(), strlen($root) + 1));
                if ('templates' === $sub && isset($templates[$file->getFilename()])) $out['templates'][] = $path;
                if (!preg_match('/\.(php|ya?ml|xml|twig|html5)$/', $path)) continue;
                $text = str_replace('\\\\', '\\', (string) file_get_contents($file->getPathname()));
                foreach ($needles as $needle) {
                    $end = str_ends_with($needle, '\\') ? '' : '(?![\w\\\\])';
                    if (preg_match('/(?<![\w])'.preg_quote($needle, '/').$end.'/', $text)) { $out['code'][] = $path; break; }
                }
            }
        }
        sort($out['code']); sort($out['templates']);
    } else {
        $flat = static function ($groups) { $all = []; foreach ($groups ?? [] as $group) $all = array_merge($all, array_keys((array) $group)); return $all; };
        $out['bundles'] = array_keys($kernel->getBundles());
        $out['content'] = $flat($GLOBALS['TL_CTE'] ?? []);
        $out['module'] = $flat($GLOBALS['FE_MOD'] ?? []);
        $out['form'] = array_keys($GLOBALS['TL_FFL'] ?? []);
        $out['page'] = array_values(array_unique(array_merge(array_keys($GLOBALS['TL_PTY'] ?? []), $container->has('contao.routing.page_registry') ? $container->get('contao.routing.page_registry')->keys() : [])));
        $out['templates'] = $container->has('contao.twig.filesystem_loader') ? array_map('strval', array_keys($container->get('contao.twig.filesystem_loader')->getInheritanceChains())) : [];
        $app = new Application($kernel);
        $app->setAutoExit(false);
        $app->setCatchExceptions(false);
        $out['commands'] = array_keys($app->all());
        $buffer = new BufferedOutput();
        $app->run(new ArrayInput(['command' => 'contao:migrate', '--dry-run' => true, '--with-deletes' => true, '--schema-only' => true, '--no-interaction' => true, '--format' => 'ndjson']), $buffer);
        foreach (explode("\n", $buffer->fetch()) as $line) {
            $event = json_decode($line, true);
            if ('schema-pending' === ($event['type'] ?? null)) $out['schema'] = $event['commands'];
        }
    }
} catch (Throwable $e) {
    $out = ['error' => $e->getMessage() ?: get_class($e)];
}
echo "\n@@probe ", json_encode($out, JSON_INVALID_UTF8_SUBSTITUTE), "\n";
"""


class ProbeError(Exception):
    """The comparison did not work; `reason` is `site-does-not-boot`, `needed-by-config` or `probe-failed`."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def _answers(text: str) -> list[dict]:
    out = []
    for line in (text or "").splitlines():
        if line.startswith(MARK + " "):
            try:
                value = json.loads(line[len(MARK) + 1:])
            except ValueError:
                continue
            if isinstance(value, dict):
                out.append(value)
    return out


def is_drop(command: str) -> bool:
    return bool(re.match(r"^(DROP|ALTER TABLE \S+ DROP) ", command))


def dropped(commands) -> tuple[list[str], dict]:
    """(tables, {table: columns}) that the DROP statements of Contao's schema update name."""
    tables, columns = [], {}
    for command in commands:
        if m := _DROP_TABLE.match(command):
            tables.append(m.group(1))
        elif m := _ALTER_DROP.match(command):
            for part in m.group(2).split(", "):
                if c := _COLUMN.match(part.strip()):
                    columns.setdefault(m.group(1), []).append(c.group(1))
    return tables, columns


def probe(backend, packages) -> dict:
    """What `packages` bring, where it is used and what they store. ProbeError when it cannot be told.

    `seen` is False when no bundle disappeared without them (a module below system/modules,
    a bundle without a Contao Manager plugin): then the rest says nothing either.
    """
    php = shlex.quote(backend.php_path)
    folder = f"var/contao-ai-probe-{secrets.token_hex(6)}"
    without = shlex.quote(",".join(packages))
    try:
        first = backend.run_raw(
            "find var -maxdepth 1 -type d -name 'contao-ai-probe-*' -mmin +60 -exec rm -rf {} + 2>/dev/null; "
            f"mkdir {folder} && cat > {folder}/probe.php && "
            f"{{ {php} {folder}/probe.php {folder}/with '' </dev/null > {folder}/with.txt 2>/dev/null & "
            f"{php} {folder}/probe.php {folder}/without {without} </dev/null > {folder}/without.txt 2>/dev/null & wait; "
            f"echo; cat {folder}/with.txt; echo '{MARK}-next'; cat {folder}/without.txt; }}",
            stdin_data=_PHP, timeout=TIMEOUT, check=False)["stdout"]
        full, _, reduced = first.partition(MARK + "-next")
        full, reduced = (next(iter(_answers(t)), None) for t in (full, reduced))
        if full is None or reduced is None:
            raise ProbeError("probe-failed", "Contao could not be started beside the site to see what belongs to the "
                                             "extension (no answer; maybe PHP's memory_limit).")
        if "error" in full:
            raise ProbeError("site-does-not-boot", f"Contao does not start as the site is now: {full['error']}")
        if "error" in reduced:
            # Symfony goes on with a list of every namespace it knows.
            why = reduced["error"].split(" Looked for namespace ")[0].rstrip(". ")
            raise ProbeError("needed-by-config", f"Without the extension Contao does not start: {why}. Take out what still refers to it, then plan again.")
        if not isinstance(full.get("schema"), list) or not isinstance(reduced.get("schema"), list):
            raise ProbeError("probe-failed", "Contao did not say what its schema update would do.")

        def only(kind):
            return sorted(set(full.get(kind) or []) - set(reduced.get(kind) or []))

        before = full["schema"]
        drops = [c for c in reduced["schema"] if is_drop(c) and c not in before]
        tables, columns = dropped(drops)
        types = {kind: only(kind) for kind in KINDS}
        ask = {"types": {KINDS[k]: v for k, v in types.items()}, "tables": tables, "columns": columns or {},
               "packages": list(packages), "templates": only("templates")}
        second = backend.run_raw(f"{php} {folder}/probe.php {folder}/with '' inspect 2>/dev/null",
                                 stdin_data=json.dumps(ask), timeout=TIMEOUT, check=False)["stdout"]
        found = next(iter(_answers(second)), {"error": "no answer"})
        if "error" in found:
            raise ProbeError("probe-failed", f"Where the extension is used could not be read: {found['error']}")
    finally:
        try:
            backend.run_raw(f"rm -rf {folder}", check=False)
        except ContaoBackendError:
            pass  # the next probe clears away what is older than an hour
    return {
        "seen": bool(only("bundles")), "bundles": only("bundles"), "types": types, "commands": only("commands"),
        "drops": drops, "pendingDrops": [c for c in before if is_drop(c)],
        "usage": found["usage"],
        "data": {"tables": dict(found["tables"] or {}), "columns": dict(found["columns"] or {}),
                 "inside": dict(found["inside"] or {})},
        "code": found["code"], "templates": found["templates"],
    }


def usage_key(entry: dict) -> str:
    return f"{entry['table']}.{entry['id']}"
