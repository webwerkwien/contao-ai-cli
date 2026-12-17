# Contributing

Thank you for your interest in contao-ai-cli.

## Reporting a bug or suggesting a change

Open an [issue](https://github.com/webwerkwien/contao-ai-cli/issues/new/choose). For a bug, please include the
version of the CLI (`contao-ai-cli --version`), Python and the operating system, the Contao and
contao-ai-core-bundle versions on the site, and the steps that lead to the problem.

Do not report security issues in a public issue. Use [private vulnerability
reporting](https://github.com/webwerkwien/contao-ai-cli/security/advisories/new) instead.

## Pull requests

Pull requests are welcome **after we have agreed on the change in an issue**:

1. Open an issue that describes the problem and the change you have in mind.
2. Wait until the issue carries the label `pr welcome`. We may also answer that we will make the change ourselves or
   that we would solve it differently.
3. Open the pull request and refer to the issue (`Fixes #123`).

Pull requests without such an issue are closed with a short note, so that nobody does work that cannot be merged.

## What a contribution needs

- Python as required in `setup.py` (`python_requires`)
- `GUIDE.md` is part of the product: it ships with the package and is what `contao-ai-cli guide` prints. If what a
  command answers changes, change `GUIDE.md` in the same commit — the tests check the command tree, not the answers
- For a bug fix, a test that fails without the fix; tests for every change. The whole suite must be green:

  ```bash
  python -m pytest -q
  ```

- Code, comments and commit messages in English; neutral example data (`example.com`), nothing from real sites
- A short note in the pull request on what changes for users of the CLI; the CHANGELOG entry is written at release

## Licence

By contributing, you agree that your contribution is licensed under the [MIT licence](LICENSE) of this project.
