#!/usr/bin/env python3
"""skillpin - find and pin unpinned CLI executions in agent skill files.

Zero dependencies. Python 3.10+.

Usage:
    python skillpin.py scan PATH [--json] [--fix] [--versions FILE]
                             [--min-severity HIGH|MEDIUM|LOW|INFO]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "INFO": 3}

# A load-time pre-execution directive: !`command`
PREEXEC_RE = re.compile(r"!\s*`([^`]+)`")

# Package runners with no pinned version.
UNPINNED_RE = re.compile(
    r"\b(?:npx|pnpm\s+dlx|bunx(?:\s+--bun)?|uvx)\s+"
    r"(@?[a-zA-Z0-9][\w./@-]*?)"
    r"(?=\s|$|[\"'`;|&])"
)

# Version specs that count as pinned: @1.2.3, @^1, @~1, @>=1, @<2, git refs.
PINNED_RE = re.compile(r"@(?:v?\d|[~^><=]|latest|canary|next|beta|rc|dev|git|github:)")

# Remote script piped into a shell.
PIPE_SHELL_RE = re.compile(r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:ba)?sh\b")

# Broad tool permissions: a whole-shell grant, or a bare runner with a wildcard.
BROAD_TOOLS_RE = re.compile(
    r"^allowed-tools:.*Bash\(\s*(?:\*|(?:npx|pnpm|bunx|uvx|curl|wget)\s+\*)\s*\)",
    re.MULTILINE,
)

# Hardcoded secret-like values.
SECRET_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[A-Z0-9]{16})\b"
)

# MCP config: command and args live on different lines in JSON.
MCP_SERVER_RE = re.compile(
    r'"command"\s*:\s*"(npx|pnpm|bunx|uvx)"([\s\S]{0,300}?)"args"\s*:\s*\[([^\]]*)\]'
)

# Suppression comment: <!-- skillpin-ignore: unpinned-package -->
IGNORE_RE = re.compile(r"<!--\s*skillpin-ignore:\s*([a-z-]+)\s*-->")

MCP_FILENAMES = {"mcp.json", "claude_desktop_config.json"}
MCP_HIDDEN = {".mcp.json"}


@dataclass
class Finding:
    file: str
    line: int
    severity: str
    rule: str
    message: str
    snippet: str


def is_pinned(spec: str) -> bool:
    """Return True when a package reference carries an explicit version."""
    if "@" not in spec:
        return False
    tail = spec.split("@", 1)[1]
    if tail in {"latest", "canary", "next", "beta", "rc", "dev"}:
        return False
    if PINNED_RE.search(spec):
        return True
    return bool(re.match(r"^v?\d", tail))


def scan_text(text: str, filename: str, versions: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    lines = text.splitlines()

    def add(line: int, severity: str, rule: str, message: str, snippet: str) -> None:
        ignored = {m.group(1) for m in IGNORE_RE.finditer(lines[line - 1])}
        if rule in ignored:
            return
        findings.append(
            Finding(file=filename, line=line, severity=severity,
                    rule=rule, message=message, snippet=snippet)
        )

    for idx, line in enumerate(lines, start=1):
        for match in PREEXEC_RE.finditer(line):
            cmd = match.group(1).strip()
            add(idx, "HIGH", "load-time-execution",
                f"Load-time pre-execution directive runs: {cmd[:80]}", line.strip())

        for match in UNPINNED_RE.finditer(line):
            runner = match.group(0).split()[0]
            package = match.group(1)
            if is_pinned(package):
                continue
            base = package.split("@", 1)[0]
            pinned = versions.get(base)
            hint = f" pin to {pinned}" if pinned else " add an explicit version"
            add(idx, "HIGH", "unpinned-package",
                f"{runner} {package} is unpinned ({hint})", line.strip())

        if PIPE_SHELL_RE.search(line):
            add(idx, "HIGH", "remote-script",
                "Remote content piped into a shell", line.strip())

        if SECRET_RE.search(line):
            add(idx, "HIGH", "hardcoded-secret",
                "Possible hardcoded credential", "<redacted>")

    for idx, line in enumerate(lines, start=1):
        if BROAD_TOOLS_RE.match(line):
            add(idx, "MEDIUM", "broad-tools",
                "allowed-tools grants wildcard Bash access", line.strip())

    if filename.endswith(".json"):
        for match in MCP_SERVER_RE.finditer(text):
            runner = match.group(1)
            args = match.group(3)
            candidates = [a for a in re.findall(r'"([^"]+)"', args) if not a.startswith("-")]
            if not candidates:
                continue
            package = candidates[0]
            if is_pinned(package):
                continue
            line_no = text.count("\n", 0, match.start()) + 1
            pinned = versions.get(package.split("@", 1)[0])
            hint = f" pin to {pinned}" if pinned else " add an explicit version"
            add(line_no, "HIGH", "mcp-unpinned",
                f"MCP server {runner} {package} is unpinned ({hint})",
                f'"command": "{runner}" ... "args": [..."{package}"...]')

    return findings


def fix_text(text: str, versions: dict[str, str]) -> tuple[str, int]:
    """Rewrite unpinned runner invocations using the version manifest."""
    changes = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal changes
        whole = match.group(0)
        package = match.group(1)
        if is_pinned(package) or IGNORE_RE.search(match.string):
            return whole
        base = package.split("@", 1)[0]
        pinned = versions.get(base)
        if not pinned:
            return whole
        changes += 1
        return whole.replace(package, f"{base}@{pinned}", 1)

    return UNPINNED_RE.sub(replace, text), changes


def find_files(path: Path, include_mcp: bool) -> list[Path]:
    if path.is_file():
        return [path]
    found = sorted(path.rglob("SKILL.md"))
    if include_mcp:
        for candidate in sorted(path.rglob("*.json")):
            if candidate.name in MCP_FILENAMES or candidate.name in MCP_HIDDEN:
                found.append(candidate)
    return sorted(set(found), key=str)


def load_versions(path: Path | None) -> dict[str, str]:
    if not path or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("version manifest must be a JSON object")
    return {str(k): str(v) for k, v in data.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="scan skill and MCP files")
    scan.add_argument("path", type=Path)
    scan.add_argument("--json", action="store_true", help="emit JSON")
    scan.add_argument("--versions", type=Path, help="JSON map of package -> version")
    scan.add_argument("--fix", action="store_true", help="rewrite files using --versions")
    scan.add_argument(
        "--min-severity", default="INFO", choices=list(SEVERITY_ORDER),
        help="only report findings at or above this severity (default: INFO)",
    )
    scan.add_argument(
        "--no-mcp", action="store_true", help="do not scan MCP config files",
    )
    args = parser.parse_args()

    try:
        versions = load_versions(args.versions)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    files = find_files(args.path, include_mcp=not args.no_mcp)
    if not files:
        print(f"No skill or MCP files found under {args.path}", file=sys.stderr)
        return 2

    all_findings: list[Finding] = []
    fixed = 0
    floor = SEVERITY_ORDER[args.min_severity]
    for file in files:
        text = file.read_text(encoding="utf-8")
        rel = str(file)
        if args.fix:
            new_text, changes = fix_text(text, versions)
            if changes:
                file.write_text(new_text, encoding="utf-8")
                fixed += changes
                text = new_text
        all_findings.extend(
            f for f in scan_text(text, rel, versions)
            if SEVERITY_ORDER[f.severity] <= floor
        )

    all_findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.file, f.line))

    if args.json:
        print(json.dumps([asdict(f) for f in all_findings], indent=2))
    elif all_findings:
        for finding in all_findings:
            print(f"{finding.severity:6} {finding.file}:{finding.line} "
                  f"[{finding.rule}] {finding.message}")
    else:
        print(f"OK: no issues in {len(files)} file(s)")

    if args.fix:
        print(f"Pinned {fixed} command(s)", file=sys.stderr)

    return 1 if any(f.severity == "HIGH" for f in all_findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
