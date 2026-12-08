"""Working-tree status: untracked / modified / staged / deleted."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _base import RepoTestCase


class TestStatus(RepoTestCase):
    def test_clean_after_commit(self):
        self.commit_file("a.txt", "one\n", "first")
        self.assertTrue(self.repo.status().is_clean)

    def test_untracked(self):
        self.commit_file("a.txt", "one\n", "first")
        self.write("new.txt", "new\n")
        st = self.repo.status()
        self.assertEqual(st.untracked, ["new.txt"])
        self.assertEqual(st.staged, [])

    def test_staged_new(self):
        self.write("new.txt", "new\n")
        self.repo.add("new.txt")
        st = self.repo.status()
        self.assertEqual(st.staged_new, ["new.txt"])
        self.assertEqual(st.untracked, [])

    def test_unstaged_modification(self):
        self.commit_file("a.txt", "one\n", "first")
        self.write("a.txt", "changed\n")
        st = self.repo.status()
        self.assertEqual(st.unstaged_modified, ["a.txt"])
        self.assertEqual(st.staged_modified, [])

    def test_staged_modification(self):
        self.commit_file("a.txt", "one\n", "first")
        self.write("a.txt", "changed\n")
        self.repo.add("a.txt")
        st = self.repo.status()
        self.assertEqual(st.staged_modified, ["a.txt"])
        self.assertEqual(st.unstaged_modified, [])

    def test_staged_then_modified_again(self):
        self.commit_file("a.txt", "one\n", "first")
        self.write("a.txt", "second\n")
        self.repo.add("a.txt")
        self.write("a.txt", "third\n")
        st = self.repo.status()
        self.assertEqual(st.staged_modified, ["a.txt"])
        self.assertEqual(st.unstaged_modified, ["a.txt"])
        self.assertEqual(st.modified, ["a.txt"])

    def test_unstaged_deletion(self):
        self.commit_file("a.txt", "one\n", "first")
        (self.root / "a.txt").unlink()
        st = self.repo.status()
        self.assertEqual(st.unstaged_deleted, ["a.txt"])
        self.assertEqual(st.staged_deleted, [])

    def test_staged_deletion(self):
        self.commit_file("a.txt", "one\n", "first")
        self.repo.remove("a.txt")
        st = self.repo.status()
        self.assertEqual(st.staged_deleted, ["a.txt"])
        self.assertEqual(st.deleted, ["a.txt"])

    def test_ignored_files_are_not_untracked(self):
        self.commit_file(".gitignore", "*.log\n", "ignore rules")
        self.write("debug.log", "noise\n")
        self.write("real.txt", "real\n")
        st = self.repo.status()
        self.assertEqual(st.untracked, ["real.txt"])

    def test_diff_unstaged_and_staged(self):
        self.commit_file("a.txt", "one\ntwo\n", "first")
        self.write("a.txt", "one\nTWO\n")
        unstaged = self.repo.diff()
        self.assertIn("-two", unstaged)
        self.assertIn("+TWO", unstaged)
        self.assertEqual(self.repo.diff(staged=True), "")
        self.repo.add("a.txt")
        self.assertEqual(self.repo.diff(), "")
        staged = self.repo.diff(staged=True)
        self.assertIn("-two", staged)
        self.assertIn("+TWO", staged)
