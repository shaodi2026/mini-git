"""Commit history: chains, log ordering, empty-repository handling."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _base import RepoTestCase

from mini_git import MiniGitError, NothingToCommit


class TestEmptyRepository(RepoTestCase):
    def test_fresh_repo_state(self):
        self.assertIsNone(self.repo.head_commit())
        self.assertEqual(self.repo.current_branch(), "main")
        self.assertEqual(self.repo.log(), [])
        self.assertEqual(self.repo.branches(), [])
        self.assertTrue(self.repo.status().is_clean)

    def test_branch_before_first_commit_fails(self):
        with self.assertRaises(MiniGitError):
            self.repo.branch("too-early")

    def test_initial_commit_has_no_parent(self):
        oid = self.commit_file("a.txt", "one\n", "initial")
        commit = self.repo.read_commit(oid)
        self.assertEqual(commit.parents, [])
        self.assertEqual(self.repo.head_commit(), oid)


class TestHistoryChain(RepoTestCase):
    def test_parent_chain(self):
        c1 = self.commit_file("a.txt", "one\n", "first")
        c2 = self.commit_file("a.txt", "two\n", "second")
        c3 = self.commit_file("b.txt", "bee\n", "third")
        self.assertEqual(self.repo.read_commit(c2).parents, [c1])
        self.assertEqual(self.repo.read_commit(c3).parents, [c2])

    def test_log_newest_first(self):
        self.commit_file("a.txt", "one\n", "first")
        self.commit_file("a.txt", "two\n", "second")
        self.commit_file("a.txt", "three\n", "third")
        summaries = [c.summary for _, c in self.repo.log()]
        self.assertEqual(summaries, ["third", "second", "first"])

    def test_log_from_older_commit(self):
        c1 = self.commit_file("a.txt", "one\n", "first")
        self.commit_file("a.txt", "two\n", "second")
        log = self.repo.log(start=c1)
        self.assertEqual([c.summary for _, c in log], ["first"])

    def test_each_commit_tree_reflects_its_snapshot(self):
        c1 = self.commit_file("a.txt", "one\n", "first")
        c2 = self.commit_file("a.txt", "two\n", "second")
        map1 = self.repo.commit_tree_map(c1)
        map2 = self.repo.commit_tree_map(c2)
        self.assertEqual(self.repo.read_blob(map1["a.txt"]).data, b"one\n")
        self.assertEqual(self.repo.read_blob(map2["a.txt"]).data, b"two\n")

    def test_empty_commit_rejected(self):
        self.commit_file("a.txt", "one\n", "first")
        with self.assertRaises(NothingToCommit):
            self.repo.commit("nothing changed", timestamp=self.next_ts())

    def test_allow_empty_commit(self):
        self.commit_file("a.txt", "one\n", "first")
        oid = self.repo.commit("empty on purpose", timestamp=self.next_ts(),
                               allow_empty=True)
        self.assertEqual(self.repo.read_commit(oid).summary, "empty on purpose")

    def test_staged_deletion_commits(self):
        self.commit_file("a.txt", "one\n", "first")
        self.commit_file("b.txt", "bee\n", "second")
        self.repo.remove("b.txt")
        c3 = self.repo.commit("remove b", timestamp=self.next_ts())
        self.assertEqual(list(self.repo.commit_tree_map(c3)), ["a.txt"])
        self.assertFalse((self.root / "b.txt").exists())

    def test_add_of_deleted_tracked_file_stages_deletion(self):
        self.commit_file("a.txt", "one\n", "first")
        (self.root / "a.txt").unlink()
        self.repo.add("a.txt")
        self.assertEqual(self.repo.status().staged_deleted, ["a.txt"])
