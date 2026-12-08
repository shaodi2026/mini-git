"""Random operation sequences: the repository must stay consistent.

After a seeded random sequence of writes, adds, commits, branches,
checkouts, and merges, every ref must resolve, every reachable object
must exist and parse, every tree entry must point at a real object, and
the index must only reference existing blobs.
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _base import RepoTestCase

from mini_git import MiniGitError, NothingToCommit

FILES = ["a.txt", "b.txt", "dir/c.txt", "dir/d.txt", "notes/e.txt"]


class TestRandomOps(RepoTestCase):
    def assert_consistent(self):
        repo = self.repo
        # Every ref resolves to a parseable commit.
        reachable_commits = set()
        for branch in repo.branches():
            oid = repo.resolve(branch)
            commit = repo.read_commit(oid)
            reachable_commits.add(oid)
            self.assertTrue(repo.object_exists(commit.tree))
        head = repo.head_commit()
        if head is not None:
            self.assertIn(head, reachable_commits)

        # Walk every reachable commit: parents exist, trees and blobs parse.
        seen_commits = set()
        stack = list(reachable_commits)
        while stack:
            oid = stack.pop()
            if oid in seen_commits:
                continue
            seen_commits.add(oid)
            commit = repo.read_commit(oid)
            for parent in commit.parents:
                self.assertTrue(repo.object_exists(parent), f"missing parent {parent}")
                stack.append(parent)
            for path, blob_oid in repo.commit_tree_map(oid).items():
                blob = repo.read_blob(blob_oid)
                self.assertIsInstance(blob.data, bytes, path)

        # The index only references existing blobs.
        for path, entry in repo.index.items():
            self.assertTrue(repo.object_exists(entry["sha"]), path)

        # status() must not crash and log() must cover HEAD's history.
        repo.status()
        if head is not None:
            logged = {oid for oid, _ in repo.log()}
            self.assertIn(head, logged)
            for oid in logged:
                repo.read_commit(oid)

    def _run_sequence(self, seed: int, steps: int = 120):
        rng = random.Random(seed)
        self.commit_file("a.txt", "seed\n", "seed commit")
        branch_counter = 0
        for step in range(steps):
            action = rng.choice(
                ["write_commit", "write_commit", "branch", "checkout", "merge", "delete"]
            )
            try:
                if action == "write_commit":
                    name = rng.choice(FILES)
                    self.write(name, f"seed={seed} step={step}\n" * rng.randrange(1, 4))
                    self.repo.add(name)
                    self.repo.commit(f"step {step}", timestamp=self.next_ts())
                elif action == "branch":
                    branch_counter += 1
                    self.repo.branch(f"branch-{branch_counter}")
                elif action == "checkout":
                    target = rng.choice(self.repo.branches())
                    self.repo.checkout(target)
                elif action == "merge":
                    others = [b for b in self.repo.branches()
                              if b != self.repo.current_branch()]
                    if others:
                        outcome = self.repo.merge(rng.choice(others),
                                                  timestamp=self.next_ts())
                        if outcome.kind == "conflict":
                            for path in outcome.conflicted:
                                self.write(path, f"resolved at step {step}\n")
                                self.repo.add(path)
                            self.repo.commit(f"resolve step {step}",
                                             timestamp=self.next_ts())
                elif action == "delete":
                    tracked = list(self.repo.index)
                    if tracked:
                        victim = rng.choice(tracked)
                        self.repo.remove(victim)
                        self.repo.commit(f"delete {victim} step {step}",
                                         timestamp=self.next_ts())
            except NothingToCommit:
                pass
            if step % 20 == 0:
                self.assert_consistent()
        self.assert_consistent()
        return branch_counter

    def test_random_sequence_seed_1(self):
        self._run_sequence(seed=1)

    def test_random_sequence_seed_42(self):
        self._run_sequence(seed=42)

    def test_random_sequence_seed_20261208(self):
        branches = self._run_sequence(seed=20261208, steps=80)
        self.assertGreaterEqual(branches, 1)
        self.assertGreater(len(self.repo.log()), 5)
