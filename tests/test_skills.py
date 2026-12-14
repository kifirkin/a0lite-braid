"""The copied skills: every SKILL.md in the plugin's skills folder reads the way a0lite reads it."""

import re
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / ".a0lite" / "plugins" / "braid" / "braid"


def frontmatter(text: str) -> dict[str, str]:
    """a0lite's reader: the `key: value` pairs between the `---` lines a markdown file starts with; indented lines continue a value."""
    found, key = {}, ""
    for line in text.split("---", 2)[1].splitlines() if text.startswith("---") else ():
        if line[:1].isspace() and key:
            found[key] += " " + line
        elif ":" in line:
            key, _, value = line.partition(":")
            found[key] = "" if re.fullmatch(r"\s*[>|][+-]?\s*", value) else value
    return {key.strip(): " ".join(value.split()).strip("\"'") for key, value in found.items()}


class Skills(unittest.TestCase):
    def skills(self):
        return sorted(PLUGIN.glob("skills/*/SKILL.md"))

    def test_every_skill_has_a_name_and_a_description(self):
        files = self.skills()
        self.assertTrue(files)
        for file in files:
            with self.subTest(skill=file.parent.name):
                meta = frontmatter(file.read_text(encoding="utf-8"))
                self.assertTrue(meta.get("name"), file)
                self.assertTrue(meta.get("description"), file)

    def test_a_skills_name_is_its_folder(self):
        for file in self.skills():
            with self.subTest(skill=file.parent.name):
                meta = frontmatter(file.read_text(encoding="utf-8"))
                self.assertEqual(meta.get("name"), file.parent.name, file)

    def test_only_skill_md_is_copied(self):
        for folder in PLUGIN.glob("skills/*"):
            with self.subTest(skill=folder.name):
                self.assertEqual([child.name for child in folder.iterdir()], ["SKILL.md"])


if __name__ == "__main__":
    unittest.main()
