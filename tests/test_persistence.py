"""Persistence: reopening a repository preserves index, refs, and history."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _base import RepoTestCase

from mini_git import Repository


class TestPersistence(RepoTestCase):
    def reopen(self) -> Repository:
        return Repository(self.root)

    def test_history_and_branches_survive_reopen(self):
        c1 = self.commit_file("a.txt", "one\n", "first")
        self.repo.branch("feature")
        c2 = self.commit_file("a.txt", "two\n", "second")

        repo = self.reopen()
        self.assertEqual(repo.head_commit(), c2)
        self.assertEqual(repo.current_branch(), "main")
        self.assertEqual(repo.resolve("feature"), c1)
        self.assertEqual([c.summary for _, c in repo.log()], ["second", "first"])
        self.assertTrue(repo.status().is_clean)

    def test_staged_index_survives_reopen(self):
        self.commit_file("a.txt", "one\n", "first")
        self.write("a.txt", "two\n")
        self.write("b.txt", "new\n")
        self.repo.add("a.txt")
        self.repo.add("b.txt")

        repo = self.reopen()
        st = repo.status()
        self.assertEqual(st.staged_modified, ["a.txt"])
        self.assertEqual(st.staged_new, ["b.txt"])
        oid = repo.commit("committed after reopen", timestamp=self.next_ts())
        self.assertEqual(sorted(repo.commit_tree_map(oid)), ["a.txt", "b.txt"])

    def test_unstaged_changes_seen_after_reopen(self):
        self.commit_file("a.txt", "one\n", "first")
        self.write("a.txt", "changed but not staged\n")
        repo = self.reopen()
        self.assertEqual(repo.status().unstaged_modified, ["a.txt"])

    def test_checkout_after_reopen(self):
        self.commit_file("a.txt", "main\n", "first")
        self.repo.checkout("feature", create=True)
        self.commit_file("a.txt", "feature\n", "feature change")

        repo = self.reopen()
        self.assertEqual(repo.current_branch(), "feature")
        repo.checkout("main")
        self.assertEqual(self.read("a.txt"), "main\n")

    def test_is_repository(self):
        self.assertTrue(Repository.is_repository(self.root))
        self.assertFalse(Repository.is_repository(self.root / "nope"))

    def test_author_config_survives_reopen(self):
        repo = self.reopen()
        self.assertEqual(repo.author_name, "Test Author")
        self.assertEqual(repo.author_email, "test@example.com")
