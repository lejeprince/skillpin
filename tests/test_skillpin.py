from __future__ import annotations

import unittest
from pathlib import Path

from skillpin import find_files, fix_text, is_pinned, scan_text

ROOT = Path(__file__).resolve().parents[1]
BAD = (ROOT / "tests/fixtures/bad/SKILL.md").read_text(encoding="utf-8")
GOOD = (ROOT / "tests/fixtures/good/SKILL.md").read_text(encoding="utf-8")


class TestIsPinned(unittest.TestCase):
    def test_unpinned(self) -> None:
        for spec in ("shadcn", "shadcn@latest", "shadcn@next", "@scope/tool"):
            with self.subTest(spec=spec):
                self.assertFalse(is_pinned(spec))

    def test_pinned(self) -> None:
        for spec in ("shadcn@1.2.3", "shadcn@^1.0", "shadcn@~2.1", "@scope/tool@3.0.0"):
            with self.subTest(spec=spec):
                self.assertTrue(is_pinned(spec))


class TestScan(unittest.TestCase):
    def test_bad_fixture_has_high_findings(self) -> None:
        findings = scan_text(BAD, "bad/SKILL.md", {})
        rules = {f.rule for f in findings}
        self.assertIn("load-time-execution", rules)
        self.assertIn("unpinned-package", rules)
        self.assertIn("remote-script", rules)
        self.assertIn("hardcoded-secret", rules)
        self.assertIn("broad-tools", rules)
        self.assertTrue(all(f.severity in {"HIGH", "MEDIUM"} for f in findings))

    def test_good_fixture_is_clean(self) -> None:
        self.assertEqual(scan_text(GOOD, "good/SKILL.md", {}), [])


class TestSuppression(unittest.TestCase):
    def test_inline_ignore(self) -> None:
        text = "npx tool@latest --help  <!-- skillpin-ignore: unpinned-package -->\n"
        self.assertEqual(scan_text(text, "ignored.md", {}), [])


class TestFiles(unittest.TestCase):
    def test_finds_mcp_config(self) -> None:
        files = find_files(ROOT / "tests/fixtures", include_mcp=True)
        names = {f.name for f in files}
        self.assertIn("SKILL.md", names)
        self.assertIn(".mcp.json", names)

    def test_mcp_unpinned_detected(self) -> None:
        text = (ROOT / "tests/fixtures/.mcp.json").read_text(encoding="utf-8")
        findings = scan_text(text, ".mcp.json", {})
        self.assertTrue(any(f.rule == "mcp-unpinned" for f in findings))


class TestFix(unittest.TestCase):
    def test_fix_uses_manifest(self) -> None:
        fixed, changes = fix_text("npx shadcn@latest info\n", {"shadcn": "1.2.3"})
        self.assertEqual(changes, 1)
        self.assertIn("shadcn@1.2.3", fixed)
        self.assertEqual(scan_text(fixed, "fixed.md", {}), [])

    def test_fix_respects_ignore(self) -> None:
        text = "npx tool@latest --help  <!-- skillpin-ignore: unpinned-package -->\n"
        fixed, changes = fix_text(text, {"tool": "1.0.0"})
        self.assertEqual(changes, 0)
        self.assertEqual(fixed, text)


if __name__ == "__main__":
    unittest.main()
