"""`contao update --to X.Y`: plan the move of Contao to a newer branch (v1.25.0).

Like every plan of `contao update`: built and shown first, nothing on the site changes, and
only that plan is ever carried out (core/update_run.py).

Composer is asked for `contao/manager-bundle X.Y.*` together with every other Contao package
the project requires itself: named alone, the manager bundle fails on the others, which stay
fixed. `--minimal-changes` keeps the rest where it is as far as possible; without it the site
ends up with a mixture of Symfony branches.

What a jump needs beyond an update: one step at a time (5.3 -> 5.7 -> 6.0) from the newest
patch with no migration open, the extensions that exclude the target named with the release
that would fit, and the project's own templates looked through for what the target drops.
"""
import re

from contao_ai_cli.cli.helpers import is_newer_version, version_tuple
from contao_ai_cli.core import contao_require, package_info, resolver
from contao_ai_cli.core.bundles import get_package_releases, is_plain_release, newer_branches, newest_patch
from contao_ai_cli.core.contao_update import _why_not, not_reloadable, plan_id, read_situation
from contao_ai_cli.core.update_backup import _php

KIND = "jump"
FLAGS = ("--update-with-all-dependencies", "--minimal-changes")
MANAGER_BUNDLE = "contao/manager-bundle"
OLDEST = (5, 3)
UPGRADE_NOTES = "https://github.com/contao/contao/blob/{branch}/UPGRADE.md"
# DROP statements stay open on purpose (`contao migrate` leaves them out), so they do not block.
_DROP = re.compile(r"\s*(DROP\s|ALTER\s+TABLE\s+\S+\s+DROP\s)", re.I)

_FACTS_PHP = """<?php
$j = json_decode((string) @file_get_contents('composer.json'), true);
$l = json_decode((string) @file_get_contents('composer.lock'), true);
if (!is_array($j) || !is_array($l)) { echo '{}'; exit; }
$needs = [];
foreach (array_merge($l['packages'] ?? [], $l['packages-dev'] ?? []) as $p) {
    $needs[$p['name']] = array_keys($p['require'] ?? []);
}
$o = ['require' => (object) ($j['require'] ?? []), 'needs' => (object) $needs, 'html5' => [], 'twig' => [], 'phpFiles' => 0];
foreach (['templates', 'contao', 'src', 'app'] as $dir) {
    if (!is_dir($dir)) { continue; }
    foreach (new RecursiveIteratorIterator(new RecursiveDirectoryIterator($dir, FilesystemIterator::SKIP_DOTS)) as $f) {
        $path = str_replace('\\\\', '/', $f->getPathname());
        if (!$f->isFile()) { continue; }
        if (str_ends_with($path, '.php')) { $o['phpFiles']++; }
        if (str_ends_with($path, '.html5')) { $o['html5'][] = $path; }
        if (str_ends_with($path, '.twig')
            && preg_match('/insert_tag_raw|@Contao_Global/', (string) file_get_contents($path))) { $o['twig'][] = $path; }
    }
}
sort($o['html5']); sort($o['twig']);
echo json_encode($o);
"""


def read_facts(backend) -> dict | None:
    """The project's own requirements, who needs whom, and its own templates; None when unreadable."""
    facts = _php(backend, _FACTS_PHP)
    return facts if facts and facts.get("require") else None


def crosses_major(plan: dict) -> bool:
    """Read from the planned change of the core, which the plan id covers."""
    core = next((c for c in plan["changes"] if c["package"] == resolver.CORE), None)
    return bool(core and core["from"] and version_tuple(core["from"])[0] != version_tuple(core["to"])[0])


def open_migrations(pending: dict | None) -> list[str]:
    """What `contao migrate` would still do; statements that only drop something are left out."""
    pending = pending or {}
    return [*(pending.get("migrations") or []), *(c for c in pending.get("schema") or [] if not _DROP.match(c))]


def _target(to: str, installed, releases) -> tuple[str | None, str, str]:
    """(target release, "", "") or (None, reason, message)."""
    if not re.fullmatch(r"\d+\.\d+", to or ""):
        return None, "bad-target", f"--to takes a branch as major.minor, such as 5.7, not {to!r}."
    if not is_plain_release(installed):
        return None, "no-version", f"The installed Contao is {installed or 'unknown'}, not a release; no step can be planned from it."
    wanted, current = version_tuple(to), version_tuple(installed)[:2]
    if current < OLDEST:
        return None, "too-old", f"Contao {installed} is installed; jumps are planned from Contao 5.3 on."
    if wanted <= current:
        return None, "not-newer", f"Contao {installed} is installed; {to} is no newer branch. A jump back is not possible."
    if releases is None:
        return None, "packagist-unreachable", "Packagist could not be reached, so the releases of Contao are unknown."
    newest = newest_patch(installed, releases)
    newer = newer_branches(installed, releases)
    if wanted[0] > current[0]:
        same_major = [v for v in newer if version_tuple(v)[0] == current[0]]
        if same_major:
            step = resolver.branch_of(same_major[-1])
            return None, "step-between", (f"Contao {to} is reached from the last {current[0]}.x branch only. Go to {step} first "
                                          f"(--to {step}), check the site, then plan the next jump.")
        if wanted[0] > current[0] + 1:
            return None, "step-between", f"Contao {to} is more than one major version away; go one major version at a time."
    target = next((v for v in newer if resolver.branch_of(v) == to), None)
    if target is None:
        available = ", ".join(resolver.branch_of(v) for v in newer) or "none"
        return None, "no-release", f"There is no stable release of Contao {to}. Newer branches: {available}."
    if newest and is_newer_version(newest, installed):
        return None, "not-newest-patch", (f"Contao {installed} is installed, {newest} is the newest patch of its branch. Update "
                                          f"to it first: `contao update --scope contao`, then plan the jump.")
    return target, "", ""


def _required_php(metadata, target: str) -> str | None:
    release = next((r for r in metadata(resolver.CORE) or [] if str(r.get("version")).lstrip("v") == target), {})
    return (release.get("require") or {}).get("php")


def _requirements(roots: dict, lock, target: str, extra: dict) -> list[dict]:
    """Every requirement Composer is given: [{"package", "from", "to"}], the unchanged ones too."""
    contao = [p for p in roots if p in resolver.contao_packages(lock) and p not in (MANAGER_BUNDLE, resolver.CONFLICTS)]
    out = [{"package": MANAGER_BUNDLE, "from": roots[MANAGER_BUNDLE], "to": f"{resolver.branch_of(target)}.*"}]
    out += [{"package": p, "from": roots[p], "to": resolver.raised_constraint(roots[p], target)} for p in contao]
    out.append({"package": resolver.CONFLICTS, "from": roots.get(resolver.CONFLICTS),
                "to": roots.get(resolver.CONFLICTS) or "*@dev"})
    return out + [{"package": p, "from": roots[p], "to": c or roots[p]} for p, c in extra.items()]


def _parse_with(specs, roots: dict, lock) -> tuple[dict, str | None]:
    extra = {}
    for spec in specs:
        try:
            name, constraint = contao_require.parse_spec(spec)
        except ValueError as e:
            return {}, str(e)
        if name in resolver.contao_packages(lock):
            return {}, f"{name} belongs to Contao and is part of the jump anyway; --with is for extensions."
        if name not in roots:
            return {}, (f"{name} is not required by the project itself. --with takes packages from the `require` part of "
                        f"composer.json; name the one that brings {name}.")
        extra[name] = constraint
    return extra, None


def _with_release(blocker: dict, target: str, roots: dict, needs: dict, metadata, moving) -> dict:
    """The blocker with its newest release that allows the target, and what to do about it."""
    name = blocker["package"]
    releases = metadata(name)
    fits, unread = None, False
    for r in releases or []:
        if not is_plain_release(r.get("version")) or resolver.CORE in (r.get("conflict") or {}):
            continue
        verdicts = {resolver.allows(c, target) for p, c in (r.get("require") or {}).items()
                    if p in moving and p != resolver.CONFLICTS}
        verdict = False if False in verdicts else None if None in verdicts else True
        if verdict:
            fits = str(r["version"]).lstrip("v")
            break
        unread = unread or verdict is None
    branch = resolver.branch_of(target)
    verb = "conflicts with" if blocker["relation"] == "conflicts" else "requires"
    message = f"{name} {blocker['installed']} {verb} {blocker['on']} {blocker['constraint']}. "
    if releases is None:
        message += f"Packagist has no answer for it, so whether a release fits Contao {branch} is unknown."
    elif fits is None and unread:
        message += f"The requirements of its releases could not all be read, so whether one fits Contao {branch} is unknown."
    elif fits is None:
        message += f"No stable release fits Contao {branch} yet."
    elif name in roots:
        spec = name if resolver.allows(roots[name], fits) else f"{name}:^{resolver.branch_of(fits)}"
        message += (f"{fits} fits Contao {branch}; if the user wants it, plan again with `--with {spec}`"
                    + (" (a new major version: read its changelog)." if version_tuple(fits)[:1]
                       != version_tuple(blocker["installed"])[:1] else "."))
    else:
        message += f"{fits} fits Contao {branch}."
    parents = sorted(p for p, names in needs.items() if name in names)
    if name not in roots and parents:
        message += f" It is installed for {', '.join(parents)}."
    return {**blocker, "reason": "excludes-target", "fits": fits, "direct": name in roots, "requiredBy": parents,
            "message": message}


def build_plan(backend, to: str, with_=(), ignore_html5: bool = False, situation: dict | None = None,
               releases=get_package_releases, metadata=package_info.releases_of, describe=package_info.describe,
               facts: dict | None = None) -> dict:
    """The plan to move Contao to the branch `to`. Changes nothing on the site."""
    base = {"kind": KIND, "to": to, "executable": False}

    def refuse(reason, message, **extra):
        return {**base, "status": "error", "code": 1, "reason": reason, "message": message, **extra}

    situation = situation or read_situation(backend)
    lock, composer = situation["lock"], situation["composer"]
    base.update(via=situation["via"], lockHash=situation["lockHash"],
                requirements={"php": situation["php"], "composer": situation["composerVersion"]})
    if lock is None:
        return refuse("no-lock", "composer.lock could not be read; nothing to plan.")
    versions = resolver.locked_versions(lock)
    installed = versions.get(resolver.CORE)
    target, reason, message = _target(to, installed, releases(resolver.CORE))
    if target is None:
        return refuse(reason, message, installed=installed)
    base.update({"from": installed, "target": target})

    if situation["pendingMigrations"] is None:
        return refuse("migrations-unknown", "Whether migrations are open could not be read (contao:migrate --dry-run). A jump "
                                            "needs a database that is up to date.")
    still_open = open_migrations(situation["pendingMigrations"])
    if still_open:
        return refuse("pending-migrations", f"{len(still_open)} migration(s) or schema change(s) are open. Run `contao migrate` "
                                            f"first, then plan the jump.", pending=still_open)
    php_needed = _required_php(metadata, target)
    if php_needed and situation["php"] and resolver.allows(php_needed, situation["php"].split("-")[0]) is False:
        return refuse("php-too-old", f"Contao {target} needs PHP {php_needed}; the shell runs {situation['php']}. The website may "
                                     f"run another version; both have to fit. PHP is changed in the hosting.")

    facts = facts or read_facts(backend)
    if facts is None:
        return refuse("unreadable", "composer.json could not be read on the server.")
    roots = dict(facts["require"])
    if MANAGER_BUNDLE not in roots:
        return refuse("not-managed", f"composer.json does not require {MANAGER_BUNDLE}: not a Contao Managed Edition. A jump of "
                                     f"such a project is not planned here.")
    extra, problem = _parse_with(with_, roots, lock)
    if problem:
        return refuse("bad-with", problem)

    # What the jump leaves to do by hand; from Contao 6 on .html5 templates have no effect.
    major = version_tuple(target)[0] != version_tuple(installed)[0]
    html5 = list(facts["html5"]) if major else []
    base["followUp"] = {"upgradeNotes": UPGRADE_NOTES.format(branch=resolver.branch_of(target)), "html5": html5,
                        "twig": list(facts["twig"]) if major else [], "phpFiles": facts["phpFiles"]}
    html5_message = (f"{len(html5)} own .html5 template(s) would stop working: Contao {to} reads Twig templates only "
                     f"(see followUp.html5).") if html5 and not ignore_html5 else ""

    wanted = _requirements(roots, lock, target, extra)
    items = [f"{r['package']}:{r['to']}" for r in wanted]
    base.update(list=items, requireFlags=list(FLAGS), require=[r for r in wanted if r["from"] != r["to"]])
    answer = contao_require.dry_run(backend, composer, items, FLAGS)
    text = answer["stdout"]
    if contao_require.NO_MINIMAL_CHANGES in text:
        return refuse("composer-too-old", "Composer on the server does not know --minimal-changes (Composer 2.7 or newer). Without "
                                          "it far more packages would move than needed. Update Composer or the Contao Manager.")
    if resolver.out_of_memory(text):
        return refuse("out-of-memory", "Composer ran out of memory on the server while resolving. Raise PHP's memory_limit for "
                                       "the CLI.")
    if answer["returncode"] != 0 or resolver.unresolved(text):
        why, moving = _why_not(backend, composer, resolver.CORE, target), resolver.contao_packages(lock)
        blocked = [_with_release(b, target, roots, facts["needs"], metadata, moving)
                   for b in resolver.core_blockers(why, lock, target)]
        for b in blocked:
            b["named"] = b["package"] in extra
        start = text.find("Problem")
        details = {"blocked": blocked, "composer": text[start if start >= 0 else 0:][:3000]}
        if blocked:
            names = ", ".join(b["package"] for b in blocked)
            return refuse("blocked", " ".join(filter(None, [
                f"Installed packages exclude Contao {target}: {names}. See `blocked` for the releases that fit.", html5_message])),
                **details)
        return refuse("unresolved", " ".join(filter(None, [
            f"Composer cannot resolve Contao {target} for this site.", html5_message])),
            reasons=resolver.why_not_reasons(why), **details)

    changes = resolver.planned_changes(text)
    reached = next((c["to"] for c in changes if c["package"] == resolver.CORE), None)
    if resolver.branch_of(reached) != to:
        return refuse("target-not-reached", f"Composer would leave Contao at {reached or installed} instead of {target}.",
                      changes=changes, composer=text[-3000:])
    if html5_message:
        return refuse("html5-templates", f"{html5_message} Rebuild them as Twig templates first, or plan again with --ignore-html5 "
                                         f"if the user knowingly leaves them behind.", changes=changes)
    added = [c for c in changes if c["action"] == "install" and c["package"] not in versions]
    _, denied = contao_require.check_new_packages(backend, composer, added, describe)
    if denied:
        return refuse(denied.pop("reason"), denied.pop("message"), changes=changes, **denied)

    notes = ["Carry this out on a test copy of the site first, and look at the pages and the back end there.",
             f"The website must run PHP {php_needed or 'as Contao ' + to + ' requires it (unknown: Packagist gave no answer)'}. "
             f"Only the PHP of the shell was checked ({situation['php'] or 'unknown'}); check the website's in the hosting."]
    if is_newer_version(target, reached):
        notes.append(f"Composer reaches {reached}, not the newest release {target}.")
    if html5:
        notes.append(f"{len(html5)} own .html5 template(s) stop working with this jump (see followUp.html5).")
    downgrades = [c["package"] for c in changes if c["action"] == "downgrade"]
    if downgrades:
        notes.append("Goes back to an older release: " + ", ".join(downgrades))
    findings = situation["findings"] or {}
    after = {**versions, **{c["package"]: c["to"] for c in changes}}
    fixed, remaining = resolver.split_findings(findings, after) if findings else ([], [])
    return {**base, "status": "ok", "executable": True, "ignoreHtml5": ignore_html5, "changes": changes, "notes": notes,
            "id": plan_id(situation["lockHash"], [KIND, *items, *FLAGS], False, changes),
            "branchChanges": [{"package": c["package"], "from": resolver.branch_of(c["from"]),
                               "to": resolver.branch_of(c["to"]), "fix": None}
                              for c in changes if c["from"] and c["to"]
                              and not c["package"].startswith(("contao/", "symfony/"))
                              and resolver.branch_of(c["from"]) != resolver.branch_of(c["to"])],
            "fixes": fixed, "remaining": remaining, "blocked": [], "rounds": [],
            "pendingMigrations": situation["pendingMigrations"], "notReloadable": not_reloadable(lock)}
