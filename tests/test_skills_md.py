import tempfile
import unittest
from pathlib import Path

from pruefstand.skills_md import Skill, SkillError, load_skill_md, load_skills


class SkillsMdTests(unittest.TestCase):
    def test_missing_frontmatter_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            p = Path(tmp_dir) / "SKILL.md"
            p.write_text("# My Skill\nNo frontmatter here.\n", encoding="utf-8")
            with self.assertRaises(SkillError):
                load_skill_md(p)

    def test_missing_name_or_description_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            p = Path(tmp_dir) / "SKILL.md"
            p.write_text(
                "---\nname: my-skill\n---\nBody without description.\n",
                encoding="utf-8",
            )
            with self.assertRaises(SkillError):
                load_skill_md(p)

    def test_valid_skill_parsed(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            p = Path(tmp_dir) / "SKILL.md"
            p.write_text(
                "---\n"
                "name: security-review\n"
                "description: Enforces strict secret scrubbing\n"
                "---\n"
                "## Rules\nNever output raw secrets.\n",
                encoding="utf-8",
            )
            skill = load_skill_md(p)
            self.assertEqual(skill.name, "security-review")
            self.assertEqual(skill.description, "Enforces strict secret scrubbing")
            self.assertIn("Never output raw secrets.", skill.body)

    def test_total_skills_token_budget_truncates_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            p1 = Path(tmp_dir) / "skill1.md"
            p1.write_text(
                "---\nname: skill1\ndescription: First skill\n---\n" + ("word " * 500),
                encoding="utf-8",
            )
            p2 = Path(tmp_dir) / "skill2.md"
            p2.write_text(
                "---\nname: skill2\ndescription: Second skill\n---\n" + ("word " * 500),
                encoding="utf-8",
            )

            # Restrict budget to 300 tokens
            skills, warnings = load_skills([p1, p2], max_skills_tokens=300)
            self.assertTrue(len(warnings) > 0)
            self.assertTrue(any("truncated" in w.lower() or "budget" in w.lower() for w in warnings))
