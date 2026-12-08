"""Branches, HEAD, and checkout semantics."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _base import RepoTestCase

from mini_git import MiniGitError


class TestBranch(RepoTestCase):
    def test_create_and_list(self):
        self.commit_file("a.txt", "one\n", "first")
        self.repo.branch("feature")
        self.assertEqual(self.repo.branches(), ["feature", "main"])
        self.assertEqual(self.repo.resolve("feature"), self.repo.head_commit())

    def test_duplicate_branch_rejected(self):
        self.commit_file("a.txt", "one\n", "first")
        self.repo.branch("feature")
        with self.assertRaises(MiniGitError):
            self.repo.branch("feature")

    def test_head_is_symbolic_ref(self):
        self.commit_file("a.txt", "one\n", "first")
        head = (self.repo.git_dir / "HEAD").read_text(encoding="utf-8")
        self.assertEqual(head, "ref: refs/heads/main\n")
        ref = (self.repo.git_dir / "refs" / "heads" / "main").read_text(encoding="utf-8")
        self.assertEqual(ref.strip(), self.repo.head_commit())

    def test_checkout_updates_worktree_and_index(self):
        self.commit_file("a.txt", "main version\n", "first")
        self.repo.checkout("feature", create=True)
        self.commit_file("a.txt", "feature version\n", "feature change")
        self.commit_file("only-feature.txt", "feat\n", "feature file")

        self.repo.checkout("main")
        self.assertEqual(self.repo.current_branch(), "main")
        self.assertEqual(self.read("a.txt"), "main version\n")
        self.assertFalse((self.root / "only-feature.txt").exists())
        self.assertTrue(self.repo.status().is_clean)

        self.repo.checkout("feature")
        self.assertEqual(self.read("a.txt"), "feature version\n")
        self.assertEqual(self.read("only-feature.txt"), "feat\n")
        self.assertTrue(self.repo.status().is_clean)

    def test_checkout_preserves_untracked_files(self):
        self.commit_file("a.txt", "one\n", "first")
        self.repo.branch("other")
        self.write("scratch.txt", "do not touch\n")
        self.repo.checkout("other")
        self.assertEqual(self.read("scratch.txt"), "do not touch\n")

    def test_checkout_refuses_dirty_tracked_files(self):
        self.commit_file("a.txt", "one\n", "first")
        self.repo.branch("other")
        self.write("a.txt", "dirty\n")
        with self.assertRaises(MiniGitError):
            self.repo.checkout("other")

    def test_checkout_unknown_branch_fails(self):
        self.commit_file("a.txt", "one\n", "first")
        with self.assertRaises(MiniGitError):
            self.repo.checkout("nope")

    def test_commits_advance_only_current_branch(self):
        c1 = self.commit_file("a.txt", "one\n", "first")
        self.repo.branch("side")
        c2 = self.commit_file("a.txt", "two\n", "second on main")
        self.assertEqual(self.repo.resolve("side"), c1)
        self.assertEqual(self.repo.resolve("main"), c2)
        self.assertEqual(self.repo.resolve("HEAD"), c2)
