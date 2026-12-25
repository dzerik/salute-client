# Contributing to salute-client

Use Python 3.11 or later and [uv](https://docs.astral.sh/uv/). Install all
optional dependencies before running the checks from the repository root.

```bash
uv sync --locked --all-extras
uv run --locked --all-extras ruff check .
uv run --locked --all-extras ruff format --check .
uv run --locked --all-extras mypy
uv run --locked --all-extras coverage run -m pytest -q
uv run --locked --all-extras coverage report
package="$(mktemp -d)"
git archive HEAD src/salute_client pyproject.toml README.md LICENSE LICENSE.sboom LEGAL.md | tar -x -C "$package"
uv build "$package" --out-dir "$PWD/dist"
uvx twine check --strict dist/*
```

Keep each feature usable with its own extra. Include `uv.lock` with dependency
changes. Use synthetic responses and fake transports in tests so they run
without an account or a speaker.

Explain the change in your pull request, include regression tests and update
the README and changelog for user-facing changes. For breaking changes, describe
how existing users can migrate. Submit only code you can share under the
[project license](LEGAL.md).

Remove account data, credentials, device addresses and signed URLs from
examples and logs. Report vulnerabilities [privately](SECURITY.md).
