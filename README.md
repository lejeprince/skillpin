# skillpin

Find and pin unpinned CLI executions in AI agent skill files (`SKILL.md`).

Zero dependencies. Python 3.10+.

## Why

Agent skills can run shell commands when they load. A skill that says
`!`npx some-tool@latest ...`` executes an unpinned package at load time — a
supply-chain risk. Security scanners flag it, maintainers have to fix it, and
users get a scary warning. `skillpin` catches this **before** you publish,
and can rewrite commands to pinned versions from a manifest.

## Install

```bash
python -m pip install .
# or just run the single file:
python skillpin.py scan .
```

## Checks

| Rule | Severity | What it catches |
|---|---|---|
| `load-time-execution` | HIGH | `!`command`` directives that run when the skill loads |
| `unpinned-package` | HIGH | `npx`, `pnpm dlx`, `bunx`, `uvx` without a version |
| `remote-script` | HIGH | `curl ... \| bash`, `wget ... \| sh` |
| `hardcoded-secret` | HIGH | Sketched API keys / tokens |
| `broad-tools` | MEDIUM | `allowed-tools: Bash(*)` or `Bash(npx *)` |
| `mcp-unpinned` | HIGH | Unpinned `npx`/`pnpm`/`bunx` MCP server in `.mcp.json`, `mcp.json`, or `claude_desktop_config.json` |

Suppress a false positive on a single line:

```markdown
npx tool@latest --help  <!-- skillpin-ignore: unpinned-package -->
```

## Usage

```bash
# Scan a repo
skillpin scan .

# CI-friendly JSON
skillpin scan . --json

# Only fail on HIGH findings
skillpin scan . --min-severity HIGH

# Skip MCP config files
skillpin scan . --no-mcp

# Pin commands using a version manifest
cat > .skill-versions.json <<'JSON'
{"shadcn": "1.2.3", "some-tool": "0.9.1"}
JSON
skillpin scan . --versions .skill-versions.json --fix
```

Exit code is `1` when any HIGH finding remains (including after `--fix`), so
it works as a CI gate.

## GitHub Action

Copy `.github/workflows/skillpin.yml` into your repo, change the audit path
from `tests/fixtures/good` to `.`, and drop the repository-specific `Run tests`
step. The workflow installs the package and scans every `SKILL.md`.

## Development

```bash
python -m unittest discover -s tests -v
```

## Why this project

This was built after finding a real incident: a popular skill auto-ran
`npx shadcn@latest info --json` at load time, which triggered a critical
supply-chain warning in a public security audit. Existing tools *detect*
the problem; `skillpin` also **fixes** it with a version manifest and a
drop-in CI gate.

MIT licensed.
