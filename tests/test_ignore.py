""".gitignore matching: wildcards, directory rules, negation, anchoring."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _base import RepoTestCase

from mini_git import IgnoreRules, MiniGitError


def rules(text):
    return IgnoreRules.from_text(text)


class TestIgnoreMatching(unittest.TestCase):
    def test_wildcard_matches_basename_at_any_depth(self):
        r = rules("*.log\n")
        self.assertTrue(r.is_ignored("debug.log"))
        self.assertTrue(r.is_ignored("a/b/debug.log"))
        self.assertFalse(r.is_ignored("debug.txt"))
        self.assertFalse(r.is_ignored("log.txt"))

    def test_question_mark_and_character_class(self):
        r = rules("file?.txt\n[abc].md\n")
        self.assertTrue(r.is_ignored("file1.txt"))
        self.assertFalse(r.is_ignored("file12.txt"))
        self.assertTrue(r.is_ignored("b.md"))
        self.assertFalse(r.is_ignored("d.md"))

    def test_directory_rule_covers_contents(self):
        r = rules("build/\n")
        self.assertTrue(r.is_ignored("build", is_dir=True))
        self.assertTrue(r.is_ignored("build/out.o"))
        self.assertTrue(r.is_ignored("src/build/out.o"))
        self.assertFalse(r.is_ignored("build.txt"))
        self.assertFalse(r.is_ignored("build", is_dir=False))

    def test_negation_reincludes(self):
        r = rules("*.log\n!important.log\n")
        self.assertTrue(r.is_ignored("debug.log"))
        self.assertFalse(r.is_ignored("important.log"))
        self.assertFalse(r.is_ignored("a/important.log"))

    def test_last_matching_rule_wins(self):
        r = rules("!keep.log\n*.log\n")
        self.assertTrue(r.is_ignored("keep.log"))

    def test_anchored_pattern(self):
        r = rules("/root-only.txt\n")
        self.assertTrue(r.is_ignored("root-only.txt"))
        self.assertFalse(r.is_ignored("sub/root-only.txt"))

    def test_pattern_with_slash_is_anchored(self):
        r = rules("docs/*.md\n")
        self.assertTrue(r.is_ignored("docs/readme.md"))
        self.assertFalse(r.is_ignored("docs/sub/readme.md"))
        self.assertFalse(r.is_ignored("other/docs/readme.md"))

    def test_double_star(self):
        r = rules("**/temp/**\nassets/**/icon.png\n")
        self.assertTrue(r.is_ignored("a/temp/b/c.txt"))
        self.assertTrue(r.is_ignored("temp/x.txt"))
        self.assertTrue(r.is_ignored("assets/icon.png"))
        self.assertTrue(r.is_ignored("assets/a/b/icon.png"))
        self.assertFalse(r.is_ignored("assets/a/b/other.png"))

    def test_comments_and_blank_lines(self):
        r = rules("# a comment\n\n*.tmp\n")
        self.assertTrue(r.is_ignored("x.tmp"))
        self.assertFalse(r.is_ignored("# a comment"))

    def test_no_rules_ignores_nothing(self):
        self.assertFalse(rules("").is_ignored("anything.txt"))


class TestIgnoreInRepository(RepoTestCase):
    def test_add_ignored_file_requires_force(self):
        self.commit_file(".gitignore", "*.log\n", "rules")
        self.write("debug.log", "noise\n")
        with self.assertRaises(MiniGitError):
            self.repo.add("debug.log")
        self.repo.add("debug.log", force=True)
        self.assertIn("debug.log", self.repo.index)

    def test_add_all_skips_ignored(self):
        self.commit_file(".gitignore", "build/\n*.log\n", "rules")
        self.write("build/out.o", "obj\n")
        self.write("debug.log", "noise\n")
        self.write("main.txt", "code\n")
        staged = self.repo.add_all()
        self.assertEqual(staged, ["main.txt"])

    def test_tracked_file_is_never_ignored(self):
        self.commit_file("keep.log", "tracked\n", "track it first")
        self.commit_file(".gitignore", "*.log\n", "rules after")
        self.write("keep.log", "changed\n")
        st = self.repo.status()
        self.assertEqual(st.unstaged_modified, ["keep.log"])
        self.assertEqual(st.untracked, [])
