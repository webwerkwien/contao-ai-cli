"""
DCA schema sync for contao-ai-cli.

Fetches field definitions from the live Contao server via debug:dca,
extracts field metadata (mandatory, inputType, options, label),
and stores them as a local JSON schema per session.

Schema files are stored at:
  ~/.contao-ai-cli/schemas/<session-name>/<table>.json

Usage:
  schema = sync_table(backend, 'tl_user', session_path)
  fields = mandatory_fields('tl_user', session_path)
"""
import json
import logging
import os
import shlex
from datetime import datetime

from contao_ai_cli.utils.contao_backend import ContaoBackend, ContaoBackendError
from contao_ai_cli.utils.vardump_parser import parse_vardump

logger = logging.getLogger(__name__)

# Fallback tables used when the server DCA cache is not reachable
FALLBACK_TABLES = [
    'tl_user',
    'tl_page',
    'tl_article',
    'tl_content',
    'tl_member',
]

# Path to the compiled DCA cache relative to contao_root
_DCA_CACHE_PATH = 'var/cache/prod/contao/dca'

# Static options for PHP-function-based callbacks (Contao core, rarely changes)
# ISO 639-1 language codes supported by Contao 5
STATIC_OPTIONS: dict[tuple, dict] = {
    ('tl_user', 'language'): {
        'ar': 'Arabic', 'be': 'Belarusian', 'bg': 'Bulgarian', 'bs': 'Bosnian',
        'ca': 'Catalan', 'cs': 'Czech', 'cy': 'Welsh', 'da': 'Danish',
        'de': 'German', 'el': 'Greek', 'en': 'English', 'es': 'Spanish',
        'et': 'Estonian', 'eu': 'Basque', 'fa': 'Persian', 'fi': 'Finnish',
        'fr': 'French', 'gl': 'Galician', 'he': 'Hebrew', 'hr': 'Croatian',
        'hu': 'Hungarian', 'hy': 'Armenian', 'id': 'Indonesian', 'it': 'Italian',
        'ja': 'Japanese', 'ka': 'Georgian', 'ko': 'Korean', 'lt': 'Lithuanian',
        'lv': 'Latvian', 'mk': 'Macedonian', 'ms': 'Malay', 'nl': 'Dutch',
        'nn': 'Norwegian Nynorsk', 'no': 'Norwegian', 'pl': 'Polish',
        'pt': 'Portuguese', 'rm': 'Romansh', 'ro': 'Romanian', 'ru': 'Russian',
        'sk': 'Slovak', 'sl': 'Slovenian', 'sq': 'Albanian', 'sr': 'Serbian',
        'sv': 'Swedish', 'sw': 'Swahili', 'th': 'Thai', 'tr': 'Turkish',
        'uk': 'Ukrainian', 'ur': 'Urdu', 'vi': 'Vietnamese', 'zh': 'Chinese',
    },
    ('tl_member', 'language'): {
        'ar': 'Arabic', 'de': 'German', 'en': 'English', 'es': 'Spanish',
        'fr': 'French', 'it': 'Italian', 'nl': 'Dutch', 'pl': 'Polish',
        'pt': 'Portuguese', 'ru': 'Russian', 'tr': 'Turkish', 'zh': 'Chinese',
    },
    # Contao 5 core page types (extensions may register additional types)
    ('tl_page', 'type'): {
        'regular': 'Regular page', 'forward': 'Forward', 'redirect': 'Redirect',
        'root': 'Root page', 'error_401': 'Error 401', 'error_403': 'Error 403',
        'error_404': 'Error 404', 'error_410': 'Error 410', 'error_503': 'Error 503',
        'logout': 'Logout',
    },
}

# SQL queries to resolve table-based option callbacks
# Returns rows with 'id' and 'name' columns
# Fallback for a core without `contao:dca:options`: the table holding the options and its
# label column, read through contao:record:list (JSON). Until v1.10.0 these were SQL
# strings through doctrine:query:sql and its ASCII table — the parser that shifted columns
# at umlauts in v0.3.3.
TABLE_OPTION_SOURCES: dict[tuple, tuple[str, str]] = {
    ('tl_user',   'groups'):         ('tl_user_group', 'name'),
    ('tl_member', 'groups'):         ('tl_member_group', 'name'),
    ('tl_page',   'groups'):         ('tl_member_group', 'name'),
    ('tl_page',   'layout'):         ('tl_layout', 'name'),
    ('tl_page',   'subpageLayout'):  ('tl_layout', 'name'),
    ('tl_page',   'newsArchives'):   ('tl_news_archive', 'title'),
    ('tl_page',   'eventCalendars'): ('tl_calendar', 'title'),
    ('tl_page',   'imgSize'):        ('tl_image_size', 'name'),
    ('tl_member', 'newsletter'):     ('tl_newsletter_channel', 'title'),
}


def _options_from_records(backend: ContaoBackend, table: str, label: str) -> dict:
    """`{id: label}` for every row of TABLE, page by page — record:list returns 100 at most."""
    from contao_ai_cli.core.contao_ops import record_list

    options, offset = {}, 0
    while True:
        answer = record_list(backend, table, fields=["id", label], order=f"{label} ASC", limit=100, offset=offset)
        rows = answer.get("results") if isinstance(answer, dict) else None
        if not isinstance(rows, list):
            raise ContaoBackendError(f"record:list {table} gave no rows: {answer!r}"[:300])
        for row in rows:
            if isinstance(row, dict) and "id" in row:
                options[str(row["id"])] = row.get(label)
        offset += len(rows)
        if not rows or offset >= int(answer.get("total") or 0):
            return options


# ── storage helpers ──────────────────────────────────────────────────────────

def _schema_dir(session_path: str) -> str:
    session_name = os.path.splitext(os.path.basename(session_path))[0]
    base = os.path.dirname(session_path)
    return os.path.join(base, 'schemas', session_name)


def _schema_path(table: str, session_path: str) -> str:
    return os.path.join(_schema_dir(session_path), f'{table}.json')


# ── extraction helpers ───────────────────────────────────────────────────────

def _extract_label(raw_label) -> str | None:
    """Extract human-readable label from DCA label value."""
    if isinstance(raw_label, dict):
        return raw_label.get(0) or raw_label.get('0')
    if isinstance(raw_label, list):
        return raw_label[0] if raw_label else None
    if isinstance(raw_label, str):
        return raw_label
    return None


def _extract_options(fdef: dict) -> object | None:
    """Extract allowed options, or '__callback__' if dynamic."""
    opts = fdef.get('options')
    if opts in ('__closure__', '__callback__') or callable(opts):
        return '__callback__'
    if isinstance(opts, str) and opts.startswith('__identifier__:'):
        return '__callback__'

    cb = fdef.get('options_callback') or fdef.get('options_wizard')
    if cb is not None:
        return '__callback__'

    if isinstance(opts, dict):
        ev = fdef.get('eval')
        if all(isinstance(k, int) for k in opts):
            # A PHP list only when the keys are exactly 0..n-1 and isAssociative is
            # not set. Otherwise the key is the stored value, the text the label:
            # tl_page.useSSL (isAssociative, stores 0/1) and image sizes
            # like array(6 => 'ConpAI Hero'). Same {value: label} shape as
            # _server_options().
            associative = isinstance(ev, dict) and ev.get('isAssociative')
            if not associative and sorted(opts) == list(range(len(opts))):
                return [opts[k] for k in sorted(opts)]
            return {str(k): opts[k] for k in sorted(opts)}
        return opts
    return opts


def _build_field_entry(fname: str, fdef: dict) -> dict:
    """Build a clean schema entry for one field."""
    if not isinstance(fdef, dict):
        return {'label': None, 'inputType': None, 'mandatory': False}

    ev = fdef.get('eval') or {}
    if not isinstance(ev, dict):
        ev = {}

    return {
        'label':      _extract_label(fdef.get('label')),
        'inputType':  fdef.get('inputType'),
        'mandatory':  bool(ev.get('mandatory', False)),
        'unique':     bool(ev.get('unique', False)),
        'maxlength':  ev.get('maxlength'),
        'rgxp':       ev.get('rgxp'),
        'options':    _extract_options(fdef),
    }


# ── public API ───────────────────────────────────────────────────────────────

def sync_table(backend: ContaoBackend, table: str, session_path: str) -> dict:
    """
    Fetch DCA for *table* from the server and save a local schema JSON.
    Returns the schema dict.
    """
    result = backend.run(f'debug:dca {shlex.quote(table)} fields')
    raw = result['stdout']

    fields_raw = parse_vardump(raw)
    if not isinstance(fields_raw, dict):
        raise ContaoBackendError(f'Unexpected DCA output for {table}')

    fields = {
        fname: _build_field_entry(fname, fdef)
        for fname, fdef in fields_raw.items()
        if isinstance(fname, str)   # skip integer meta-keys
    }

    schema = {
        'table':   table,
        'fetched': datetime.now().isoformat(timespec='seconds'),
        'fields':  fields,
    }

    os.makedirs(_schema_dir(session_path), exist_ok=True)
    with open(_schema_path(table, session_path), 'w', encoding='utf-8') as f:
        json.dump(schema, f, indent=2, ensure_ascii=False)

    return schema


def discover_tables(backend: ContaoBackend) -> list[str]:
    """
    Discover all registered DCA tables by listing the compiled cache directory.
    Returns sorted list of table names (e.g. ['tl_article', 'tl_news', ...]).
    Falls back to FALLBACK_TABLES if the cache directory is not accessible.
    """
    try:
        result = backend.run_raw(f'ls {_DCA_CACHE_PATH}/')
        tables = sorted(
            fname.replace('.php', '')
            for fname in result['stdout'].split()
            if fname.endswith('.php') and fname.startswith('tl_')
        )
        return tables if tables else FALLBACK_TABLES
    except Exception as e:
        logger.warning("discover_tables failed, falling back to static list: %s", e)
        return FALLBACK_TABLES


def sync_all(backend: ContaoBackend, session_path: str,
             tables: list | None = None) -> dict:
    """
    Sync schemas for multiple tables. Returns {table: schema|error}.
    If *tables* is None, discovers all registered tables from the server.
    """
    if tables is None:
        tables = discover_tables(backend)
    results = {}
    for table in tables:
        try:
            results[table] = sync_table(backend, table, session_path)
        except Exception as e:
            results[table] = {'error': str(e)}
    return results


def forget(table: str, session_path: str) -> None:
    """Remove the cached schema of a table that is gone."""
    try:
        os.remove(_schema_path(table, session_path))
    except FileNotFoundError:
        pass


def cached_tables(session_path: str) -> list[str]:
    """The tables whose schema is stored for this session."""
    try:
        return sorted(f[:-5] for f in os.listdir(_schema_dir(session_path)) if f.endswith('.json'))
    except OSError:
        return []


def load_schema(table: str, session_path: str) -> dict | None:
    """Load cached schema for *table*. Returns None if not synced yet."""
    path = _schema_path(table, session_path)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def mandatory_fields(table: str, session_path: str) -> list[str]:
    """Return sorted list of mandatory field names for *table*."""
    schema = load_schema(table, session_path)
    if not schema:
        return []
    return sorted(
        fname for fname, fdef in schema['fields'].items()
        if fdef.get('mandatory')
    )


def validate_fields(table: str, provided: dict, session_path: str) -> list[str]:
    """
    Check *provided* field values against the cached DCA schema for *table*.

    Returns a list of missing mandatory field names. Empty list = all good.

    If no schema is cached yet, returns [] with a warning side-effect
    (validation is skipped rather than blocking the command).

    *provided* is a dict of {field_name: value} where value=None or ""
    counts as missing.
    """
    schema = load_schema(table, session_path)
    if schema is None:
        return []   # no schema → skip validation silently

    missing = []
    for fname, fdef in schema['fields'].items():
        if not fdef.get('mandatory'):
            continue
        val = provided.get(fname)
        # None, empty string, or missing key all count as "not provided"
        if val is None or val == '':
            missing.append(fname)
    return missing


def palette(backend: ContaoBackend, table: str, record: dict) -> dict:
    """The fields and mandatory fields of the palette a record gets (core-bundle v0.16.0).

    The server builds Contao's own palette from the record — `type=root`,
    `enableCsp=1` — so only what applies to that kind of record is mandatory. The
    cached `schema mandatory` lists every field of the table at once.
    """
    cmd = f'contao:dca:palette {shlex.quote(table)}'
    for k, v in record.items():
        cmd += f' --set {shlex.quote(f"{k}={v}")}'
    res = backend.run(cmd)
    try:
        data = json.loads(res['stdout'])
    except (ValueError, KeyError, TypeError):
        return {'status': 'error',
                'message': 'The server cannot build palettes — it needs contao-ai-core-bundle v0.16.0. '
                           f"Server said: {str(res.get('stdout', ''))[:200] if isinstance(res, dict) else res}"}
    return data


def _server_options(backend: ContaoBackend, table: str, field: str, record: dict | None) -> dict | None:
    """Ask `contao:dca:options` for a field's options; None when it cannot answer.

    List-form options come back as {value: value}, so every caller sees one shape.
    """
    cmd = f'contao:dca:options {shlex.quote(table)} {shlex.quote(field)}'
    for k, v in (record or {}).items():
        cmd += f' --set {shlex.quote(f"{k}={v}")}'
    try:
        res = backend.run(cmd)
        data = json.loads(res['stdout']) if isinstance(res, dict) else None
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(data, dict) or data.get('status') != 'ok':
        return None
    options = data.get('options')
    if isinstance(options, list):
        return {str(v): str(v) for v in options}
    if isinstance(options, dict):
        return options
    return None


def resolve_callback_options(
    backend: ContaoBackend,
    table: str,
    session_path: str,
    field: str | None = None,
    record: dict | None = None,
) -> dict:
    """
    Resolve __callback__ options in the cached schema for *table*.

    Tries static lists first, then live SQL queries via doctrine:query:sql.
    Updates the cached schema JSON in-place and returns a result dict:
      {field_name: resolved_options | '__unresolved__'}

    If *field* is given, only that field is processed.
    Raises ValueError if no schema is cached yet.
    """
    schema = load_schema(table, session_path)
    if schema is None:
        raise ValueError(f"No schema for '{table}'. Run: schema sync {table}")

    if field:
        if field not in schema['fields']:
            raise ValueError(f"Field '{field}' not found in schema for '{table}'")
        candidates = [(field, schema['fields'][field])]
    else:
        candidates = [
            (f, d) for f, d in schema['fields'].items()
            if d.get('options') == '__callback__'
        ]

    results = {}
    changed = False

    for fname, fdef in candidates:
        key = (table, fname)

        # The installation first (core-bundle v0.16.0): it calls the field's own
        # options callback, so page types and templates a bundle adds are there.
        # The lists below are the fallback for an older core-bundle. Until CLI
        # v0.18.0 they were the only source, and `tl_page.type` missed
        # `consho_product` on an installation with Consho (measured).
        server_options = _server_options(backend, table, fname, record)
        if server_options is not None:
            schema['fields'][fname]['options'] = server_options
            results[fname] = server_options
            changed = True
            continue

        if key in STATIC_OPTIONS:
            schema['fields'][fname]['options'] = STATIC_OPTIONS[key]
            results[fname] = STATIC_OPTIONS[key]
            changed = True
            continue

        if key in TABLE_OPTION_SOURCES:
            try:
                options = _options_from_records(backend, *TABLE_OPTION_SOURCES[key])
                if options:
                    schema['fields'][fname]['options'] = options
                    results[fname] = options
                    changed = True
                    continue
            except Exception as e:
                logger.warning("resolve_callback_options failed for %s.%s: %s", table, fname, e)

        results[fname] = '__unresolved__'

    if changed:
        with open(_schema_path(table, session_path), 'w', encoding='utf-8') as f:
            json.dump(schema, f, indent=2, ensure_ascii=False)

    return results


def field_summary(table: str, session_path: str) -> list[dict]:
    """
    Return a list of field summaries suitable for display.
    Each entry: {field, label, inputType, mandatory, options}.
    """
    schema = load_schema(table, session_path)
    if not schema:
        return []
    return [
        {
            'field':     fname,
            'label':     fdef.get('label', ''),
            'inputType': fdef.get('inputType', ''),
            'mandatory': fdef.get('mandatory', False),
            'options':   fdef.get('options'),
        }
        for fname, fdef in schema['fields'].items()
    ]
