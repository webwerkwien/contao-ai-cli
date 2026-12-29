# Changelog

All notable changes to this project are documented here. The project adheres to [Semantic Versioning](https://semver.org/); before 1.0.0, minor versions could change interfaces.

This file was reconstructed from the git history and the GitHub releases on 2026-08-24, so entries before that date describe what the tags contain rather than what was written at release time.

## v1.27.0 - 2026-12-29

Works with the same core versions as v1.26.2; nothing new needs contao-ai-core-bundle.

### Added

- **`contao update --raise <vendor/package>:<constraint>` takes an installed extension to a newer
  branch**, such as 3.1 to 3.2 or 0.9 to 0.10: planned first, then exactly that plan with
  `--plan ID --yes`, with backup, maintenance mode, `contao:migrate` and page check. The constraint
  goes into `composer.json` as given. Repeatable, for extensions that only fit together. With the
  bare name it lists the newer branches, those of private repositories included, and plans nothing.
- The plan marks a new major version, and below 1.0 every new branch, as `breaking`, and names the
  branches in between. After a migration `wayBack` brings code and database back together.
- `contao update --package` names the newer branches it does not take (`newerBranches`).

### Changed

- The `migrate` field of an update or installation has `unreadable: true` when `contao:migrate`
  gave no report; until now that read like "nothing to migrate".
- `contao require` points to `contao update --raise` when the extension is already installed.

## v1.26.2 - 2026-12-28

### Fixed

- Page check of an update: pages that cannot be fetched from outside are asked through the
  Contao kernel, now in one PHP process each. From the second page on they were reported with
  status 500 before and after the update alike, so a page that really broke went unnoticed;
  the error also appeared in the site's log.
- `contao remove` finds layouts, modules and elements that have one of the extension's
  templates chosen (`usage`, type `template <name>`), such as a JavaScript template in a page
  layout. The plan called such an extension unused, and the pages answered 500 without it.
- `contao update --to` names an extension that excludes the new branch only through another
  Contao package, such as `contao/manager-bundle` (`blocked`), instead of answering
  `unresolved`. Each entry of `blocked` has `on`: the package it is bound to.

## v1.26.1 - 2026-12-28

### Fixed

- `contao remove` reports elements and modules that show nothing after the removal
  (`newLogErrors`) also when the log already held the same message from before.

## v1.26.0 - 2026-12-28

Works with the same core versions as v1.25.0; nothing new needs contao-ai-core-bundle.

### Added

- **`contao remove <vendor/package>` removes one Contao extension**: planned first, then exactly
  that plan with `--plan ID --yes`, with the backup, checks and way back of `contao require`. The
  plan names the elements, modules, pages and form fields that still use the extension, the
  layouts that include its modules, project files that name its classes, and its tables and
  columns with what is in them.
- A plan for an extension that is still used is refused; `--ignore-usage` plans it knowingly.
- The extension's tables and columns stay. `--drop-data` plans to delete them too, through
  Contao's own migration and only while it would delete nothing else. Contao drops an index of
  the extension in both cases; the plan names it.
- The plan says that a later jump to Contao 6 does not convert texts kept from a removed
  extension.
- Refused before Composer runs: a package another one needs, and one `composer.json` does not
  name. Composer would update other packages instead.

## v1.25.0 - 2026-12-28

Works with the same core versions as v1.24.0; nothing new needs contao-ai-core-bundle.

### Added

- **`contao update --to X.Y` moves Contao to a newer branch** (5.3 to 5.7, 5.7 to 6.0): planned
  first, then exactly that plan with `--plan ID --yes`. The plan names every constraint that
  changes in `composer.json`, extensions that exclude the target together with the release
  that would fit, and for Contao 6 the project's own `.html5` templates. `--with
  VENDOR/PACKAGE[:CONSTRAINT]` raises an extension in the same plan, `--ignore-html5` leaves
  templates behind knowingly.
- The run of such a plan synchronises the files around a new major version, switches the
  maintenance mode on again when a page got worse, gives one way back for code and database
  together, and reads every cached schema again.
- `health` names the command next to newer Contao branches.

### Fixed

- `contao update` and `contao require` answer with `wayBack` also when the connection breaks
  after the backup was made.

## v1.24.0 - 2026-12-28

Works with the same core versions as v1.23.0; nothing new needs contao-ai-core-bundle.

### Added

- **`contao require VENDOR/PACKAGE[:CONSTRAINT]` installs one new Contao extension**: planned
  first, then exactly that plan with `--plan ID --yes`, with the backup, maintenance mode,
  migration, page check and way back of `contao update`. The plan names the constraint for
  `composer.json`, type, licence, source and age of the package, and everything that comes
  along. Installed packages move only when it cannot be done otherwise, Contao itself never.
  When no release fits the site, `reason` and `message` name the requirement in the way.
- The answer of a run lists new and changed tables (`migrate.tables`) and new console commands
  (`newCommands`), and refreshes the cached schemas of the changed tables (`schemaSynced`).

### Changed

- `bundle install` and `bundle update` with another package point to `contao require` and
  `contao update --package` instead of Composer commands.
- `contao update --plan` refuses a saved plan whose content was edited afterwards.

## v1.23.0 - 2026-12-22

Works with the same core versions as v1.22.0; nothing new needs contao-ai-core-bundle.

### Added

- **`contao update --allow-minor PACKAGE`** lets one package move to the nearest newer branch
  that fixes its vulnerability, for packages that publish a fix only there. It stays within
  the major version, takes along only packages bound to it by `self.version`, and
  the plan lists the move in `branchChanges`. Refused for `contao/*` and `symfony/*` (their
  packages move together), for 0.x versions, and for a package without such a
  vulnerability. Repeatable, and never saved with `--save`.

### Changed

- `blocked` entries with `newer-branch-only` carry `command`, the call that allows the move,
  where it is possible; otherwise `message` says why not.
- `contao update --package` answers with `newer-branch-only` when the only fix is on a newer
  branch, instead of Composer's text about security advisories, and still plans the other
  packages named.
- A plan for the security scope that leaves vulnerabilities open says in `message` how many
  it closes or that they stay open, also when it changes other packages.
- `branchChanges` also names dependencies that `--with-dependencies` moves to another branch.

## v1.22.0 - 2026-12-18

Works with the same core versions as v1.21.0; nothing new needs contao-ai-core-bundle.

### Added

- **`contao update` plans an update of Contao and its packages** without changing the site:
  `--scope security` (fix the known vulnerabilities), `--scope contao` (newest patch of the
  installed branch, with all packages released together with it), both, or `--package`.
  The plan holds each package to its installed branch, adds the partners Composer asks for,
  names what a dependency holds back, and lists `changes`, `fixes`, `remaining`, `blocked`
  and pending migrations. `--with-dependencies` lets dependencies move as the Contao Manager
  does. Without a scope it shows the situation only.
- **`contao update --plan ID --yes` carries out exactly that plan**: a lock on the server,
  the dry run again (it stops when anything differs), a backup to a folder outside the
  public folder that is read back, `composer.lock` checked against the plan before anything
  is installed, the maintenance mode, `composer install`, migrations without deletes, the
  cache, and afterwards `composer.lock`, `composer audit`, the pages and the prod log
  again. The answer names the way back for code and database apart. A failure after
  Composer started leaves the maintenance mode on and says how to turn it off. Without
  `--yes` it only shows the steps.
- **Settings per site:** `contao update --save` keeps the scope, backup folder and level,
  pages to check and the maintenance choice in the session; `health` shows them.
- **`bundle update` checks the site** before and after and answers with `siteCheck`.

### Changed

- The guide's section "Updating Contao" describes the new command and every field of its
  answers.

## v1.21.0 - 2026-12-18

Works with the same core versions as v1.20.1; nothing new needs contao-ai-core-bundle.

### Added

- **`health` names the newest Contao patch** of the installed branch: `contao.latestPatch`,
  `contao.update_available` and `contao.newerBranches` beside `contao.installed`. A newer
  branch is listed apart and never counts as an update. When Packagist cannot be reached,
  the fields are `null`, never "current".
- **`health` reports the Contao Manager's own version** in a new `manager` key (`present`,
  `installed`, `latest`, `update_available`). A newer version shows up in `nextSteps` as an
  optional `manager update --yes`.
- **`manager status` and `manager update [--yes]`.** `manager update` runs the Contao
  Manager's own self-update, separate from Contao, and reports success only when the new
  version reads back. Without `--yes` it only shows what would happen.
- The guide has a new section "Updating Contao": the order of an update through Composer
  and four traps to avoid.

## v1.20.1 - 2026-11-20

Works with the same core versions as v1.20.0.

### Changed

- The guide's section on Windows PowerShell 5.1 now covers unit fields such as `headline`:
  the shell drops the inner double quotes of `--set 'headline={"value":"…","unit":"h1"}'`.
  contao-ai-core-bundle v1.18.2 refuses what arrives; earlier versions stored it as the
  headline text. The section also points to `--set-file` for JSON values.

## v1.20.0 - 2026-11-13

Needs contao-ai-core-bundle v1.18.0 for `file usages`; everything else works with the same
core versions as v1.19.0.

### Added

- `file usages --path files/… [--paths-only]` lists where a file or folder is used; needs
  contao-ai-core-bundle v1.18.0.

## v1.19.0 - 2026-11-13

Needs contao-ai-core-bundle v1.17.0 for `content copy` and `article copy`; everything
else works with the same core versions as v1.18.1.

### Added

- **`content copy <id>` and `article copy <id>`** duplicate a content element or an article
  as copy and paste in Contao's back end: every field of the source and its children come
  along, a copied article is unpublished. `--operator <username>` names the Contao user you
  act for: the copy is marked "(copy)" in their back-end language and a copied article
  belongs to them. Without a target the copy goes directly behind the
  source; `--after <id>` puts it behind another record, `--to <id>` behind the last child of
  a parent (`content copy` also `--ptable`). Needs contao-ai-core-bundle v1.17.0; the agent
  guide explains when to copy rather than create.

### Changed

- **`record clone` marks the clone in the language of `--operator`** with
  contao-ai-core-bundle v1.17.0: "(Kopie)" for a Contao user working in German, "(copy)"
  without `--operator`; aliases derived from the title follow. With `--recursive` only the
  cloned page is marked, its subpages keep their titles, as in the back end. The agent
  guide says so.

## v1.18.1 - 2026-11-03

Works with the same core versions as v1.18.0.

### Changed

- The agent guide (`contao-ai-cli guide`) asks for column names to be read from
  `record schema` rather than inferred, and describes its `column` and `storedIn` flags
  (core-bundle v1.16.0). No change in behaviour.

## v1.18.0 - 2026-11-01

Needs contao-ai-core-bundle v1.15.0 for `file rename` and `template rename`; everything
else works with the same core versions as v1.17.0.

### Added

- **`file rename --path <file|folder> --name <new name>`** renames a file or folder in
  place and keeps its UUIDs. Like `file move` it lists texts that name the old path as
  `pathUsages`; a refusal (name exists, `--name` not a name, a file's extension changed)
  keeps its message and exits 1. As in the back end, a file keeps its extension.
- **`template rename --path templates/….html.twig --name <variant>`** renames a template
  variant as Contao's Template Studio does; content elements, front-end modules and page
  layouts using it follow the new name, each with a version (`migratedUsages`). Before,
  `template write` plus `template delete` reset them to the default template.

## v1.17.0 - 2026-10-30

Works with the same core versions as v1.16.0; `--allow-code` matters from
contao-ai-core-bundle v1.14.0.

### Added

- **`theme import --allow-code`.** core-bundle v1.14.0 lists files the server runs —
  templates, PHP, `.htaccess` — in `code_files` and imports such an archive only with the
  flag. Without it the CLI stops after the preview, also with `--yes`, and says so in
  `next`; the confirmation at a terminal names the number of such files. Against an older
  core-bundle the flag is not sent.

## v1.16.0 - 2026-10-25

Needs contao-ai-core-bundle v1.13.0 for `apply`; everything else works with the same core
versions as v1.14.0.

### Added

- **`apply --file`** — page, article and content writes from one JSON plan:
  - one connection and one transaction: a failing step rolls back the whole plan, and the
    answer names the step;
  - each step is an existing command (`page create`, `content update`, `language link`, …)
    with its own checks, versions and log entries;
  - `@name` hands the ID of an earlier step to a later one, as a whole value or inside an
    insert tag (`{{link_url::@name}}`);
  - the server checks the whole plan before the first write and lists every problem;
  - `--dry-run` runs every step on the server and rolls back;
  - deletions in the plan are asked about once, `--yes` skips that;
  - the time limit grows with the number of steps; when it is reached, the error says the
    run may still have written.

## v1.15.0 - 2026-10-25

Works with the same core versions as v1.14.0.

### Added

- **`--json` after any command** — `news list --json` now does what `--json news list`
  does. Until now 26 commands, most `list` commands among them, took the flag only
  before the command name and answered `No such option` after it. `repl` is interactive
  and stays without it.
- **A suggestion for a command name that does not exist** — `content get` answers
  `No such command 'get'. Did you mean 'content read'?`, also inside the `--json` error
  object and in `repl`. Covers common names from other tools (`get`, `show`, `edit`, `set`, `add`,
  `new`, `remove`, `rm`, `ls` and a few more) where the group has the matching command,
  and close spellings (`pages` → `page`). No aliases: the exit code stays 2.

### Changed

- `guide` prints `GUIDE.md`, how to use the CLI; `--path` names that file.

## v1.14.1 - 2026-10-24

Works with the same core versions as v1.14.0.

### Changed

- Overhaul of code comments and the agent guide (`contao-ai-cli guide`). No change in behaviour.

## v1.14.0 - 2026-10-22

Needs contao-ai-core-bundle v1.12.0 for `--after` and `--offset`; everything else works
with the core versions v1.13.1 worked with.

### Added

- **`--after <ID>` for `page create`, `article create` and `content create`** — the new
  record goes directly behind that sibling, below its parent (an element also takes its
  parent table), as `move --after` places it. Instead of `--pid`: with `--after` the CLI
  sends neither `--pid` nor `--ptable`, and refuses them when given. Until now an element
  between two others meant computing `--set sorting=` by hand.
- **`content find --offset`** — the next page of results while the answer says
  `more: true`; up to 50 per call.

### Changed

- `content create` and `article create` no longer require `--pid` when `--after` is
  given; one of the two is required. `page create` keeps `--pid 0` as its default.
- `article create` sends `--column` only when given: without it the core places the
  article in `main`, or with `--after` in the column of that article. "main" always went
  along before and would have overridden the sibling's column.

## v1.13.1 - 2026-10-20

Works with the core versions v1.13.0 worked with; the new answers come from
contao-ai-core-bundle v1.11.1.

### Changed

- `language link` and `language check` pass on what core v1.11.1 says about articles that
  cannot be linked: the refusal names the unpublished page or root, and `language check`
  lists them apart as `unlinkableArticles` with the reason. AGENTS.md and the help text
  say so — such an article cannot be linked until that page is published, here or in the
  back end.

## v1.13.0 - 2026-10-20

Needs contao-ai-core-bundle v1.11.0 for `language versions` and the `versions` of
`content find`; everything else works with the core versions v1.12.0 worked with.

### Added

- **`language versions --table --id`** — the linked language versions of a page, article,
  news item, event or FAQ, each with root and language, and the other website roots
  (`otherRoots`); when none is linked, a note that a version may exist there without a
  link (`contao:language:versions`, core v1.11.0, changelanguage on the server). An id
  below 1 is refused before anything is sent.
- `content find` passes on what core v1.11.0 adds: the linked versions of each hit's page
  and article (`versions.page`, `versions.article`; of a news item's or event's element
  `versions.entry`), the website roots when there are several, and without changelanguage
  on such a site a `versionsNote`. AGENTS.md: look before saying anything about other
  languages.

### Fixed

- A language command missing because terminal42/contao-changelanguage is not installed
  no longer gets the hint that the command "does not exist in that bundle at all"; the
  hint names the package (true since v1.4.0 for `link` and `check` as well).

  A chat changed the English slider headline and told the user
  the page existed in English only; the linked German page had the same slider.

## v1.12.0 - 2026-10-20

Needs contao-ai-core-bundle v1.10.0 for `content find`; everything else works with the
core versions v1.11.1 worked with.

### Added

- **`content find <text> [--limit] [--root]`** — content elements whose headline, text or
  HTML contains the text, each with article, page, root and the root's language — or,
  for an element of a news entry or event, that entry under `parent`; `more` says when
  there are more than `--limit` (`contao:content:find`, core v1.10.0). A text starting
  with `-` is passed after `--`, so it is not read as an option. `search query --help`
  points to it. Not the search index: that answers pages, and a
  page with `noindex` — a staging site, a showcase — is never in it. A chat
  needed 9–10 calls to find one slider headline that way.
- The guide says how to change a text on a site with several languages: the element that
  shows the quoted text, in its language, then ask whether the translations follow.

## v1.11.1 - 2026-10-15

Works with every contao-ai-core-bundle v1.11.0 worked with. contao-ai-core-bundle v1.9.2 lets `record list` read tables without `tl_` and stops `undo restore` from deleting an entry it could not restore.

### Fixed

- **`health --json` works.** The guide and README wrote it that way since v1.1.0, and only
  `--json health` worked: `health` was the one documented command without the option of its
  own.

### Documentation

- The guide says what `record list`/`record schema` can read of an extension's own tables,
  that the Catalog Manager builds its DCA only in a web request, and that
  `alnv/catalog-manager` v2.0.26 breaks `contao migrate` on Doctrine DBAL 4 once a catalog
  has fields.

## v1.11.0 - 2026-10-15

Works with every contao-ai-core-bundle v1.10.1 worked with. contao-ai-core-bundle v1.9.1 adds `page_count` to a page clone and fixes `references` of cloned modules; the guide describes both.

### Changed

- **`backup list --json` answers `{status, count, backups: [{name, createdAt, size}]}`**,
  newest first, from Contao's own `--format=json`. Up to v1.10.1 it carried Contao's text
  table in `output`, so a caller parsed columns to find a name for `backup restore`.
  Without `--json` the list is one line per backup. A list that cannot be read is an error
  (exit 1).

### Added

- **The second-language sequence in the guide, completed:** the clone table
  names news archives, calendars and FAQ categories (entries unpublished, no
  `references`); `references` is a hint, the survey is the list; the survey covers form
  fields, feed readers, `rootPageDependentModules`, content text beyond `text` and
  insert tags in structured fields; cloned aliases under folder URLs carry the path;
  `count` of a page clone is the number of articles, `page_count` the pages (core-bundle
  v1.9.1); `root_page_dependent_modules` as the way to keep one layout for both
  languages; articles on unpublished pages cannot be linked, harmlessly; the language
  switcher comes unstyled and takes the classes of the theme's meta navigation; copies
  left on the server are removed.
- **"Installing an extension this CLI does not manage":** the Composer dry run's
  "composer.json has been updated" leaves nothing behind; `contao migrate --dry-run` shows
  what is pending now, and a migration that becomes due only through the schema update
  runs in the real call without having been listed.

### Fixed

- **`language link --help` said `languageRoot` is "for a fallback root" without saying what
  for**. It is right — changelanguage keeps
  `languageRoot` on fallback roots only, linking the main-language roots of different
  domains — and now says so, and that a root of another language needs no link.

## v1.10.1 - 2026-10-15

Guide only; no command changed. Works with every contao-ai-core-bundle v1.10.0 worked with.

### Added

- **The guide gives the whole sequence for adding a second language** ("Adding a second
  language — the whole sequence"): what to ask the operator first — the main language
  (`fallback`) and whether to stay in the same theme or copy it, proposing the same theme —
  then the survey of every reference to a fixed ID, the steps in order, and the places where
  the first language survives without anything failing: insert tags such as `link_url`,
  element references, the `jumpTo` of cloned archives, calendars and FAQ categories (which
  carry no `references`), the layout every cloned page keeps, file metadata that falls back
  to the main language unseen, default mail texts, the direction of `language link` when the
  new language becomes the main one, and the checks at the end.

### Fixed

- **"Installing an extension this CLI does not manage" left out `contao migrate`.** An
  extension that adds columns (changelanguage does) needs the migration before anything
  writes to them; the section only named `schema sync`.

## v1.10.0 - 2026-10-15

Needs contao-ai-core-bundle v1.9.0 for the theme clone, theme export/import, example websites and `listing data` through the server (an older core-bundle keeps `listing data` on its SQL path); contao-ai-backend-bundle v0.19.0 for `bridge clone` of forms, channels, modules and layouts and `--with-recipients`.

### Added

- **`record clone --source-table tl_theme`** clones a theme with its modules, layouts, image
  sizes and theme elements; the copies point at each other (core-bundle v1.9.0). Contao's
  back end offers no theme copy at all (only export and import); the answer says so in
  `note`. See the guide.
- **`theme export <id>` and `theme import <file.cto>`** (core-bundle v1.9.0): Contao's own
  theme manager on the server, the file moved by scp and removed from `system/tmp`
  afterwards. The import previews first (files it would overwrite, missing fields, layout
  slots that stay empty because a `.cto` holds no theme elements) and imports only after
  a yes at a terminal or with `--yes`.
- **`example-website import <file> --mode full|data|data_no_truncate`** (core-bundle v1.9.0):
  Contao's example websites, after a preview and a yes, with a database backup first. With
  existing administrators and users in the file, `--admins both|existing` decides who
  stays. `nextSteps` names migrate, file sync and cache clear as the mode needs them.
- **`listing data` goes through `contao:listing:data`** (core-bundle v1.9.0): the module's
  own query run server-side, JSON instead of an ASCII table, sensitive fields masked, with
  the module's sort and `--limit`/`--offset`. With that, no read command parses
  doctrine:query:sql's table on a current core-bundle any more.

- **`bridge clone` clones forms, newsletter channels, modules and layouts** when the back end
  runs contao-ai-backend-bundle v0.19.0, and takes `--with-recipients` for a channel. A
  backend before v0.19.0 drops that flag; the answer then carries a `warning` that the clone
  has no recipients.

### Changed

- **`--with-recipients` asks first** (`record clone` and `bridge clone`). The recipients
  consented to the source channel, not to the copy. At a terminal a person answers; without
  one (an agent, CI) the command stops with "Nothing was cloned" unless `--yes` comes along,
  which an agent passes only after asking the operator. Refused up front for any table but
  `tl_newsletter_channel`. Over the bridge the token counts as the user's consent: the
  question the CLI or the agent asks is the only one there is.
- **`backup restore` says what it leaves untouched.** Contao keeps the search index, the
  system log and the crawl queue out of every backup, so after a restore they still hold
  the overwritten state. The answer lists them in `untouched` and suggests
  `contao automator purgeSearchTables` in `nextSteps` (not run).
- The option lists `schema` resolves for a core-bundle without `contao:dca:options` come
  through `contao:record:list` (JSON), no longer through `doctrine:query:sql` and its ASCII
  table.

### Fixed

- **`backup restore` reports the real `size` and `createdAt`** of the backup, from
  `backup list`; Contao's own answer says `"size":0` after a restore.

## v1.9.1 - 2026-10-14

Works with every contao-ai-core-bundle it worked with before. contao-ai-core-bundle v1.8.1 masks passwords, two-factor secrets and API keys in every read command; nothing to change on this side.

### Fixed

- **A server command that reads STDIN waited for the 60-second timeout on Windows.** The
  CLI starts Windows' own `ssh.exe` and gave it `stdin=DEVNULL`; that ssh never passes the
  end of NUL on to the server. Measured on 2026-10-14: `stream_get_contents(STDIN)` hung
  with DEVNULL and answered `""` in 0.6 s with an empty input. It affected every
  command, not only `ext run`. An empty input closed at once keeps ssh off the caller's stdin
  as before. `ext run --help` and the guide now say that nothing is passed on STDIN and
  that secrets go over SSH by a person, never through contao-ai.

### Added

- **An unknown option gets the version hint an unknown command gets.** Against an older
  core-bundle, `record clone --with-recipients` answered only *The "--with-recipients"
  option does not exist.*; lines this CLI builds now name the installed and the newest
  core-bundle there too. `ext run` does not: the line is the caller's, and the option
  often belongs to an extension.

## v1.9.0 - 2026-10-14

Cloning forms, newsletter channels, modules and layouts, and `--with-recipients`, needs
contao-ai-core-bundle v1.8.0. Everything else works with every core-bundle it worked with
before.

### Added

- **`record clone` for forms, newsletter channels, modules and layouts** (needs
  contao-ai-core-bundle v1.8.0). The table list in `--help` names them; the guide has a
  table of what comes along and what is reset, and how to point the references at the new
  language afterwards.
- **`record clone --with-recipients`** copies the recipients of a newsletter channel.
  Off by default, and the guide says to ask the operator first: recipients consented to
  the source channel, not to its copy.

### Known

- Against a core-bundle older than v1.8.0, `--with-recipients` fails with Symfony's
  *The "--with-recipients" option does not exist*, and a new table answers *Kein Cloner
  für Tabelle …* — the same sentence as a missing optional bundle. `health` shows the
  installed version.

## v1.8.2 - 2026-10-14

Works with every contao-ai-core-bundle it worked with before.

### Fixed

- **`ext run` split values with spaces or line breaks into several arguments.** The
  tokens were joined with a bare space, and the server reads the line with Symfony's
  `StringInput`, which splits on whitespace outside quotes: `--set "title=Zwei Wörter"`
  or a list value with a line break answered *Too many arguments*, and nothing was
  written. Each token with whitespace, a quote or a
  backslash is now quoted the way `StringInput` reads it back; backslashes and quotes are
  escaped, because the server runs quoted content through `stripcslashes()`. A test
  reads the line back through the real `StringInput`. Secrets in such tokens are still
  blanked in the log.

## v1.8.1 - 2026-10-14

Documents core-bundle v1.7.4; nothing changes in the commands.

### Changed

- **The guide asks for the main language before a root is cloned.** "Page URLs, second
  languages, cloning" showed one way only, the clone as the second language with
  `"fallback":""`, and an agent read it as the rule. Which language is the main one is the
  operator's decision; the guide now shows both ways, and why the choice matters (the
  translation links point to the main language's tree). Cloned pages come out unpublished
  from core-bundle v1.7.4 on, as the guide had long said; before, they were as published
  as their source. `record clone --help` says the same.
- **Giving an existing root a prefix checks every page below it**, and a numeric alias such
  as the Contao demo's `401`/`404` refuses it. The guide says so, and to look at the aliases
  of the tree first.

## v1.8.0 - 2026-10-13

Works with every contao-ai-core-bundle it worked with before; backend-bundle v0.16.3 shows
the same step under the generated token.

### Added

- **`health --json` has `nextSteps`**, the same list `connect` answers with. A
  `backup create` leads it only when a `bundle …` step follows.
- **`bundle install|update backend` names the bridge as an optional next step** while the
  session has none.

### Changed

- **The bridge step says that it is optional and what for.** Generating the token in the
  back end looked like the whole setup, and `bridge: not_configured` then read like a fault.
  The step and the `health` text now say: only `bridge clone` /
  `bridge rewrite` from the terminal need it, the back-end chat and every other command work
  without it; the token goes on stdin (`--token-stdin --test`), not into the command line.

## v1.7.0 - 2026-10-13

Works with every contao-ai-core-bundle it worked with before; `ext run --operator` reaches
the command from core-bundle v1.7.1 on.

### Changed

- **`bundle install|update` runs `contao:migrate` after Composer.** `bundle install
  backend` answered ok while the bundle's columns in `tl_user` were still missing. The
  answer has a new `migrate` field: migrations and schema changes executed, and the dump
  Contao makes before it migrates (`backup`). Without interaction Contao leaves out
  `DROP` statements. A failed migration — Contao's error with exit 1, a schema change that
  still fails after Contao's retries, or a migration reported as unsuccessful with exit 0 —
  is an error with `installed` still set, with Contao's reason, and names
  `contao-ai-cli contao migrate` for after the fix; Contao's warnings come along as
  `warnings`. `contao migrate` now waits up to 600 s instead of 60, for the dump.

### Fixed

- **`backup restore` restored the newest backup on Contao 5.7 and 6.0, whatever name it
  was given**, and reported the name asked for. Contao reads the name only when the
  command runs interactively, and the CLI always passed `--no-interaction`; 5.3 was not
  affected. The symptom: a `.sql` played back the newest backup.
  Now without `--no-interaction` (with a name given Contao asks nothing), the name is
  checked against `backup list` first — a miss restores nothing and exits 1 with the
  available names — and the backup Contao reports as restored is compared with the one
  asked for; a mismatch is an error saying which backup the database now holds.
- **The Git Bash hint of `connect` for any folder.** It knew `var/`, `home/`, `web/` and a
  few more, and only with a slash behind them: `--root /web`, `/html`, `/htdocs` or a
  host's `public_html` failed without it. Now recognised by the Git directory in front —
  the usual install locations and the Git installation on this machine.
- **`ext run --operator` says what it does:** written to the log entry and, since
  core-bundle v1.7.1, handed on to a command with an `--operator` option of its own (the
  help said "for the log entry").

## v1.6.0 - 2026-10-12

Works with every contao-ai-core-bundle it worked with before; the `selectors` hint is
core-bundle v1.7.0's, the CLI names in refusals pay off from v1.6.1.

### Added

- **A refusal names the CLI command to look the value up**, not the core's console
  command. core-bundle names `contao:dca:options tl_content type` and
  `contao:dca:palette …`; the error now reads `contao-ai-cli schema sync tl_content`, then
  `contao-ai-cli schema resolve tl_content type`, and `contao-ai-cli schema palette …`.

### Changed

- **`schema palette` without `--set`.** It refused before; a table without a type
  selector has one palette, and `--set type=default` was the workaround.
  Now it asks the server. Where the table picks its palette by a field that has no value
  yet (`tl_content`: `type`), the answer adds a `hint` naming it and how to get its values.
- **`schema sync` says what its `mandatory_fields` are:** `eval.mandatory` as the DCA
  declares it, palette or not (`tl_consho_shop.currency` is listed though no palette shows
  it). A new `mandatory_note` says so and points to `schema palette`; the list itself is
  unchanged, callers read it.

## v1.5.1 - 2026-10-12

Works with every contao-ai-core-bundle it worked with before.

### Fixed

- **No `[y/N]` without a terminal.** A record delete without `--yes` proceeds when nobody
  can answer — documented since v0.29.0, because the record stays in `tl_undo`. But called
  from PowerShell or Git Bash with stdin on the null device, `isatty()` took that for a
  terminal: the question stood on screen and the delete went ahead, which read like an
  ignored "no". Now a console is required for a question
  (the check the bridge token prompt already used); without one there is only a note on
  stderr, `… no terminal to ask, proceeding as documented; pass --yes to say so`. The
  questions that default to no without a terminal (`newsletter subscriber-create`) use the
  same check.
- **`page create` says that the page has an article already.** A regular page comes with
  its first article; the guide's example went on with `article create` for the same page,
  which leaves two. The example and the command's help now say to put content into the
  first one.

## v1.5.0 - 2026-10-12

Works with every contao-ai-core-bundle it worked with before; the new part needs
core-bundle v1.6.0.

### Added

- **An error shows what the DCA callbacks told the editor.** core-bundle v1.6.0 answers
  Contao's messages (`Message::addError()` …) as `messages`. A success prints its whole
  JSON, so they appear there; an error printed only `message`, and a refusing callback's
  reason was lost. Now one line each under the error: `Contao error: …`.

## v1.4.1 - 2026-10-11

Works with every contao-ai-core-bundle it worked with before.

### Fixed

- **`ext run` says so when a command declares that it leaves no trail.** An
  `#[AiContract]` with `trace: []` printed no `trail` line — exactly like a command that
  said nothing about its trail, although the core bundle asks for `trace: []` so a caller
  can tell the two apart. The warning now reads `trail  none — the command declares it
  leaves no trail`.

## v1.4.0 - 2026-10-11

Works with every contao-ai-core-bundle it worked with before; the new `language` group
needs core-bundle **v1.4.0** and terminal42/contao-changelanguage on the server.

### Added

- **`language link` and `language check` — translation links of
  terminal42/contao-changelanguage.** `link --table --id --main` links a page, article,
  news item, event or FAQ, or an archive, to its counterpart in the main language;
  `--main 0` removes the link. `check [--root]` reports, read-only, unlinked, invalid and
  duplicate links per root of another language. Needs core-bundle v1.4.0 and the package
  on the server.

### Documentation

- **What core-bundle v1.4.0 changes for every write** (`AGENTS.md`): the DCA callbacks run
  as in the back end (a new page gets its first article, a refusing callback rolls the
  write back), the hidden user `contao-ai` that makes this possible, versions written by
  Contao for every table that keeps them, and a `version restore` that no longer moves a
  record back.

## v1.3.1 - 2026-10-10

### Documentation

- **`ext --help` and `AGENTS.md` said `ext run` starts commands under `contao:` only.** A
  command outside it is reachable when it declares an `#[AiContract]`, as the next
  paragraph of both already said. The first sentence now says so too.

## v1.3.0 - 2026-10-10

### Fixed

- **`bundle update` brings the bundle's own dependencies along.** Composer was allowed to
  change only the bundle itself, so a release that raises one of its dependencies resolved to
  the version already installed: backend v0.11.0 needs `symfony/ai ^0.14`, and on a lock
  holding 0.13 `bundle update backend` stayed on v0.10.0 (it said so, but the update had to be
  done by hand). `install` and `update` now run `composer require` with
  `--update-with-dependencies --minimal-changes`. Contao itself, a root requirement, stays
  where it is. Measured on a copy of that lock: exactly the backend bundle and the nine
  `symfony/ai` packages move; without `--minimal-changes` seven more would have. A Composer
  older than 2.7 gets the run repeated without `--minimal-changes`.

### Added

- **`dependenciesChanged`** in the answer of `bundle install|update`: every other package that
  moved, with its old and new version. `{}` means nothing else moved, `null` that the installed
  packages could not be read.
- **A crash inside a core command gets an error report**, like a bridge answering 500.
  core-bundle v1.3.0 marks such an answer with `"exception"`; the CLI writes the report
  (row `ausnahme.server`) and passes the field on under `--json`. A refusal stays a plain
  error line. With an older core nothing changes.

## v1.2.0 - 2026-10-09

The move commands need contao-ai-core-bundle **v1.2.0**; everything else works with v1.0.0
and later, as before. On an older bundle `page move` answers that the server command is
missing and names the version that has it.

### Added

- **`page move`, `article move`, `content move`** — the back end's cut and paste.
  `--to <parent>` puts the record behind the parent's last child, `--after <sibling>`
  directly behind the sibling, at the same level. `content move --to` takes `--ptable` for
  another parent table (a news entry, an element group). People say "put it below X" or
  "after X"; until now that was `update --set pid=…`, which nobody looking for "move" found
  and which could only put the record at the end. The server runs every rule of an update:
  a page cannot go below itself, a website root stays at the top level, nothing else goes
  there. Prompted by Contao's 6.1 API gaining the same operation
  ([contao/contao#10400](https://github.com/contao/contao/pull/10400)).

### Changed

- **`page create` without `--pid` is refused unless `--type root`** — from core-bundle
  v1.2.0, which keeps the page tree to Contao's rules. The default stays `0`; the help text
  and `AGENTS.md` say what it is for.

## v1.1.1 - 2026-10-03

Needs no newer contao-ai-core-bundle.

### Fixed

- **A refused Composer run showed the wrong reason** ([#63](https://github.com/webwerkwien/contao-ai-cli/issues/63)).
  `bundle install` and `bundle update` kept the last 1500 characters of Composer's output,
  on the assumption that tools put the verdict last. Composer's reasons sit inside its
  `Problem N` block, one line per constraint, and the block grows with every release of the
  package. On a Contao 5.3 installation the output was 2879 characters; the two reasons
  that mattered (`symfony/clock` and `contao/core-bundle` held by the lock file) were cut
  off, and what stayed — lines about long-gone releases — named the core constraint as the
  problem. A Composer problem report is now kept whole, minus progress lines and the
  `-> satisfiable by` lines that say a part is fine; only past 4000 characters is the
  middle cut, between lines, keeping the first reasons and the verdict. Other failures keep
  their end, as before.

### Changed

- **A failed `bundle install|update` reports Composer's whole output in a new `stderr`
  key**, cleaned of PHP's start-up warnings but not cut. `message` keeps the excerpt. The
  error class behind it (`ContaoBackendError`) carries the same text as `.stderr`.

## v1.1.0 - 2026-09-24

Five fixes ([#55](https://github.com/webwerkwien/contao-ai-cli/issues/55)–[#59](https://github.com/webwerkwien/contao-ai-cli/issues/59)),
plus two defects in released versions
([#60](https://github.com/webwerkwien/contao-ai-cli/issues/60), [#61](https://github.com/webwerkwien/contao-ai-cli/issues/61)).
`schema palette` needs contao-ai-core-bundle **v0.16.0** or newer on the target site;
everything else works against any version.

### Added

- **`--set-file FIELD=PATH` on every command that takes `--set`**
  ([#55](https://github.com/webwerkwien/contao-ai-cli/issues/55)). The file is read as UTF-8
  and passed through unchanged — no trimming, no line-ending translation; a leading
  byte-order mark is dropped, since PowerShell writes one by default and it is an encoding
  artefact rather than content. The CLI always quoted a value correctly once it had one;
  what could not be relied on was the caller's own shell carrying quotes, `$`, backticks and
  newlines to it intact. Measured end to end: a 319-character block with all of those
  written to `tl_content.unfilteredHtml` and read back byte-identical.
  Refused with nothing written: a field given by both options, the same field twice, a
  missing file, a file that is not UTF-8.
  `--set` is no longer `required` on the update commands, since `--set-file` alone is a
  complete instruction. Passing neither is still refused, and still before the SSH
  connection is opened.
- **`schema palette TABLE --set type=…`** ([#56](https://github.com/webwerkwien/contao-ai-cli/issues/56)) —
  which fields a record of that kind actually has, and which are mandatory. Not a new
  capability: the same answer was `schema mandatory --set …` from core-bundle v0.16.0 on,
  and that spelling still works. It was not findable, and the cost was real — Contao has two
  HTML content elements, type `html` stores its markup in `html` and type `unfiltered_html`
  in `unfilteredHtml`, so `record list --fields=html` answers an empty value for the latter
  with nothing to distinguish "empty" from "wrong field".
- **`health --json` has a `composer` key** ([#58](https://github.com/webwerkwien/contao-ai-cli/issues/58)):
  `via`, `command`, `managerPhar`, `managerBundle` and, where the signals need explaining,
  `note`. `via: null` means the server could not be looked at, never "there is no Composer".
  The command string comes from the same function `bundle install` runs, so the documented
  command and the executed one cannot drift apart.
  **`via: "composer"` has two causes and only `note` tells them apart**
  ([#59](https://github.com/webwerkwien/contao-ai-cli/issues/59)): a Managed Edition with no
  manager installed, where plain Composer is correct — or a manager phar whose config
  directory is missing, where plain Composer writes past the manager. `bundle install` is
  caught a step later by its allow-plugins check; this advice had nothing behind it, and the
  text said "no Contao Manager found" in both cases. Detection is unchanged on purpose: it
  has to keep agreeing with what `bundle install` would run. Measured read-only across all
  five reachable installations — three full ones detected correctly, the two console-only
  Contao 5.3 and 6.0 testbeds are Managed Editions without the tool, and the dangerous
  combination occurs on none of them.

- **A command line too long for Windows is refused before it is started**
  ([#61](https://github.com/webwerkwien/contao-ai-cli/issues/61)). CreateProcessW
  takes 32767 characters for the whole line; above 32000 the CLI answers *"too long for
  Windows … Nothing was sent to the server"* instead of letting the `OSError` reach the
  top-level handler, which would file it as a defect. No such limit applies on Linux or
  macOS. The first version of the `--set-file` guard
  measured one value at a time with `shlex.quote`, and three ordinary cases walked past it
  and failed to start — 30000 characters of markup with 1600 quotation marks (`subprocess`
  escapes each one), the same with backslash-escaped quotes, and two `--set-file` values of
  20000 that each fit on their own.

### Changed

- **`file meta` and `user update` collect `--set-file` instead of dropping it.** Both parsed
  `--set` by hand and never called `parse_set_fields()`, which is the only place the
  `--set-file` values are picked up — so they accepted the option, wrote nothing and
  answered `status: ok`. `user update` also stopped
  silently discarding a malformed `--set`
  ([#60](https://github.com/webwerkwien/contao-ai-cli/issues/60), a defect in every version
  up to v1.0.2): `--set disable 1` used to report a successful update that changed nothing,
  and is now refused.
- **`bundle install <foreign package>` points somewhere instead of just refusing**
  ([#57](https://github.com/webwerkwien/contao-ai-cli/issues/57)). It answered Click's
  generic `invalid choice`; it now names the Contao Manager passthrough, the dry run, the
  `health --json` key that gives the exact command, and the `schema sync` that is due
  afterwards. The full package name of one of our own bundles now resolves too.
- **The guide says where the boundary runs.** New section *"Installing an extension this CLI
  does not manage"* in `AGENTS.md` and `README.md`. Nothing the project shipped answered
  "the user wants extension X installed": the passthrough appeared only as the internals of
  `bundle install core|backend`, while *"None of it happens if you go around this CLI"* told
  an agent not to leave — so the absence of a route read as "it must somehow go through
  here".

## v1.0.2 - 2026-09-23

Guide only. No command, option or answer changes.

### Changed

- **The agent guide says that member and user fields of other bundles work** — with
  core-bundle v1.1.0, `member update`, `member create` and `user update` refuse only
  credentials, two-factor state and, for users, `admin`, `pwChange` and `amg`; `member
  create` additionally refuses `username`, which belongs to `--username`. Everything else is
  checked against the table's real columns, so `--set consho_vatId=…` on `tl_member` goes
  through.
  **With core-bundle 1.0.0 or older the same call answers *"Field(s) not allowed"***, because
  those versions carried a hand-maintained allow list of Contao's own fields
  ([core-bundle #71](https://github.com/webwerkwien/contao-ai-core-bundle/issues/71)).
  The guide is shipped with the package and read by `contao-ai-cli guide`, so it only
  reaches an agent through a release.
- **The guide warns about `--set id=…`.** Up to core-bundle v1.0.0 it renumbered the record
  on every table — the row moved, the answer still reported the old id, the version history
  stayed behind, and on `tl_user` it moved page ownership between accounts. Refused from
  core-bundle v1.1.0; on older installations an agent must not pass it
  ([core-bundle #72](https://github.com/webwerkwien/contao-ai-core-bundle/issues/72)).

## v1.0.1 - 2026-09-19

### Fixed

- **A failed `bundle install/update` hid Composer's reason.** The error showed the first 500
  characters of stderr. On a server whose PHP prints a start-up warning (`imagick.so`),
  that warning took nearly all of them, and Composer's explanation — at the end, as always —
  was cut off. Measured on the Contao 6.0 testbed: core 1.0 next to backend-bundle v0.9.1
  failed with only "./composer.json has been updated" as the reason. Now the end of stderr
  is kept (1500 characters) and PHP's start-up warnings are left out, so the message names
  the conflict ("backend-bundle v0.9.1 requires core-bundle >=0.6.0 <1.0"). This applies to
  every failing shell command on the server (Composer, `mkdir`, `rm`, …) and to a console
  command that fails without a JSON answer (e.g. the database is down). When nothing but
  start-up noise is left, the message says "No output from the server." instead of ending
  empty; a fatal start-up error is kept, since it is a reason.

## v1.0.0 - 2026-09-19

**The first stable release**, together with contao-ai-core-bundle v1.0.0. From here on
command names, options, the JSON answers and the session file format follow Semantic
Versioning: within 1.x they are only extended, never changed or removed. The commands are
those of v0.30.0; contao-ai-backend-bundle stays 0.x (v0.9.2 allows core 1.x).

### Changed

- **`bundle install/update core` writes `^1.0`, backend `>=0.1 <2.0`.** Until v0.30.0 the
  ranges were `>=0.2 <1.0` and `>=0.1 <1.0`, which never reach 1.0. A site keeps its old
  constraint until its next `bundle update core`. Where the backend bundle is installed, run
  `bundle update backend` first: up to its v0.9.1 it requires core `<1.0`, and Composer
  refuses core 1.0 next to it.
- **README:** the pre-1.0 note gives way to the stability promise; the manual install line
  for the backend bundle is `>=0.1 <2.0`, with `bundle install backend` named first.

## v0.30.0 - 2026-09-19

Needs core-bundle v0.28.0 for the new event options and for the fixes below that live on
the server; everything else works with every core-bundle version. From a test of the core
modules (FAQ, news, events, newsletter, forms, comments, listing) on Contao 5.7.13.
A minor release because three answers change shape.

### Added

- **`event create --start-time/--end-time`, and `event update --start-date/--end-date/
  --start-time/--end-time`.** A time of day could only be set as a raw timestamp before, and
  `--set startTime=17:30` ended in a database error. The server derives the stored times
  from these as the back end does (core-bundle v0.28.0). `event update` no longer needs a
  `--set` when a date option is given.
- **`--pid` on the list filters** — `news list`, `event list`, `faq list`, `newsletter list`
  and `newsletter subscribers` take it next to `--archive`/`--calendar`/`--category`/
  `--channel`, since every create names the same thing `--pid`.

### Changed

- **`form list` and `form fields` answer like every other listing**: `{status, table,
  count, total, results}`, typed values, `--limit`/`--offset`; they go through
  `record:list` and so need the core bundle. Until v0.29.0 they parsed an ASCII table and
  returned a bare list of strings.
- **`listing data` answers `{status, module, table, count, results}`**, and a missing or
  unconfigured module is an error (exit 1, JSON error object under `--json`). Until v0.29.0
  a bare list, and an error was `{"error": …}` with exit 0.

### Fixed

- **`event create --help` promised "default: start date" for `--end-date`.** The server
  used the day of the call, so every event created without it ended that day and was
  missing from "upcoming events" (fixed in core-bundle v0.28.0; the help now says what
  happens).
- **The REPL split a line at every space, quotes ignored.** `page create --title "Über
  uns"` arrived as `--title '"Über'` plus a stray `uns"`, so no value with a space could be
  entered there. Lines are now split like a shell does (`shlex`); an unclosed quote is
  reported and the REPL goes on. Only the interactive mode was affected — on the command
  line the shell splits.
- **A declined prompt in the REPL printed a bare red cross** (the abort has no message).
  It now says "Aborted, nothing changed." as a warning; usage errors keep their text.
- **The guide now says what a created record starts with** — Contao's DCA defaults since
  core-bundle v0.28.0, with the mail texts of newsletter and registration modules in
  English.
- **The guide did not say that news, events and FAQ entries are created unpublished**, only
  pages and articles; now it does, with the date and time options, the alias in the create
  answers and the cache note after restoring a calendar or archive.

## v0.29.0 - 2026-09-18

Works with every core-bundle version; the new refusals described in core-bundle v0.27.0
(widget limits, missing parents) arrive with that release.

### Changed

- **`user delete` and `member delete` ask first**, like every other delete: a question on
  a terminal, none without one (the record stays in `tl_undo`), `--yes` skips it. Until
  v0.28.0 they were the only two of 24 record deletes without a prompt and without
  `--yes`. Scripts and agents without a terminal behave as before; passing `--yes` is
  still the clear way.

### Fixed

- **The guide said the first available session is loaded automatically.** It never was:
  without `--session` the CLI uses the session named `session` (what `connect` saves
  without `--name`). An agent failed on its first command. Deliberately no automatic
  choice: with several live sites in the list, the one a command writes to has to be
  named.
- **The guide showed no `member update` or `member delete`.** Both take the username as a
  positional argument, unlike `create` and `password`; now with examples.
- **Where a top-level page goes** is now cross-referenced at `page create`: the root of
  its domain, and a root with an empty `dns` answers every domain.

## v0.28.0 - 2026-09-18

Works with every core-bundle version. A minor release because what a caller sees on
failure changes.

### Changed

- **Errors under `--json` are JSON.** One object on stdout,
  `{"status": "error", "code": N, "message": "..."}`, nothing on stderr; `code` is the
  exit code (`1` failed, `2` usage error). The guide promised `{"error": "..."}` for a
  long time, but Click printed `Error: ...` as plain text before `--json` had a say.
  `--json` counts before or after the command. Without it nothing changes. A failure
  to load the session file now also goes this way instead of an own `[ERROR] ...` line.
  An unknown command containing a character outside cp1252 no longer ends in a
  traceback on Windows (the output encoding was set too late).

### Fixed

- **`content list --article N` listed elements that are not in article N.** It filtered
  on `pid` alone, and nested elements (`ptable=tl_content`) share the id space with
  articles: for an article it listed the children of the content element with the same
  id. It now also filters on `ptable=tl_article`.
- **The guide's PowerShell advice failed on values with spaces.** `\"` works only when
  the argument has a space outside double quotes; in JSON every space is inside a
  string, so PowerShell 5.1 passes it unwrapped and it is cut apart. The guide now
  gives the stop-parsing form `--%`, measured for table, list and link text.

### Added

- **`article publish <id> [--unpublish]`**, next to `page publish`. The same as
  `article update <id> --set published=1|0`, which still works.
- **Value formats for list and table elements in the guide:** `listitems`, `listtype`,
  `tableitems`, `thead`/`tfoot`/`tleft`, with examples. `schema` shows the field names,
  not their shape; a caller had to guess nested JSON and `thead=1`.

## v0.27.0 - 2026-09-18

Works with every core-bundle version; `member create`, `member password` and the JSON
refusal described below need core-bundle v0.26.0.

### Fixed

- **`member create` never worked.** It called `contao:member:create`, which the
  core-bundle never had, and passed the password as `--password=` on the command line.
  Now it sends the password on stdin to the command core-bundle v0.26.0 adds, takes
  `--password-stdin` like `user create`, and further fields with `--set`.
- **`member update` took `--field`, every other update command `--set`.** `--set` now
  works too; `--field` stays.
- **The guide said articles are published with `page publish`.** There is no
  `article publish`; an article is published with `article update <id> --set published=1`.

### Added

- **`member password`** — sets a front end member's password (core-bundle v0.26.0),
  `--password-stdin` or `--password`. `member update` refuses the field, and Contao has
  no console command for it, so there was no way to reset a member's password.
- **Windows PowerShell 5.1 drops double quotes inside arguments** to native programs —
  now in the guide, with what arrives (measured): a JSON list loses its quotes, and HTML
  attributes lose theirs *without any error*, because unquoted attributes are valid HTML.
  Escaping as `\"` or PowerShell 7.3+ passes them through. core-bundle v0.26.0 refuses the
  broken JSON; before, a list field stored `['[Eins', 'Zwei', 'Drei]']` with `ok`.
- **An empty `dns` on a root means "any domain"** — now in the guide. An agent could not
  find the root of a given domain, because the only root had none.
- **`connect` names Git Bash when it rewrote `--root`.** MSYS turns `/var/www/…` into
  `C:/Program Files/Git/var/www/…`; the server said "No such file or directory" and
  nothing more. The failure message now points to `MSYS_NO_PATHCONV=1` when the root
  carries the Git prefix; a real Windows root is left alone.

## v0.26.0 - 2026-09-18

Works with every core-bundle version; nothing on the server changes.

### Added

- **`contao-ai-cli guide`** prints the agent guide of the installed version (`--path`
  prints only where it is, `--json` gives `{version, path, text}`). Until now the guide
  lived only in the repository: an agent in a Contao project with a pipx install saw
  nothing but the short `SKILL.md`. The build now copies `AGENTS.md` into the package,
  and `SKILL.md` points to the command. Purely local, so no update check runs after it.

### Changed

- **The agent guide is `AGENTS.md`, not `CLAUDE.md`.** It was addressed to Claude only
  by name; the text was always tool-neutral. `AGENTS.md` is the file other coding agents
  (Codex, Cursor, Copilot, Gemini CLI when configured) look for. `CLAUDE.md` stays and
  only imports it (`@AGENTS.md`), so there is one text, not two drifting copies.
- **`AGENTS.md`: shared content does not need `cache clear`.** A page that includes an
  element through an `alias` element carries the source element's cache tag, so updating
  the source invalidates every including page, on every root and domain.
  On a large site a needless `cache clear` empties the whole HTTP cache.
  `SKILL.md` no longer shows `cache clear` as the first example without saying when it
  is needed.
- **The test suite is no longer installed.** 48 of 148 files in the wheel were tests
  (`contao_ai_cli/tests/`); they stay in the repository.
- `SKILL.md` said `connect` asks for confirmation and creates a backup; it has done
  neither since v0.21.0. It now says what `connect` does: test the connection, save the
  session on success.

## v0.25.0 - 2026-09-17

Requires **contao-ai-core-bundle v0.24.0** for `content-<id>` in `layout module-add`.

### Added

- **`layout module-add` / `module-remove --module content-<id>`** — a theme's content
  element in a layout column (Contao 5.7). Anything that is neither a module ID nor
  `content-<id>` is refused before the server is contacted.

### Fixed

- **`file write` and `template write` changed line endings on Windows.** The content went
  through a temp file in text mode, so LF arrived as CRLF; and `@file` was read in text mode,
  which turned a file's own CRLF into LF. Both now pass the bytes unchanged.

## v0.24.0 - 2026-09-17

Requires **contao-ai-core-bundle v0.23.0** for `file move`.

### Added

- **`file move --path <file|folder> --to <folder>`** — move into another folder as cut and
  paste in the back end, keeping the UUIDs, so image elements and file pickers keep working.
  The answer lists `pathUsages`, texts that name the old path.

## v0.23.1 - 2026-09-17

### Fixed

- **`self-update` on Windows reported a working update as failed — now with the cause.**
  Measured with an instrumented build: the reinstall moves the running
  `contao-ai-cli.exe` into pipx's trash, the running process keeps it locked, and every
  later pipx call fails emptying that trash (`PermissionError: [WinError 5]`). So
  `pipx list --json` answered nothing for as long as `self-update` ran; the retry added in
  v0.23.0 could never help and is gone. The update is now read back from the launcher
  pipx has just written (`contao-ai-cli --version`, a new process). Verified end to end:
  0.22.9 → 0.23.0 answered `changed: true`.

## v0.23.0 - 2026-09-17

Pairs with **contao-ai-core-bundle v0.22.0**: cloned content keeps its visibility, only
root pages store a language, and `folder publish` logs every line with the operator.

### Added

- **`content update --text`**, the shortcut `content create` already had. `--set text=`
  given as well wins, as on create. Live, translating four elements failed with *"No such
  option '--text'"*.

### Fixed

- **`self-update` reported a working update as failed.** Right after the reinstall pipx
  reported no version, and a moment later the new one (0.22.0 → 0.22.1). The
  read-back now asks up to three times before it calls the update ineffective.
- `page create --language` says it applies to root pages; `CLAUDE.md` no longer claims
  every created record is unpublished — content elements are created visible.
- The bundled skill (`skills/SKILL.md`) showed `page read --id 1` and `content update --id 12`;
  neither command has `--id`, the ID is an argument.

## v0.22.1 - 2026-09-17

Pairs with **contao-ai-core-bundle v0.21.1**, which accepts `--set useSSL=1`.

### Fixed

- **`schema show` listed the labels of an `eval.isAssociative` list as its values.**
  `tl_page.useSSL` came back as `["http://", "https://"]`, none of which can be set; it now
  answers `{"0": "http://", "1": "https://"}`, the same value-to-label shape as a resolved
  callback.
- **Integer option keys that are not 0..n-1 were read as positions.** `array(6 => 'Hero')`
  came back as `["Hero"]`; it now answers `{"6": "Hero"}`.

## v0.22.0 - 2026-09-17

Requires **contao-ai-core-bundle v0.21.0** for `template delete` and a logged `cache clear`.

### Added

- **`template delete --path templates/… [--yes]`** — delete a Twig template as Contao's
  Template Studio does; records using a deleted variant fall back to the default template
  (`migratedUsages`). Needs `--yes` unless a person types yes, like `file delete`.

### Changed

- **`cache clear` is logged in `tl_log`** ("Purged the internal cache") through
  `contao:cache:clear`. The answer gains `logged`; against an older core bundle the plain
  `cache:clear` runs as before and answers `logged: false` (#43). A failing clear now
  reports the core bundle's message instead of the first 500 characters of its answer.

## v0.21.2 - 2026-09-17

### Fixed

- **`bundle update core` overwrote the constraint in `composer.json`** with `^<latest>` —
  `>=0.2 <1.0` became `^0.20.0`, so the next minor was out of reach for the
  Contao Manager and `composer update` again. `bundle install core` had the same effect
  through Composer's own `^0.x`. Both commands now write the range each bundle's README
  recommends — core `>=0.2 <1.0`, backend `>=0.1 <1.0` — and name it in the answer
  (`constraint`). A differing constraint, even a stricter one, is replaced.
- **An update held back below the newest version claimed "Nothing else was changed"** —
  Composer exits 0 with an older version when e.g. the PHP version rules the newest out, and
  has rewritten `composer.json` and the lock by then. The error now names both versions and
  says what was rewritten.

## v0.21.1 - 2026-09-17

Documents what contao-ai-core-bundle **v0.20.0** adds to the answers.

### Fixed

- `layout create --help` still said to fill in modules "in the back end or via --set";
  it now names `layout module-add` (available since core-bundle v0.16.0).

### Documentation

- `CLAUDE.md`: `routeConflicts` in the answer of `page create`/`page update` (a hint, not a
  refusal — as in Contao's back end), and `templateCacheRefreshed`/`cacheWarning` from
  `template write`.

## v0.21.0 - 2026-09-17

Agent-driven onboarding. Core and backend bundles: no change.

### Changed

- **`connect` no longer prompts.** It tests the connection first and saves the session
  only on success; on failure it exits 1 with a message and nothing is written. Every
  question the old wizard asked is now in the `--json` answer instead: `warning` (relay
  it verbatim), the same `state` block `health` reports, and an ordered `nextSteps` list
  (`backup create`, `bundle install/update core`, `self-update`, `bundle install
  backend`, `bridge configure`) for the caller to confirm one at a time. **Breaking for
  any script that answered the old prompts** — there is nothing left to answer, and
  installing or updating a bundle, or the CLI itself, has to be asked for explicitly
  through the commands below.
- **`health`'s tip now names `self-update` and `bundle update core`** instead of
  pointing back at `connect`, which no longer does either.

### Added

- **`bundle install|update core|backend [--allow-plugins]`** — installing and updating
  either contao-ai bundle, moved out of the `connect` wizard into its own command group
  so an agent can reach both at any time, not only during setup. `update` runs `composer
  require "<pkg>:^<latest>"` (the backend bundle keeps its own `>=0.1 <1.0` range) rather
  than `composer update`, because a plain `require` with no constraint caps future
  updates at the next minor and `composer update` never leaves that constraint — an
  update could otherwise never cross a 0.x minor. `update` answers `status: error` unless
  the version read back afterwards matches `latest` exactly, and also errors (rather than
  reporting "up to date") when Packagist cannot be reached at all. Both `install` and
  `update` probe the server first and answer `status: error, message: "server not
  reachable: …"` before touching Composer or `allow-plugins` if it is unreachable, instead
  of misreporting that as a missing `allow-plugins` entry. A successful answer reports
  `changed` and `installed`, and `previous`/`via` (`contao-manager` or `composer`) only when Composer
  actually ran — not for an already-installed or already-up-to-date answer. Without a
  Contao Manager, a missing `allow-plugins` entry is refused and named in
  `missingAllowPlugins`; `--allow-plugins` writes it into the project's `composer.json`
  and is meant to be asked for first.
- **`self-update`** — reinstalls contao-ai-cli at the newest tag via pipx, the second
  operation that used to live only inside the `connect` wizard. A running `repl` keeps
  the old code until it is restarted.
- **An update notice on stderr.** One line — `Updates: … - contao-ai-cli health` —
  printed on the first command of a session after a pause of more than 12 hours, and at
  least every 24 hours regardless, so continuous use (cron, monitoring) is still
  checked. stdout and every JSON answer are unaffected. Skipped for `health`,
  `self-update`, `bundle`, `connect`, `repl`, `session-list`, `session-delete` (purely
  local commands), any `--help`, and any command that itself failed — a failing command
  has nothing to say about whether the CLI or the bundles are current. Off entirely with
  `CONTAO_AI_CLI_NO_UPDATE_CHECK=1`.
- **A hidden prompt for the bridge token.** `bridge configure --url …` with neither
  `--token` nor `--token-stdin`, run on a terminal, now asks for the token with hidden
  input, so it never has to reach a chat at all. `--token-stdin` still exists for an
  agent piping a token the user pasted; `--token` still works and stays documented as
  visible in the process list.
- **`health --json` gains a `backend` key** — the backend-bundle counterpart of `core`:
  `installed`, `latest`, `update_available`. `bridge.state` is unchanged and still
  answers what to do about the bridge itself.
- **README and CLAUDE.md: a setup guide addressed to the agent doing the installation**
  ("Set up with an agent" / "Setup and updates (v0.21.0)") — prerequisites, the SSH key
  step, `connect`, the bundle/self-update/bridge-token choices, and the update notice.

### Fixed

- **Re-`connect` dropped a configured bridge.** `save_session` truncates the file it
  writes, so up to v0.20.0 reconnecting to an existing session silently lost
  `bridge_url`/`bridge_token` — a defect of every released version. Reconnecting now keeps both; only the SSH fields are replaced.
- **`resolve_password`'s errors always named `--password-stdin`**, even for the bridge
  token, whose actual flag is `--token-stdin`. The message now names whichever flag the
  caller is actually being pointed at.

## v0.20.0 - 2026-09-16

Works with contao-ai-core-bundle v0.18.0; **v0.19.0** fixes path, symlink and usage-search
defects of `contao:file:delete`.

### Changed

- **`file delete` needs `--yes` unless a person types yes.** Silence at the prompt — no
  terminal, EOF — was a yes, as for every record delete; for files it is now a no: the answer
  is an error that names `--yes`, exit 1, nothing reaches the server. Record deletes can be
  undone from `tl_undo`, files cannot. **Callers without a terminal that relied on the old
  behaviour must pass `--yes`.**

### Fixed

- **`file delete` against a core bundle older than v0.18.0** said only *Command
  "contao:file:delete" is not defined*; the error now adds the installed and the latest
  core-bundle version, as other commands do.

## v0.19.0 - 2026-09-16

Requires **contao-ai-core-bundle v0.18.0** for `file delete`.

### Added

- **`file delete --path files/… [--force] [--yes]`** — delete a file or folder with its DBAFS
  records, as the back end does. Refused while the file is still used (image elements,
  galleries, insert tags, paths in text); the answer lists where. `--force` deletes anyway.
  There is no undo for files.
- A refused delete prints the server's whole answer, `usages` included, and exits 1. Measured
  before release: the usual error path kept only the message, so a caller learned *that* the
  file was used but not *where*.

## v0.18.1 - 2026-09-16

Works with every core-bundle version; the behaviour described in `CLAUDE.md` for new aliases,
a unit on its own and resizing with one limit needs **contao-ai-core-bundle v0.17.0**.

### Fixed

- **The six confirmation questions of `connect` still went to stdout.** v0.18.0
  said "Prompts go to stderr"; it held for `ask_yes_no()` only. `click.confirm()` now writes
  to stderr as well, and `test_prompts_on_stderr.py` fails on any click prompt that does not.

### Documentation

- `CLAUDE.md`: aliases of new records come from Contao (read them from the answer,
  `aliasWarning`), `headline_unit` alone, resizing with a single limit, and a clone sets the
  root's language in one step but not the titles of the pages below.

## v0.18.0 - 2026-09-16

Requires **contao-ai-core-bundle v0.16.0** for the new commands and options; everything
else keeps working with older versions.

### Added

- **`layout module-add --layout --module --col`** and **`layout module-remove`** — put a
  module into a layout or take it out, checked by the server. Before, the module list had
  to be PHP-serialized by hand.
- **`schema mandatory <table> --set type=root`** — the mandatory fields of that one kind of
  record, from Contao's own palette. Without `--set`, every field mandatory in some palette,
  as before.
- **`schema resolve … --set type=text`** — options that depend on the record, e.g. the
  templates of a text element.

### Changed

- **`schema resolve` asks the installation first** and uses the built-in lists only as a
  fallback for an older core-bundle. `tl_page.type` missed every page type a bundle
  registers (e.g. `consho_product`).
- **Prompts go to stderr.** `settings update --json` printed its confirmation question
  before the JSON on stdout, so a caller parsing stdout failed.
- `content list` reads the headline in both the serialized and the array form (core-bundle
  v0.16.0 answers arrays).
- `CLAUDE.md`: structured fields as arrays and JSON, layout modules, one kind of record in
  `schema`, versions of reused IDs, and what the protocol contains — unpublished pages, the
  SSH user as operator, HTML-encoded log text, a refused create using up an ID.

## v0.17.0 - 2026-09-16

Requires **contao-ai-core-bundle v0.13.0** for the two new commands and for the
upload rules.

### Added

- **`file upload --path files/… --source <local file>`** — any file the installation
  accepts: images, PDFs, fonts. `file write` could not carry a binary: the transport
  was binary-safe all along (SCP, and the server reads bytes), but the local temp file
  was opened in text mode. `file upload` sends the local file itself, without a copy
  in between.
- **`file folder-publish --path files/… [--unpublish]`** — makes a folder public so the
  front end serves it, or protects it again, the way the back end's checkbox does.
  There was no way to do this before: `folder create --public` was removed on
  2026-04-19 because it wrote to a column that does not exist, and nothing replaced it.

### Changed

- **Uploads and writes follow the installation's own rules** (server side,
  core-bundle v0.13.0): `uploadTypes`, `maxFileSize` instead of a fixed 10 MB, image
  dimensions, SVG sanitising. `file write --path files/x.php` is refused now.
- **`file process --allowed-types` narrows the system list** and can no longer widen
  it — `--allowed-types png,php` is refused.
- Help texts of `file write` and `file process` say what the commands do; `file write`
  claimed to "create a version snapshot" also for a new file.
- `CLAUDE.md`: a section on files — upload rules, publishing folders, the repair that
  `file folder-create` does on a folder without a UUID.

## v0.16.1 - 2026-09-05

Documentation only — no behaviour change in the CLI itself. The behaviour it
describes changed in `contao-ai-core-bundle` v0.7.0.

### Changed

- **`CLAUDE.md` on writing a value back to a `tinyint` field.** It said a value
  read as `true` "would be stored as `1`". That is now only half true, and the
  guide states both halves:

  | the column's DCA `sql` | `--set feld=true` | who declares it that way |
  |---|---|---|
  | `['type' => 'boolean']` | refused — `{"status":"error"}`, exit 1 | every flag in Contao's own DCA |
  | `'tinyint(4) NOT NULL …'` | stored as `1`, value lost silently | a project that declared a *number* as tinyint |

  The refusal arrived with core-bundle v0.7.0. The second row is the one that
  still bites, and it is not covered on purpose: the column is declared as a
  number, so refusing a number would break the field.

  Worth stating rather than dropping, because a calling agent that knows the old
  text expects silent corruption and now gets an error.

- **`test_docs_match_cli.py` — the second half of its boundary.** The docstring
  already said these tests do not check what a command *answers*. It now also
  says they see one repository: the behaviour a sentence in `CLAUDE.md`
  describes does not have to live in the same repository as the sentence.

  This entry is the proof. The change was in the core bundle; the paragraph
  describing the old outcome is here. Nothing in this repository changed, so
  nothing here could have gone red.

### Added

- **`REVIEW.md`** — review instructions for this repository: three passes (bugs,
  security, compliance), what counts as *Important*, a cap on nits, and what not
  to report. The *Important* list is six failure shapes that have each actually
  happened here.

## v0.16.0 - 2026-09-04

### Added

- **An unexpected failure now writes an error report to stderr.** Headed
  `## Fehlerbericht contao-ai`, under the usual `Error: …` line: versions,
  exception class, our own file and line, and the masked message. Exit code and
  stdout are unchanged, so nothing about parsing output changes.

  Most CLI failures never reach the server — no SSH key, host unreachable, a bug
  in this code — so the bundles' `ErrorReportBuilder` cannot describe them. This
  is the same idea in the other runtime, with the same field names so a report
  reads identically whichever end produced it.

- **Only defects get one.** A 4xx from the bridge is the server telling us
  something about the request — wrong token, missing route — and reporting those
  would train users to send noise. A 5xx broke. Anything else that reaches the
  top-level handler is unexpected by definition: Click handles what it planned
  for, and `ContaoBackendError` is a `ClickException`, so a plain exception
  arriving there means nobody planned for it. `Ctrl+C` exits 130 with no report.

- **`CLAUDE.md` says what an agent must not do with a report:** not pass it on
  without asking the user *for this report, this time* — not by mail, not into an
  issue, not into a chat, and not because an earlier instruction sounded like it
  covered it. A report exists because something broke, which is the moment the
  masking can promise least; the user is the one who can judge whether the text
  is safe to hand over.

### Changed

- **Console entry point is now `contao_ai_cli.contao_cli:main`** (was `:cli`).
  `main()` wraps the Click group to attach the report. A test resolves the
  declaration in `setup.py` to a callable — nothing else would have noticed a
  broken entry point until after `pipx install`, on someone else's machine.

## v0.15.0 - 2026-09-02

Security hardening, continued. v0.14.0 closed the SSH option injection and the
passwords; these are the remaining fixes.

### Fixed

- **A quoted value could be rewritten after it was quoted.** Five call sites
  built a command with an f-string and then tidied it with
  `" ".join(cmd.split())`, because `build_set_args({})` returns `""` and left a
  double space behind. That tidy-up ran over the whole command, values included:

      --set 'text=Zeile1\nZeile2'   ->   --set 'text=Zeile1 Zeile2'

  A news text lost its paragraphs, runs of spaces collapsed, and the command
  answered `ok`. `shlex.quote()` defends a value against the shell; nothing
  defended it against us. Commands are now assembled from parts with the empty
  ones dropped, so no step touches the values. **Not a security fix — a silent
  data loss in the everyday write path, and the most consequential item in this
  release.**

- **A bulk update with failures exited 0.** The server exits non-zero on purpose
  when some records fail, and that was swallowed so the JSON summary naming the
  failures could be returned. An agent reading the JSON saw `failed`; a shell
  script checking `$?` saw success — the same answer meaning two different
  things depending on who read it.

  Both readers are served now: the summary still goes to stdout, the diagnosis
  to stderr, and the exit code says a failure happened.

- **The bridge accepted `http://` and followed redirects with the token
  attached.** The URL was only stripped of a trailing slash, so a bearer token
  could travel in clear text; and `urllib` — unlike `requests` — keeps the
  `Authorization` header across a redirect, including to another host. https is
  required now, and redirects are refused outright rather than followed.
  `allow_insecure` covers a local development bridge and must be passed
  explicitly.

- **The bridge token was a required command-line option.** Same defect as the
  passwords fixed in v0.14.0; the mechanism built for those had simply not been
  applied here. `bridge configure --token-stdin` added.

- **A session file kept its old permissions.** `os.open()`'s mode argument
  applies only when the file is created, so a file that was once `0644` stayed
  `0644` while a bearer token was written into it — while the docstring promised
  `0600`. A `chmod` after writing makes the promise true; it is best-effort,
  because refusing to save a session over a failed chmod would be worse.

- **`bridge configure --test` called a broken bridge healthy.** HTTP 500 counted
  as `ok` on the grounds that reaching it proves authentication passed. That much
  is true, which is why this is now a distinct `auth_ok_server_error` (exit 3)
  rather than a failure — but answering *"Bridge auth OK"* to a server error hid
  a bridge that authenticates fine and then breaks on every call.

### Changed

- **`connect` reports a host key it accepted.** We connect with
  `StrictHostKeyChecking=accept-new`, and that stays: measured against a real
  host, it still refuses when a *known* key changes, and `yes` would — next to
  `BatchMode=yes`, where ssh cannot ask — make every first connection fail with
  no way forward. What was wrong was the silence. ssh announces a first contact
  and we dropped the line on success, so the user was told "connected" and never
  learned a key had been trusted on their behalf. Silent trust-on-first-use
  becomes stated trust-on-first-use; no behaviour changes.

- **A confirmation nobody could answer now says so.** `undo restore` printed
  `… [y/N]:` and then proceeded, which is the documented behaviour for
  non-interactive use (otherwise every call in an agent harness dies) — but a
  transcript read as though somebody had said yes.

## v0.14.0 - 2026-09-02

> **Use core bundle v0.4.0.** Nothing added here needs it — the password work
> below drives Contao's own commands, not ours. But `record clone` goes through
> the core bundle's cloners, and before v0.4.0 those left the content elements
> under cloned news and events behind and wrote duplicate aliases, silently and
> answering `ok`.

Security hardening, part 4: secrets ending up where anyone can read them.

### Added

- **`--password-stdin` on `user create`, `user password` and
  `security hash-password`.** A password given as `--password Geheim` is an
  argument of this process: `/proc/<pid>/cmdline` is world-readable on Linux and
  Windows lets any process enumerate the same thing, so every other user of the
  machine can read it. Piping it in keeps it out of the process list on both
  ends.

  `--password` still works — piping is not always possible — but the agent guide
  now says to prefer stdin, and `security hash-password` accepts its `PASSWORD`
  argument as optional for the same reason.

### Fixed

- **An SSH user beginning with `-` made ssh run a local command.** The
  destination was put on the command line with nothing marking the end of the
  options, so `connect --user '-oProxyCommand=…'` was parsed by ssh as an option
  of its own and the command it named was executed on the machine running the
  CLI. Reproduced with a working proof of concept before the fix.

  Two changes: `--` now precedes the destination — and the operands of `scp`,
  where the same shape was measured as not exploitable, but "the payload happens
  not to fit" is not a defence — and host, user and key path are refused at
  construction if they begin with `-` or carry whitespace or control characters.
  A key path may still contain spaces, which is an ordinary Windows path and
  travels as its own argument.

  Through Git Bash's `ssh` nothing executes, which makes it easy to miss. The code picks
  `C:\Windows\System32\OpenSSH\ssh.exe` on Windows, and only there does it fire.

- **Passwords no longer reach any remote command line.** `contao:user:password
  --password=…` and `echo <password> | php bin/console security:hash-password`
  put the plaintext into the argument list of the local ssh process *and* of the
  remote php process. `shlex.quote` protected against the shell interpreting the
  value; it never had anything to do with the value being visible.

  Contao states the rule in its own help text — `contao:user:password` documents
  `--password` as *"not recommended for security reasons"* — and offers the
  prompt instead. Both commands now answer that prompt over ssh's stdin.

- **`user create` sets the password in a second step.** Driving
  `contao:user:create` through its prompts is not possible: measured against
  Contao 5, the sequence ends in a mandatory group selection whose options are
  the groups of that installation, and `--no-interaction` suppresses the password
  prompt along with it. The account is created with a `secrets.token_urlsafe`
  throwaway and re-passworded through the prompt path.

  If that second step fails the command now raises instead of reporting
  `created` — the account would otherwise exist with a secret nobody holds.

### Changed

- **`ContaoBackend.run()` and `run_raw()` take an optional `stdin_data`.**
  Default behaviour is unchanged: without it stdin stays `DEVNULL`, because ssh
  would otherwise drain the caller's own stdin and a
  `while read id; do … done < ids.txt` loop would run exactly once while
  reporting success. The choice lives in one helper so the two call sites cannot
  drift apart, and `test_stdin_isolation.py` was widened to recognise it.

## v0.13.3 - 2026-09-01

> **Needs core bundle v0.2.37.**

### Fixed

- **The trail line in the `ext run` warning read "written on-success the run".** One
  template served both timings, and only `before` fit it. The field was right and only the
  sentence around it was wrong, which is how it survived being written, reviewed and
  released. Now: *written before the run* / *written only if the run succeeds*.

## v0.13.2 - 2026-09-01

> **Needs core bundle v0.2.36.**

### Fixed

- **The advice to register under `contao:` was wrong and is withdrawn.** v0.13.1 told
  plugin authors that a command must live under `contao:` to be reachable. An installation
  with a few extensions easily has 22 namespaces: `cookiebar:` is a published Contao
  extension using its own product name, and Symfony's docs recommend `app:` for
  application commands. **A prefix of one's own is the convention, and `contao:` is
  Contao's property.** The advice told people to break that.

  A command is reachable now by living under `contao:` **or by declaring an
  `#[AiContract]`** — see the core bundle. The prefix says who wrote a command; only the
  declaration says its author meant it to be driven this way.

- **The local copy of the namespace rule drifted within hours and is gone.** `ext run`
  checked "starts with `contao:`" itself before warning, to keep the ordering: the warning
  says *"the invocation is recorded in the system log"*, which is untrue for a refused
  command. The docstring justified the duplication on two grounds — the rule was
  *trivially stable*, and a copy could only refuse earlier, never grant more.

  Both failed the same afternoon. The rule changed, and the copy then refused a command
  the server was willing to run. `ext run` already asks the server to describe the command
  to learn what it declared; that answer carries `reachable`, so the ordering is kept for
  free and there is nothing left to drift.

## v0.13.1 - 2026-09-01

> **Needs core bundle v0.2.35.**

### Fixed

- **`ext list` said `available: 0` on an installation with 87 commands it cannot reach.**
  Everything outside the `contao:` namespace was filtered out on the server and never
  counted here — through the very command built to report what this CLI cannot reach.

  They are counted as `out_of_reach` now, with the reason, and `--all` lists them. `ext
  run` still refuses to start them: the boundary is on running, not on naming.

- **The group's help text promised something the guard denied.** It read *"and so does a
  command from your own site bundle"* — and a site bundle command outside `contao:` was
  exactly what got refused. The limit is stated now, along with the fact that a plugin
  registers under `contao:` to be reachable, which is what this bundle's own
  `contao:ai:*` commands do.

  The guard is not loosened. Letting other namespaces through costs `doctrine:query:sql`,
  which is the whole reason it exists; the prose overpromised, the rule did not
  underdeliver.

- **`ext list`'s own help claimed everything listed was runnable.** It now distinguishes
  `commands` from `out_of_reach`.

## v0.13.0 - 2026-09-01

> **Needs core bundle v0.2.34.**

### Added

- **`ext run` says what a command declared about itself, before running it.**
  An extension can now carry an `#[AiContract]` attribute — see the core
  bundle — and `ext describe` and the warning before `ext run` both surface it:

  ```
  Warning: contao:shop:confirm is not wrapped by this CLI, but it declares a contract.
  The wrapped commands' guarantees still do not apply — no field conversion and
  no DCA check — and nothing here verifies what follows.

  It declares the following about itself. Nothing here checks any of it — the
  declaration is the command's own word.
    tables        tl_shop_order, tl_shop_voucher
    writes        yes
    trail         tl_log kept 7 days, written before the run
    hands off     tl_shop_order — the transitions hang on save_callbacks

    IRREVERSIBLE  sends a confirmation mail to the customer
                  This cannot be undone by anything in this CLI.
  ```

  The irreversible effect is last and set apart, because it is the one a caller has to
  stop at. A database write has `tl_undo`; a sent mail has nothing.

### Changed

- **The blanket warning is replaced, not appended to, when a contract exists.** It ends
  with *"no promise that it writes a version, an undo entry or a log line of its own"* —
  untrue the moment a command has declared `trace` and `traceWhen`. The first version
  printed both, so one message made both claims two lines apart. Pinned
  by a test now.

  It does not overcorrect either: field conversion and the DCA check are still absent, and
  a declaration is not a wrapper. Both halves are said.

## v0.12.2 - 2026-09-01

> **Needs core bundle v0.2.32.**

### Fixed

- **The version hint from v0.12.1 never reached `ext describe` and `ext run`** —
  the two commands a caller actually reaches for when asking about a command it
  does not have. Measured against a server on the newest bundle:

  ```
  $ contao-ai-cli --session … ext describe contao:gibtsnicht
  Command not found: contao:gibtsnicht
  ```

  None of the three sentences appeared — not the accusation, not the exclusion,
  not "could not check". Two independent causes:

  1. **The phrasing.** The recogniser knew Symfony's two wordings. But
     `contao:ai:commands` and `contao:ai:run` resolve the target themselves and
     answer through `outputError`, which says *Command not found: X* — a
     different sentence, on **stdout** rather than stderr.
  2. **The path.** `ext run` reads the exit code itself (`check=False`, so a
     failing foreign command still reports its own output), and the hint rode on
     the raise that `check=False` prevents.

  Both streams are now read, the core bundle's wording is recognised, and the
  envelope carries a `hint` field when there is something to say. The nonexistent
  command is not the case that mattered: `ext describe contao:new:thing` against
  an older server is exactly what the hint was written for, and it was silent.

  The restriction to the `contao:` namespace still holds — a plugin answering
  *Command not found: some-plugin:sync* says nothing about this bundle's version.

## v0.12.1 - 2026-09-01

> **Needs core bundle v0.2.32.**

### Fixed

- **"Command is not defined" now says when an older bundle is the reason.**
  Measured against a server on core v0.2.14: `page tree` answered *Command
  "contao:page:tree" is not defined. Did you mean one of these?* — true, and it
  reads like a typo or a broken CLI. `health` on the same server reports
  *v0.2.14 -> update available: v0.2.33* one command earlier, so both numbers
  were already in reach and nothing connected them to the failure.

  Third occurrence of one shape in a day: a mistyped session name reported a
  missing bundle, a missing extension reported a broken DCA, and an outdated
  bundle reported an unknown command. Each answer accurate, each pointing away
  from the cause.

  The hint deliberately does not overreach. When the server already runs the
  newest bundle it says so instead — the command really does not exist there,
  and blaming the version would be the same failure in different clothes. "The
  version was checked and excluded" and "the version could not be read" are
  separate sentences, so a reader can tell them apart. Nothing is printed when
  nothing is known.

  It costs one extra SSH round trip, only on a failure already being reported,
  and any error while working it out is swallowed: a diagnosis that fails must
  not replace the diagnosis that succeeded.

## v0.12.0 - 2026-09-01

> **Needs core bundle v0.2.32.**

The plugin work so far was measured against a real third-party plugin,
rather than against an empty result. Two defects
came out of that.

### Changed

- **`ext run` reports a foreign command's answer as foreign.** It used to return
  the target's stdout as its own result: a plugin answering
  `{"status":"ok","echo":"HALLO"}` had its `status` printed where every wrapped
  command prints the CLI's. For a wrapped command the CLI knows the shape,
  because the core bundle produces it; for an unwrapped one the shape is unknown
  by definition, and a plugin can answer `ok` while exiting non-zero. The answer
  now sits in an envelope stating what ran, that it was not wrapped, and the exit
  code, with everything the command said under `command_output`. Nothing it says
  can reach the top level.
- **`ext run` exits non-zero when the foreign command failed**, after printing
  the envelope. A shell loop around it previously read success from a failed run.
- **`ext run` carries `stderr` on failure only.** The absence of the field means
  the run succeeded, not that stderr was empty — PHP startup warnings would
  otherwise precede every successful run with unrelated noise.

### Fixed

- **A mistyped session name no longer reports a missing core bundle.**
  `--session my` instead of `--session my-site` answered
  *"contao-ai-core-bundle is not installed on this server"* for a server that had
  never been contacted. A bare `except Exception` collapsed three causes, two of
  which are statements about the local machine. The missing and unreadable
  session file are now named as such, and the message lists the sessions that do
  exist. ([#17](https://github.com/webwerkwien/contao-ai-cli/issues/17))

## v0.11.0 - 2026-09-01

> **Needs core bundle v0.2.32.**

### Added

- **The last three unwrapped commands got their wrappers**, so `ext list` means what it says.

  ```
  search query <text> [--limit]      the fulltext index — the group maintained it and could not query it
  record clone --source-table --source-id [--modifications] [--recursive]
  listing config <id>                one listing module's configuration
  ```

  `record clone` had existed with only the browser chat as its caller. The macro-clone is the point: an LLM cloning an archive by hand produced one create plus N reads plus N creates; here the cascade runs in one transaction and the caller sees one result. Overrides the cloner refuses come back as `ignored_modifications` rather than vanishing.

- **`listing data` no longer reads the module config with its own SQL.** It asks `listing config`. The data half still writes SQL — `list_where` is a free fragment configured in the site — but reading a module's own settings was an ordinary lookup that had no business being raw.

### Changed

- **Contao's own plumbing is set aside in `ext list`, not hidden.** `dump-twig-ide-file`, `install-web-dir` and `supervise-workers` exist on every installation and nobody drives them from here. They are counted in `infrastructure` and shown by `--all` **with the reason each is set aside** — a silent filter would make `ext list` quietly incomplete, which is the failure this group exists to fix.

  On a stock installation `ext list` now answers **`available: 0`**, which is the honest number: no extensions, nothing unreachable.

### Fixed

- ⚠️ **`ext run` warned about a command it then refused.** The warning ends with *"the invocation is recorded in the system log"* — for a command outside the `contao:` namespace the server refuses before logging, so nothing was recorded and the CLI had stated something untrue about what just happened. The namespace check now runs locally first; the server's guard remains the authority.

- ⚠️ **Naming a command in order to exclude it marked it as handled.** The infrastructure list holds its names as string literals in the same module the scan reads, so `ext list` reported 136 wrapped, 0 infrastructure, 0 available — the exclusion had erased itself. Third recurrence of one shape in a day: the first was `ext run`'s help-text example, the second a docstring. The infrastructure names are subtracted explicitly now.

## v0.10.0 - 2026-09-01

> **Needs core bundle v0.2.31.**

### Added

- **`ext` — the commands this CLI does not wrap.** An extension (someone else's, or your own site bundle) registers its own `contao:*` console command and it exists on the server, invisible from here.

  ```
  ext list                      what this installation has that the CLI has no command for
  ext describe contao:x:y       its arguments, options and help, read off the server
  ext run contao:x:y --flag     run it
  ```

  Named for what it holds rather than who wrote it: Contao's own unwrapped commands land there too, and so does a command from your own bundle — "third party" would be wrong for both.

- **`ext run` warns, and the server records the invocation before starting.** Two halves of one decision, with different readers at different times: the warning reaches the caller before the effect, the log entry reaches whoever asks afterwards. Either alone leaves one of them without an answer.

  The warning names which guarantees do not apply — no field conversion, no DCA check, no promise of a version, undo entry or log line of its own. "Be careful" would be noise; what a caller can act on is the specific list.

- **Two refusals, and they are not the same kind.** A command the CLI wraps is refused because the wrapper converts, checks and shapes — the bare command would answer differently under the same name. Anything outside `contao:` is refused because a generic runner that reaches `doctrine:query:sql` would undo the audited path this CLI exists to keep.

### Fixed

- ⚠️ **The set of wrapped commands is derived from the source, and the first version of that scan was wrong within minutes.** A plain-text scan counted the example `contao:some-plugin:sync` in `ext run`'s own help text as a wrapped command — so the command the example was written to illustrate became invisible to `ext list`. Any command named in prose would have done the same, and documentation is exactly where unwrapped commands get mentioned. The scan reads string literals off the AST now and skips docstrings; comments never reach it.

## v0.9.0 - 2026-09-01

> **Needs core bundle v0.2.30.**

### Changed

- **Every listing goes through `contao:record:list` instead of writing its own SQL.** Twelve of the thirteen `list`-style commands used to build a `SELECT` in Python, run it through `doctrine:query:sql`, and parse Symfony's ASCII table back apart **by column position**.

  🎯 **That last step could go wrong without saying so.** Column-position parsing breaks on anything whose display width differs from its character count, and then every column to the right shifts. It happened: on 2026-05-09 UTF-8 umlauts truncated a value and the command still reported success. A value containing a newline breaks it the same way.

  What changes for a caller:

  - **the answer is an object, not a bare array** — rows are in `results`, beside `count`, `total`, `limit`, `offset`, `order` and `columns`
  - **values keep their type** — `"id": 3` rather than `"id": "3"`, and NULL is distinguishable from an empty string
  - **a truncated listing says so** — `count` against `total`. The server caps at 100 rows and defaults to 20; `--limit` and `--offset` exist on every listing now
  - **column names are checked against the DCA**, so a wrong one is refused by name

- **`page tree` is answered by the server** (`contao:page:tree`). It could not move to `record:list`: the 100-row cap is passed by any real site. But the cap was never the real problem; paginating around it would still hand the caller **80 KB** of JSON for 283 pages, for a question that is almost never "all pages".

  Contao answers it the same way — the back end tree renders one level and keeps the expanded state per node. So depth is the control: **two levels by default**, `--root` to descend into a branch, `--depth` for more. `truncated` says whether pages exist below the cut, so a depth-limited tree cannot be mistaken for a complete one.

- **`file list --path` matches a prefix through the server**, bound as a parameter. A `%` in the value stays literal instead of turning a scoped listing into a full table scan.

- ⚠️ **All listings now require contao-ai-core-bundle on the target.** They used to run through `doctrine:query:sql`, which is plain Contao. The failure is a named message rather than "command not defined".

- **One exception, deliberately:** `listing data` still writes its own SQL. `list_where` is a free SQL fragment stored in the listing module, so the query is configured in the site rather than by the caller. Passing it through `record:list` would mean handing the server arbitrary WHERE clauses — which removes the point — and ignoring it would answer with different rows than the module shows in the front end.

## v0.8.7 - 2026-08-31

> **Needs core bundle v0.2.25.**

### Fixed

- **`--set field=` crashed on boolean and integer columns.** Fixed in the core bundle ([#24](https://github.com/webwerkwien/contao-ai-core-bundle/issues/24)); this release only raises the requirement. `--set teaser=` cleared a text column and always worked, `--set addFile=` exited 255 with a PHP stack trace.

- **`contao_ai_cli.__version__` said `1.0.0`.** The CLI reported `0.8.6`; the package constant had been stale since some early rename. Nothing reads it, which is exactly why it survived — a constant nobody consumes cannot be caught by using the program. It is still a trap: `from contao_ai_cli import __version__` is the obvious import to reach for, and it answered a version that never existed.

  The version is stated in three places (`__init__.py`, `cli/helpers.py`, `setup.py`) because setup.py cannot import the package it is installing without a bootstrapping dance. So `test_version_consistency.py` keeps them equal instead, and drift fails there rather than being discovered by someone who trusted the wrong one.

## v0.8.6 - 2026-08-31

> **Needs core bundle v0.2.24.**

### Added

- **The newsletter can be written.** `newsletter channel-create/update/delete`, `create/update/delete` and `subscriber-create/update/delete` — the last entry in the back end menu that could be read and not written. Channels, newsletters and recipients, all through the core bundle, all versioned and logged per record.

- **`newsletter send` exists and always refuses.**

  🎯 **Registering a command that only fails is the point.** "No such command" reads like a gap, and a gap invites a way around it — here the nearest one is `sent=1`, which sends nothing and publishes the newsletter in the front end archive. So the command exists, exits non-zero, names that route and rules it out. The core bundle refuses `sent` and `date` on the write path as well, so the refusal is not just a message.

  Contao's send routine is browser-driven — each cycle ends with a JavaScript timer that loads the next batch, and the manual says outright not to close the window — so there is nothing to hand through. Sending stays with a person in the back end.

- **`subscriber-create` asks before creating an active recipient**, and creates an inactive one wherever nobody answers. Double opt-in guards Contao's front end subscribe module, not the table: the back end and the CSV import both add active recipients without it. What that means is that the consent is the operator's, so the activation is made explicit instead of assumed. `--active` and `--inactive` say it outright.

  The create rules are Contao's own CSV import: valid address, no duplicate in the channel, not on the channel's deny list. `addedOn` stays empty, so the back end shows the row as "added manually" rather than as an opt-in it never was.

### Fixed

- **Every `delete` without `--yes` aborted where `isatty()` wrongly reported a terminal** ([#16](https://github.com/webwerkwien/contao-ai-cli/issues/16)). Measured under Git Bash: two calls in one session disagreed, and `< /dev/null` reported **True** — the emulated device passes for a terminal. `click.confirm` then found nothing to read and raised `Abort`, killing the command. Nothing was deleted, so the failure was safe, but the command was unusable without `--yes` in exactly the setting this CLI is built for.

  🎯 **The obvious fix would have been dangerous.** Catching `Abort` and returning True restores the headless contract — and turns a deliberate Ctrl-C into "yes, delete it", because `click.confirm` re-raises `KeyboardInterrupt` and `EOFError` as the same exception with `from None`. So the read now happens in `ask_yes_no()`, which returns `None` for "nobody answered" and lets Ctrl-C through as a cancel. The callers decide what silence means, and they differ: `confirm_action` reads it as yes, `confirm_escalation` as no.

## v0.8.5 - 2026-08-31

> **Needs core bundle v0.2.23.**

### Added

- **The form generator, write half.** The `form` group grows from two commands to eleven: `read`, `create`, `update`, `delete` for the form, and `field-types`, `field-read`, `field-create`, `field-update`, `field-delete` for its fields.

  ```bash
  contao-ai-cli --json form field-types
  contao-ai-cli --json form create --title "Contact" \
      --set sendViaEmail=1 --set recipient=info@example.com --set subject="New enquiry"
  contao-ai-cli --json form field-create --form 6 --type select \
      --set name=salutation --set label=Salutation --set "options=mrs=Mrs.|mr=Mr."
  contao-ai-cli --json form field-create --form 6 --type submit --set slabel=Send
  ```

  **Run `field-types` before creating a field.** 21 types, and each one requires something different — a `submit` needs `slabel`, a `select` needs `name` and `options`, a `captcha` needs nothing. Guessing means provoking an error.

  `recipient` and `subject` are required only once `--set sendViaEmail=1` opens that subpalette; a form that just stores its values needs neither.

  **`options` takes a short form** — `"mrs=Mrs.|mr=Mr."`, or `"red|green|blue"` when the label doubles as the value. It is the only invented shorthand in this CLI, and it exists because `select`, `radio` and `checkbox` are mandatory-options types: without it they could not be created at all.

  Fields are appended 128 apart. `form delete` removes every field with it — a form is one row, a form definition is usually a dozen — in one `tl_undo` entry.

### Note

- `form list` and `form fields` predate this and still parse Symfony's ASCII table out of `doctrine:query:sql`, while everything added here answers with JSON from the bundle. Migrating them onto `record:list` changes their output shape and is tracked separately; `form read` and `form field-read` give structured output in the meantime.

## v0.8.4 - 2026-08-31

> **Needs core bundle v0.2.22.**

### Added

- **The container a record lives in.** `news archive-*`, `event calendar-*` and `faq category-*` — read, create, update, delete for each.

  `news create`, `event create` and `faq create` have always taken a `--pid`, and the record that `pid` pointed at could not be created. **The child worked, the parent did not**, so the first news item on a fresh install still meant opening the back end.

  ```bash
  contao-ai-cli --json news archive-create --title "Blog" --set jumpTo=7
  contao-ai-cli --json event calendar-create --title "Events" --set jumpTo=12
  contao-ai-cli --json faq category-create --title "Support" --set headline="FAQ"
  ```

  They sit **inside the existing groups**, next to the listings that were already there (`news archives`, `event calendars`, `faq categories`) — the same shape as `image-size item-*`. Those listings keep their names and their behaviour.

  Each takes `--title` and nothing else as a dedicated option. **What else is required comes from the DCA**, so the command reports it instead of the help text going stale: `jumpTo` for an archive or calendar, `groups` on top of that once `--set protected=1` opens its subpalette, and `headline` — not `jumpTo` — for an FAQ category.

  **Deleting a parent takes its children with it.** `archive-delete` also removes the entries and their content elements; the prompt names the child tables for that reason, the way `theme delete` does. One `tl_undo` entry for the whole set, so `undo restore` brings the parent, the children and their links back in one step — verified end to end.

## v0.8.3 - 2026-08-31

> **Needs core bundle v0.2.20.**

### Added

- **`undo` — the counterpart to `version restore`.** `list`, `read`, `restore`. `version restore` answers "this record changed and I want it back"; this one is for records that were **deleted**. Every delete this CLI triggers has written a `tl_undo` entry since core-bundle v0.2.8 — for a cascade, one entry covering the parent and everything under it — and nothing could read one back.

  ```bash
  contao-ai-cli --json undo list
  contao-ai-cli --json undo read 28
  contao-ai-cli --json undo restore 28 --yes
  ```

  **Read before restoring.** Records come back with their original IDs, which is what makes references from other tables valid again — and is also the one way it fails: if something has taken the ID since, the insert is refused and the entry stays. `read` reports that as `idsTaken`, and `droppedColumns` for columns the table has lost since, which come back missing rather than failing the restore.

  `list` leaves the `data` column out on purpose: it holds every restored row serialized, which is unreadable in a listing. That is what `read` decodes.

- **`settings` — global settings, which are not a table.** `read` and `update` for `tl_settings`, a `DC_File` whose values live in `system/config/localconfig.php`. This is why `record list tl_settings` answers "No readable columns" — correctly, since there is no schema to read.

  ```bash
  contao-ai-cli --json settings read
  contao-ai-cli --json settings update --set resultsPerPage=50 --yes
  ```

  `read` reports `value` and `persisted` separately: a setting can read `30` and be persisted `false`, meaning that is Contao's default and nobody chose it — it moves when the default moves.

  **The only write in this CLI that does not end in the database.** An unknown key is refused rather than written, because nothing would ever read it back or complain about it; a mandatory setting cannot be emptied; and the bundle reads the file back after saving to confirm the change actually landed.

### Changed

- `confirm_delete()` now sits on a general `confirm_action()`. `undo restore` and `settings update` are worth asking about but are not deletions, and "Delete …?" would have been the wrong question. Same rules either way — only on a terminal, `--yes` skips it.

## v0.8.2 - 2026-08-31

> **Update the core bundle to v0.2.19 as well.** It carries a fix that has nothing to do with permissions: the **create** commands were not converting the fields they stored. Of eleven that accept `--set`, four converted fileTree values and one converted multi-value fields — so `news create --set singleSRC=<uuid>` wrote a UUID as a string into a binary column, and `page create --set groups=1,2` wrote a bare string where Contao stores a list. Both reported success.

### Added

- **`user-group` — the permission table.** `list`, `read`, `create`, `update`, `delete`, `options`. `tl_user_group` decides what a back end editor can reach: modules, page and file mounts, editable fields, which tables they may create and delete in. Until now it was readable through `record list` and writable nowhere, so `user create` only ever produced an account that could do almost nothing.

  ```bash
  contao-ai-cli --json user-group options
  contao-ai-cli --json user-group options --table tl_news
  contao-ai-cli --json user-group create --name "Editors" \
      --set modules=page,article,files --set fop=f1,f2,f3 --set pagemounts=1
  contao-ai-cli --json user-group update 2 --set cud=tl_news::create,tl_news::update
  ```

  **`options` is not a convenience.** Everywhere else in this CLI a wrong value fails loudly against the DCA. Here it does not: a permission field accepts any string, stores it, and grants nothing. `--set modules=pages` (plural, wrong) reports success and leaves the group without page access, with no error anywhere to explain why. It is the one place in the tool where guessing does not self-correct, which is why the command exists and why `CLAUDE.md` says to run it first.

  **A permission field is replaced, not extended.** `--set modules=page` on a group that had five modules leaves it with one. That is how every multi-value field here behaves, but it costs more in this table than elsewhere.

- **`member-group` — the front end counterpart.** `list`, `read`, `create`, `update`, `delete` for `tl_member_group`, what a protected page, article or content element points at.

  ```bash
  contao-ai-cli --json member-group create --name "Members" --set redirect=1 --set jumpTo=7
  ```

  `jumpTo` is required only alongside `redirect=1` — it sits in a subpalette, and the bundle applies that rule from the DCA the same way the back end does. Without `jumpTo` the create is refused, with it accepted.

  Deleting either kind of group cascades to nothing, but Contao leaves the dead ID in `tl_user.groups` and in the `groups` field of protected content. Both confirmation prompts say so, because "nothing is deleted with it" and "nobody loses anything" are not the same sentence.

## v0.8.1 - 2026-08-31

### Fixed

- **The self-update check had been dead since v0.6.0, and said "up to date" the whole time.** It asked GitHub's `releases/latest`; `install_cli_update()` installs `git+…@v<x>`, a **tag**. Those two sources drifted: releases stopped being created after v0.5.2 while tags carried on to v0.8.0, so the check answered v0.5.2 for three versions running.

  Nothing looked wrong. `is_newer_version("0.5.2", "0.8.0")` is False, so `health` and `connect` printed "up to date" — the right words for a mechanism that had stopped working. A genuine update would have gone unmentioned in exactly the same way. Same shape as the v0.4.3 bug where `pipx upgrade` reported success for a no-op: a check that cannot fail visibly is a check nobody notices has failed.

  `check_cli_update()` now reads the tags endpoint — the same source the installer installs from, so the two cannot drift again. The list is reduced by version rather than taken from the top, because the endpoint promises no ordering; anything that is not a plain release version (`dev-main`, `1.0.0-beta`) drops out through `version_tuple()` on its own.

  The missing GitHub releases for v0.6.0 – v0.8.0 and core-bundle v0.2.15 – v0.2.18 have been created as well, so the release notes exist where people look for them.

## v0.8.0 - 2026-08-31

> **Update the core bundle to v0.2.18 as well.** It carries a fix that is not about the theme layer at all: a multi-value field (`--set groups=1`, `--set faq_categories=2`, any `eval.multiple` column) was written as a bare string where Contao stores a serialized array, and read back as nothing. Nothing failed and nothing was logged — the record simply had no value where it looked like it had one. Every entity was affected, not just the ones added here.

### Added

- **`image-size` — the theme layer's first group.** `list`, `read`, `create`, `update`, `delete`, plus `items`, `item-read`, `item-create`, `item-update`, `item-delete` for the media-query variants.

  ```bash
  contao-ai-cli --json image-size create --theme 1 --name "Teaser" \
      --set width=1600 --set sizes="(max-width: 1100px) 100vw, 1000px"
  contao-ai-cli --json image-size item-create --size 6 --media "(max-width: 767px)" --set width=400
  ```

  `list` and `items` are **presets over `contao:record:list`**, not new server commands. The generic command already reads any table correctly; what it cannot know is which six of the seventeen columns someone looking at an image size wants. That is the only thing the wrapper adds — and it puts `sizes` and `densities` next to `width` on purpose, because those are what the browser evaluates to pick a variant. A listing showing width alone invites choosing a size by its number and being served a different one.

  Requires core-bundle **v0.2.18** for the write commands; the `list`/`items` presets work against v0.2.17.

- **`theme` group, and `layout` grown from one command to five.** `theme list|read|create|update|delete` and `layout list|create|update|delete` alongside the `read` it already had — until today the only command the theme layer had at all.

  ```bash
  contao-ai-cli --json layout create --theme 1 --name "1 column" --template fe_page --set width=1200
  contao-ai-cli --json layout update 25 --set width=90 --set width_unit=vw
  ```

  `layout create` requires `--template` and offers no default: the option list depends on whether the layout is legacy or Twig and needs a live DataContainer to resolve, so no create command can know it. The layout also arrives without sections and modules, both of which are wizard columns holding serialized structures — and a layout without modules renders nothing.

  The five unit fields (`width`, `headerHeight`, `footerHeight`, `widthLeft`, `widthRight`) take a plain number and keep the record's existing unit; `--set <field>_unit=vw` changes the unit itself.

  `theme delete` is the widest cascade this CLI can trigger — modules, layouts, image sizes and the sizes' variants underneath. The confirmation prompt names them rather than saying "and its children", because the difference between deleting a layout and deleting a theme is four orders of magnitude on a real site.

  `theme create --author` is a free-text credit line, not a user reference.

- **`module` group — the theme layer is complete.** `types`, `list`, `read`, `create`, `update`, `delete`.

  ```bash
  contao-ai-cli --json module types
  contao-ai-cli --json module create --theme 1 --name "News - Latest" --type newslist \
      --set news_archives=1 --set numberOfItems=5
  ```

  **`module types` exists because the alternative is discovery by failure.** 45 types, and what each needs beyond a name depends on its DCA palette — 21 need nothing more, 24 do. Without a way to ask, a caller finds out by guessing a type and reading the error, which is a poor contract for a tool driven by an agent.

  Nothing about that mapping lives on this side: the server computes it from the DCA, so types registered by extensions appear too. `list` raises the page size to 100 because the demo theme alone holds 41 modules and the server's default of 20 would quietly show half a theme.

  Multi-value fields take a comma list — `--set news_archives=1,3`, `--set pages=2,3`.

## v0.7.0 - 2026-08-31

### Added

- **`record list` and `record schema` — any table that has a DCA.** Every other read group here is tied to one entity, so a table without a dedicated command was simply unreachable: the theme-level ones (`tl_image_size`, `tl_theme`, `tl_module`) and everything a third-party extension registers. The server loads the table's DCA and derives the readable, sortable and filterable columns from it, so an extension's table behaves exactly like a core one.

  ```bash
  contao-ai-cli --json record list tl_image_size --fields id,name,width,sizes,densities
  contao-ai-cli --json record list tl_page --filter published=1 --limit 50
  contao-ai-cli --json record schema tl_image_size
  ```

  The commands behind this — `contao:record:list` and `contao:dca:schema` — have been in the core bundle since its early releases. Their only caller was `RecordListTool` / `MetaTool` in contao-ai-backend-bundle: they were built for the browser chat, and this CLI never reached for them. So this is not a new capability on the server, it is a wire that was never run. Worth saying plainly, because it is the second time — the fifteen missing write commands of v0.5.0 were the same shape, and were also found by asking what the server could do rather than what the CLI offered.

  In the backend those commands are gated to ten hard-coded tables, because a backend user's reach has to follow their module permissions. Over SSH that gate buys nothing — whoever can run this already has full database access — so nothing is filtered on this side, and no allow-list is duplicated here to drift out of step with the server's.

  **Reading only.** There is deliberately no generic write: Contao has no path that puts an arbitrary field into an arbitrary table. Its generic writer is `DC_Table`, and that runs the whole DCA machinery — `save_callback`, `load_callback`, `mandatory`, `rgxp`, `unique`, versioning. A `record update --set field=value` over raw fields would skip all of it.

  Works against core-bundle v0.2.16, but **v0.2.17 is strongly recommended**: wiring this up is what exposed four bugs in `contao:record:list`, and without that release a `fileTree` column comes back destroyed, an unknown `--fields` column answers with a stack trace, and five tables of a stock 5.7 install exit 255 rather than listing.

### Fixed

- **A failing command threw away the server's explanation of why.** Every core-bundle command answers a failure with `{"status":"error","message":"..."}` on stdout and *then* exits 1. `run()` saw the exit code, raised, and reported stderr — so `page read 99999` explained a missing record with whatever PHP had printed at startup. On some hosts that is a warning about ionCube and a missing `imagick.so`, i.e. a shared-library path where the sentence "Page not found: 99999" belonged.

  This is the same shape as the swallowed bulk-update summary of 2026-08-29: the server exits non-zero *and* explains itself, and the exit code was allowed to discard the explanation. That one was fixed at its single call site with `check=False`; this belongs in the raise itself, because every command that can fail was affected — `page`, `layout`, `news`, all of them.

- **A failure the caller could act on unwound a Python traceback.** `ContaoBackendError` is now a `click.ClickException`, so a record that does not exist, a table without a DCA or a refused SSH connection prints as one `Error: …` line. Only `connect` and `health` caught it before; every other command let it through raw, and an agent reading that had to work out that the last line was the message and the twelve above it were noise. Exit code and stderr are unchanged, so scripts behave exactly as before.

## v0.6.0 - 2026-08-29

### Added

- **`--ids` and `--ids-from-file` on every entity update command.** `page update --ids=39,40,41 --set noSearch=1`, or `--ids-from-file ids.txt` with one ID per line (`#` starts a comment). Available on `page`, `news`, `event`, `faq`, `article` and `content`.

  Setting one field on 174 pages took about four minutes: 1.4 s per record, of which **0.67 s was establishing the SSH connection and nothing else**. The gap this fills is between `contao:page:update`, which is deterministic and versioned but takes exactly one ID, and `bridge rewrite`, which handles many records but is an LLM loop — a language model is the wrong instrument for writing a constant, and it bills API tokens to do it.

  One connection and one console invocation, but **still one version per record on the server**: the audit trail is the entire reason writes take this detour, and it was never the slow part. The response is a summary (`total`, `succeeded`, `failed`, `ids`, `errors`).

  Requires contao-ai-core-bundle **v0.2.15** or newer on the target. The positional ID keeps working exactly as before, with an unchanged response shape.

- **`health` reports the Contao version.** It named our three parts — CLI, core bundle, bridge — and said nothing about the Contao underneath, although the session can read it from composer at any time. During the advisory round of 2026-08-25 (eleven advisories, patched in 5.3.50 / 5.7.12) answering "is any of our sessions on a vulnerable Contao?" therefore meant logging in past `health` and reading the file by hand. A site an AI agent writes to is the last place an outdated Contao should sit unnoticed.

  It costs no extra round-trip — the call that fetches the bundle versions takes a package list. No verdict is attached: judging "current" needs a maintained minimum per branch (5.3 LTS vs 5.7), and a guessed traffic light would be worse than none.

### Fixed

- **Any output carrying a character outside the console encoding killed the command.** `page read <id>` ended in `UnicodeEncodeError: 'charmap' codec can't encode character '\ufffd'` from inside `click.echo`. `_output()` serialises with `ensure_ascii=False`, which does not survive the cp1252 stdout that redirected output, CI, cron and any agent harness capturing stdout get on a German Windows.

  This is the fifth round of the same problem, and the first that no source-level guard could have caught: rounds one to four (v0.3.0, v0.3.1, v0.3.2, v0.4.2) each removed a character from our own code, and `test_output_encoding.py` keeps that clean — but this character came out of a *record*. The next one arrives with the next umlaut a customer types.

  `configure_output_encoding()` therefore puts stdout and stderr on UTF-8 at the entry point, covering the whole class instead of one more symbol. It is silent on a stream that cannot be reconfigured, and the ASCII fallback in `repl_skin.py` still stands behind it.

  The character itself turned out to be a core-bundle bug, fixed in v0.2.15: a binary file UUID was being emitted as text and mangled server-side.

- **SSH drained the caller's stdin.** `subprocess.run()` was called without an explicit `stdin`, so the child inherited ours. A `while read id; do contao-ai-cli … ; done < ids.txt` loop therefore ran **exactly once** — ssh had swallowed the rest of the list on the first iteration — and reported "1 processed, 1 succeeded, 0 failed" with exit code 0. Nothing failed, which is what made it dangerous; only a row count in the database afterwards showed it.

  All three subprocess call sites now pass `stdin=subprocess.DEVNULL`; none of these commands has anything to read from stdin. A test fails if a new call site omits it.

### Changed

- **`CLAUDE.md` and `README.md` now say what the audit trail does *not* cover.** Both described precisely what a write records — `tl_log` for 7 days, `tl_version` permanently, `tl_undo` on deletion — and neither drew the boundary. An agent reads there what the CLI logs, and nowhere that raw SQL logs nothing.

  The shortcut is not exotic: every user of this CLI has SSH access, because the CLI cannot work without it, and the session file names the host, the user and the Contao root. A row changed with `mysql` has no version, no undo entry and no log line — no error either, just an empty version list nobody thinks to check. Serialised columns additionally break in silence under a `REPLACE()`. Reading with `SELECT`, `SHOW` or `mysqldump` is explicitly fine and often the shorter path.

### Notes

Suite: 349 tests, 16 skipped (325 before).

## v0.5.2 - 2026-08-25

### Fixed

- **`health` called every unreleased working copy out of date.** The update check was `latest != __version__`, so running v0.5.1 with v0.5.0 as the newest release printed `CLI v0.5.1 -> update available: v0.5.0` - an arrow pointing backwards, and a "re-run connect to install available updates" tip underneath it. String comparison also gets the ordering wrong once a segment reaches two digits: `'0.2.9' > '0.2.13'` lexicographically, which is exactly the range the core bundle is in.

  Comparison is now numeric and one-directional (`is_newer_version()`), applied to the CLI check in `health` and `connect` and to the core-bundle check in both. Versions that are not plain releases - `dev-main`, `1.0.0-beta` - compare as "cannot tell" and stay silent, because a wrong arrow is worse than no arrow.

  No dependency added: `packaging` is not installed alongside a pipx-installed CLI.

### Notes

7 new tests covering the ordering, the two-digit case, differing precision (`0.5` vs `0.5.0`) and the unparsable inputs. Suite at 315.

## v0.5.1 - 2026-08-25

### Fixed

- **`health` reported "Bridge not configured" for a server that had no bridge at all.** The line was derived solely from whether the session file carried a `bridge_url` and `bridge_token`; whether contao-ai-backend-bundle was actually installed on the target was never checked. Both cases printed the same words, and they call for opposite next steps - "not configured" reads as *installed, needs a token*, so you go and set a token into nothing.

  `health` said exactly the same thing before and after the bundle was installed.

  The bridge line now has three states - `not installed`, `installed, not configured`, `ready` - plus `unknown` when the server could not be reached, which is not the same as "not installed" and no longer pretends to be. A session that carries a token for a server without the bundle is called out explicitly rather than reported as ready.

  In `--json`, `bridge` gains `state` and `installed` alongside the existing `configured`.

### Changed

- `get_installed_package_versions()` replaces the single-package lookup, so `health` reads both bundles out of `vendor/composer/installed.json` in one SSH round-trip instead of two. `get_core_bundle_installed_version()` stays as a thin wrapper for the connect flow.

### Notes

Verified against an installation with both bundles present (-> `ready`) and one with core v0.2.10 (update available, bridge `ready`), plus a real SSH probe for a package that is not installed, which comes back as `None` rather than an error. 13 new tests, suite at 308.

## v0.5.0 — 2026-08-24

### Added

- **15 commands that the core bundle always had and the CLI never wrapped.** `update` and `delete` for `page`, `article`, `content`, `news`, `event` and `faq`; `page publish`; `comment delete` and `comment publish`; plus `news repair-headlines`. Until now the CLI could create and read content but not change it — while `README.md` promised `page … update, delete, publish` and `CLAUDE.md` gave two literal examples for commands that did not exist. That is the agent guide: exactly what a caller reads to decide what to invoke.

  It was never a deliberate split. `_require_bridge()` looked like evidence for one, but it only ever checked whether the core bundle was installed (see below), and the HTTP bridge allows exactly two tools, `record_clone` and `record_rewrite` — no deterministic field write exists there at all.

- `--yes` on every `delete`, and a confirmation prompt when there is a terminal to answer it. The Contao back end asks too: `DefaultOperationsListener` puts `onclick="if(!confirm(…))return false"` on the generic delete operation of every DCA. A prompt is therefore consistent with Contao rather than stricter — but an agent or a cron job has nobody to answer, so it only appears on a TTY. `member delete` and `user delete`, which had no guard at all, are covered now too.

- Two tests that pin the documentation to the command tree: the README table is generated from it, and every `contao-ai-cli …` example in README and CLAUDE.md must resolve to a real command with real options. They immediately found three more stale examples — `page read --id 1`, `article list --pid`, and a whole `schema dca` / `schema module` pair that has never existed.

### Fixed

- `get_core_bundle_latest_version()` read `packagist.org/packages/<name>.json`, which is cached and lags: it still reported v0.2.7 after v0.2.9 was released. It now uses `repo.packagist.org/p2/<name>.json`, the metadata Composer itself resolves against, so `connect` and `health` no longer report "up to date" while an update is waiting.
- A malformed `--set` is an error instead of being dropped. `--set "title Neu"` used to vanish silently and report a successful update that changed nothing.

### Changed

- `_require_bridge()` → `_require_core_bundle()`, `_detect_bridge()` → `_detect_core_bundle()`, and the session key `bridge_available` → `core_bundle_available`. "Bridge" meant two unrelated things: the core bundle, after its original name `contao-cli-bridge`, and the HTTP endpoint into contao-ai-backend-bundle. The collision was read as evidence of a design decision that had never been made. Sessions written before this release are still understood — the old key is read as a fallback.
- README's command table is generated from the command tree and pinned by a test, so it cannot drift again.

### Notes

Requires **contao-ai-core-bundle v0.2.10** for `page publish` / `comment publish`; `unpublish` threw on strict-SQL servers before that. Deleting cascades to child records since core-bundle v0.2.8 and stays recoverable from the back end's *Restore* module.

Verified live on Contao 5.7.11: create, update, publish, unpublish, a rejected malformed `--set`, a declined delete that left the record in place, and a piped delete that cascaded to 3 rows with no orphans left behind.

## v0.4.4 — 2026-08-24

### Fixed

- **The REPL could not start unless the console was already at code page 65001.** `ReplSkin` printed box drawing, a diamond, a checkmark and a chevron unconditionally, so `print()` raised `UnicodeEncodeError` on the very first line of the banner. Measured against the encodings a Windows console actually uses: only UTF-8 carries the full set. cp1252 fails on all 21 glyphs; cp850 and cp437 — the classic console defaults — carry the straight lines and shading blocks but fail on the rounded corners, the diamond, the checkmark and the chevron, 12 of 22.

### Changed

- Every character the skin prints now comes from one of two glyph tables, and the table is chosen once per instance from `sys.stdout.encoding` rather than symbol by symbol. The ASCII fallback uses `+-|` for structure and the `[OK]` / `[X]` / `[!]` / `[i]` markers the rest of the CLI already uses. A terminal that can render Unicode sees exactly what it saw before.
- `ReplSkin(..., ascii_only=True|False)` forces a set; `CONTAO_AI_CLI_ASCII=1` forces ASCII from the environment, for a UTF-8 terminal whose font lacks the glyphs.

### Added

- `contao_ai_cli/tests/test_output_encoding.py`. The skin is covered behaviourally — every output method is exercised and the captured result must encode to cp1252 — because a lexical rule cannot distinguish the glyph table from a printed literal. Every other module is checked by an AST pass over its string literals, module docstrings excluded since Click never prints them. That pass replaces the narrower one added in v0.4.2. Suite goes from 180 to 257.

### Notes

The REPL still needs a real Windows console: `prompt_toolkit` raises `NoConsoleScreenBufferError` on a piped stdin regardless of encoding. That is unrelated and unchanged.

## v0.4.3 — 2026-08-24

### Fixed

- **The CLI self-update never updated anything** ([#2](https://github.com/webwerkwien/contao-ai-cli/issues/2)). `connect` ran `pipx upgrade contao-ai-cli` and then printed `[OK] Update installed` unconditionally. `pipx upgrade` re-resolves the spec recorded at install time — and `pipx install git+…@v0.4.1` records that tag, which resolves to the same version forever. The flow detected the update, asked, ran a no-op, and reported success. `install_cli_update()` now forces a reinstall at the requested tag (`pipx install --force git+…@vX.Y.Z`), which is immune to whatever spec the existing installation carries.
- The result is read back from `pipx list --json` instead of assumed. Success is reported only when the version actually moved; otherwise the flow names the version it is still on and prints the manual command. A missing or hanging `pipx` is handled rather than raised into the middle of `connect`.

### Notes

The bug had been in place since v0.1.1 and survived every release because `check_cli_update()` only enters that branch when an update is genuinely pending — it was unreachable except in the one moment it mattered.

## v0.4.2 — 2026-08-24

### Changed

- **`connect` no longer writes `allow-plugins` into the project `composer.json` on a Managed Edition** ([#1](https://github.com/webwerkwien/contao-ai-cli/issues/1)). That freedom deliberately lives in `contao-manager/config.json`, which the Contao Manager uses as its own `COMPOSER_HOME`; the CLI was undoing that separation on production sites, unasked, and putting a second writer on a file the manager already manages. Install and update now go through the manager's Composer passthrough (`php public/contao-manager.phar.php composer require|update`), which brings its own `allow-plugins` along.
- Installations without a Contao Manager still fall back to plain `composer`, but ask before writing to `composer.json` — naming only the plugins that are not already allowed — and report the file as modified afterwards.
- Both core-bundle prompts default to **no**. They write to the project's `composer.json`, and the previous `default=True` meant a single Enter was enough.

### Added

- `detect_contao_manager()` — one SSH probe for the phar (`public/`, or the `web/` that installations carried over from Contao 4 still use), the `contao-manager/` config directory, and `contao/manager-bundle` in the `composer.lock`. The phar plus the config directory decides; `manager-bundle` corroborates but cannot stand alone, since without a phar there is nothing to call.

### Fixed

- `get_core_bundle_installed_version()` called a hardcoded `php` instead of the session's `php_path`. On a host that needs `/opt/php-X.Y/bin/php` the check returned `None`, and `connect` then offered to install a bundle that was already there.
- The `→` in both update messages is not encodable in cp1252, so `click.echo` raised and the update branch died before its prompt ever appeared. This bites whenever `sys.stdout.encoding` resolves to cp1252 — that is, when no console at code page 65001 is attached: piped output under Git Bash, CI, cron, or an agent harness capturing stdout. A Windows terminal already running at 65001 resolves to UTF-8 and is unaffected, which is why the branch could stay broken unnoticed.
- This is the fourth cp1252 casualty in this project — a separator in v0.3.0, an arrow in v0.3.1, a tip line in v0.3.2 — and each was fixed by spotting one more symbol. A regression test now walks the AST of `cli_connect.py` and asserts every string literal encodes, instead of relying on catching the next one by eye.

## v0.4.1 — 2026-05-09

### Fixed

- `test_file_write` still asserted the old `/tmp/contao_write_*` upload path while the production code had long been uploading to `<contao_root>/var/bridge-uploads/`. Test-only change, no behaviour difference.

## v0.4.0 — 2026-05-09

### Changed

- **Package layout flattened**: `contao/agent-harness/cli_anything/contao/` becomes `contao_ai_cli/` at the repository root, and imports move from `cli_anything.contao.*` to `contao_ai_cli.*`. The inner `setup.py` and a stale inner `README.md` are gone. `cli_anything` was a multi-CMS harness concept that never got a second implementation, so the double `contao/` nesting was purely historical sediment.

Reinstall rather than upgrade:

```bash
pipx install --force git+https://github.com/webwerkwien/contao-ai-cli.git@v0.4.0
```

## v0.3.4 — 2026-05-09

### Fixed

- Defence in depth after v0.3.3: `encoding="utf-8"` pinned on all session JSON I/O and on the E2E subprocess calls, not just the three SSH paths. Also forward-compatible with PEP 686, which makes UTF-8 mode the default from Python 3.15.

## v0.3.3 — 2026-05-09

### Fixed

- **Silent data corruption in every list command.** `subprocess.run(text=True)` without `encoding=` uses the Windows locale default (cp1252), so the UTF-8 bytes of an umlaut arrived as two Latin-1 characters (`\xc3\xa4` → `Ã¤`). The row then ran one character longer than Symfony's separator line, every column right of the umlaut shifted left, and the last character of each cell was cut off. No crash, just wrong values — `event`, `news`, `page`, `member` and the rest were all affected. Fixed with `encoding="utf-8", errors="replace"` in `run`, `run_raw` and `scp_upload`; Symfony Console always writes UTF-8 regardless of the host locale.

A cloned record came back as *„Jährliche Konferen"*.

### Changed

- README rewritten in English only, with a consistent ecosystem table and a `bridge` section; the beta disclaimer now says what may shift.

## v0.3.2 — 2026-05-08

### Fixed

- `--session` accepts a bare session name (`--session my-site`), not just a full path.
- The closing tip line in `health` is ASCII-only — another cp1252 casualty on the Windows console.

## v0.3.1 — 2026-05-08

### Fixed

- Replaced the Unicode arrow in `health`'s "update available" branch with ASCII, which crashed under a Windows cp1252 console. Same root cause as the separator fix in v0.3.0 — one more symbol that had slipped through.

## v0.3.0 — 2026-05-08

### Added

- **`health`** — a read-only status check for all three components without forcing a reconnect: the installed CLI version against the latest GitHub release, `contao-ai-core-bundle` on the connected server against the latest stable on Packagist, and the configured bridge URL with a masked token. Until now these checks only ran on `connect`, so a long-running session never noticed a core-bundle update. Supports `--json` for agent consumption as well as text output.

## v0.2.0 — 2026-05-08

### Added

- **`bridge` command group** — calls the `contao-ai-backend-bundle` macro tools (`record_clone`, `record_rewrite`) over HTTPS instead of orchestrating CRUD over SSH and the console. Intended for bulk LLM jobs ("translate every news item in archive 5"), atomic container clones of a news archive, calendar, FAQ category or page tree, and generally anything where the agent would otherwise emit ten or more console calls in a row.
- `user update` accepts `--set` as an alias for `--field`.

## v0.1.1 — 2026-04-26

### Fixed

- `allow-plugins` is set before `composer require`/`update`, for Composer 2.2+ compatibility. (This is the write that v0.4.2 removed again for Managed Editions.)
- Self-update switched from `pip install --upgrade` to `pipx upgrade`. (This is the call that v0.4.3 replaced, having turned out to be a no-op on a tag-pinned installation.)
- `setup.py` added at the repository root so `pipx`/`pip` can install the package at all.
- Corrected the PHP escaping in the core-bundle version check, and skip the update check for `dev-*` versions instead of reporting a false positive.

### Added

- The CLI self-update check and the core-bundle install/update flow in `connect`.
- `CLAUDE.md` agent guide.

### Changed

- Installation instructions moved from `pip` to `pipx`, which places the scripts directory on `PATH` reliably on Windows where `pip` does not.

## v0.1.0 — 2026-04-24

First public release, MIT-licensed, as `contao-ai-cli` (previously `contao-cli-agent`, and before that `cli-anything-contao`).

### Added

- SSH backend wrapping `php bin/console` on a remote Contao 5 installation, with named sessions in `~/.contao-ai-cli/`.
- Command groups covering the Contao console surface: `page`, `article`, `content`, `news`, `event`, `faq`, `member`, `user`, `file`, `folder`, `template`, `comment`, `version`, `search`, `schema`, `backup`, `cache`, `layout`, `listing`, `form`, `mailer`, `messenger`, `newsletter`, `security`, `debug`.
- DCA-driven schema support: dynamic table discovery from the server cache, mandatory-field information fetched from the live server, field validation on create, and `schema resolve` for `__callback__` option lists.
- `table_parser` for turning Symfony Console table output into structured data.
- Detection of `contao-ai-core-bundle` on the target server, which gates the full CRUD commands, plus an offer to install it during `connect`.
