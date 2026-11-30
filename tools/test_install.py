"""Tests for tools/install_skills.py: per-agent target folders, backups, and the Copilot/Cursor gate note.
Run: python tools/test_install.py"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install_skills  # noqa: E402


class Targets(unittest.TestCase):
    def test_user_level_folders_match_each_vendors_docs(self):
        home = Path.home()
        self.assertEqual(install_skills.target_dir("copilot", None, None), home / ".copilot" / "skills")
        self.assertEqual(install_skills.target_dir("cursor", None, None), home / ".cursor" / "skills")
        self.assertEqual(install_skills.target_dir("claude", None, None), home / ".claude" / "skills")
        self.assertEqual(install_skills.target_dir("codex", None, None), home / ".agents" / "skills")

    def test_project_level_folders_match_each_vendors_docs(self):
        p = Path("/repo")
        self.assertEqual(install_skills.target_dir("copilot", p, None), p / ".github" / "skills")
        self.assertEqual(install_skills.target_dir("cursor", p, None), p / ".cursor" / "skills")

    def test_dest_wins_over_presets(self):
        self.assertEqual(install_skills.target_dir("cursor", Path("/repo"), Path("/x")), Path("/x"))


class Install(unittest.TestCase):
    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = install_skills.main([*args, "--no-probe"])
        return rc, out.getvalue()

    def test_cursor_project_install_copies_skills_and_prints_the_gate_note(self):
        with tempfile.TemporaryDirectory() as d:
            rc, out = self.run_main("--agent", "cursor", "--project", d)
            skills = Path(d) / ".cursor" / "skills"
            self.assertEqual(rc, 0)
            self.assertTrue((skills / "production-gates" / "SKILL.md").is_file())
            self.assertTrue((skills / "production-gates" / "scripts" / "gate.py").is_file())
            self.assertIn("no agentjig Stop hook", out)
            self.assertIn(str(skills / "production-gates" / "scripts" / "gate.py"), out)

    def test_copilot_gets_the_gate_note_too(self):
        with tempfile.TemporaryDirectory() as d:
            _, out = self.run_main("--agent", "copilot", "--project", d, "--dry-run")
            self.assertIn('starts with "READY:"', out)

    def test_claude_gets_no_gate_note_because_its_stop_hook_does_the_job(self):
        with tempfile.TemporaryDirectory() as d:
            _, out = self.run_main("--agent", "claude", "--project", d, "--dry-run")
            self.assertNotIn("no agentjig Stop hook", out)

    def test_existing_skill_is_backed_up_outside_the_skills_folder_never_deleted(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / ".cursor" / "skills" / "jig"
            old.mkdir(parents=True)
            (old / "SKILL.md").write_text("mine", encoding="utf-8")
            self.run_main("--agent", "cursor", "--project", d)
            backups = list((Path(d) / ".cursor" / ".agentjig-backups").rglob("SKILL.md"))
            self.assertEqual([b.read_text(encoding="utf-8") for b in backups], ["mine"])
            self.assertNotEqual((old / "SKILL.md").read_text(encoding="utf-8"), "mine")

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_main("--agent", "cursor", "--project", d, "--dry-run")
            self.assertFalse((Path(d) / ".cursor").exists())

    def test_dry_run_never_moves_an_existing_skill(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / ".cursor" / "skills" / "jig"
            old.mkdir(parents=True)
            (old / "SKILL.md").write_text("mine", encoding="utf-8")
            self.run_main("--agent", "cursor", "--project", d, "--dry-run")
            self.assertEqual((old / "SKILL.md").read_text(encoding="utf-8"), "mine")
            self.assertFalse((Path(d) / ".cursor" / ".agentjig-backups").exists())


if __name__ == "__main__":
    unittest.main()
