# Launch post

One line in a skill file triggered a CRITICAL supply-chain warning.

A popular agent skill auto-ran `npx shadcn@latest info --json` at load time — an unpinned package, executed before any human could review it. A public security audit flagged it as malware/supply-chain risk, and the maintainer had to patch the skill.

I built **skillpin** so this gets caught before you publish.

- Flags load-time pre-execution directives and unpinned `npx` / `pnpm dlx` / `bunx` / `uvx` calls in `SKILL.md`
- **Rewrites them** from a version manifest with `--fix` (detectors stop at "found it")
- Scans MCP configs too (`.mcp.json`, `mcp.json`, `claude_desktop_config.json`)
- JSON output, inline suppression, severity threshold, and a GitHub Action that fails CI on HIGH findings
- Zero dependencies, Python 3.10+

```bash
pip install skillpin
skillpin scan .
```

Repo: https://github.com/lejeprince/skillpin
PyPI: https://pypi.org/project/skillpin/

If you publish agent skills, I'd love to know whether this catches real issues — and what it misses. Feedback and PRs welcome.

#opensource #agentskills #security #supplychain #python
