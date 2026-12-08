"""Merging: merge-base, fast-forward, clean merges, conflicts, resolution."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _base import RepoTestCase

from mini_git import three_way_merge


class TestThreeWayMergeFunction(RepoTestCase):
    def test_non_overlapping_edits(self):
        base = "a\nb\nc\nd\ne\n"
        ours = "A\nb\nc\nd\ne\n"
        theirs = "a\nb\nc\nd\nE\n"
        result = three_way_merge(base, ours, theirs)
        self.assertFalse(result.has_conflict)
        self.assertEqual(result.text, "A\nb\nc\nd\nE\n")

    def test_identical_edits_do_not_conflict(self):
        result = three_way_merge("a\nb\n", "a\nB\n", "a\nB\n")
        self.assertFalse(result.has_conflict)
        self.assertEqual(result.text, "a\nB\n")

    def test_same_line_conflict_markers(self):
        result = three_way_merge("a\nb\nc\n", "a\nours\nc\n", "a\ntheirs\nc\n",
                                 ours_label="main", theirs_label="feature")
        self.assertTrue(result.has_conflict)
        self.assertEqual(result.conflict_count, 1)
        self.assertEqual(
            result.text,
            "a\n<<<<<<< main\nours\n=======\ntheirs\n>>>>>>> feature\nc\n",
        )

    def test_both_append_different_lines_conflicts(self):
        result = three_way_merge("a\n", "a\nours-line\n", "a\ntheirs-line\n")
        self.assertTrue(result.has_conflict)
        self.assertIn("<<<<<<< ours", result.text)
        self.assertIn(">>>>>>> theirs", result.text)

    def test_one_side_unchanged(self):
        result = three_way_merge("a\nb\n", "a\nb\n", "a\nB\nc\n")
        self.assertFalse(result.has_conflict)
        self.assertEqual(result.text, "a\nB\nc\n")


class TestRepositoryMerge(RepoTestCase):
    def _diverged(self):
        """main and feature both advance from a common base commit."""
        base = self.commit_file("shared.txt", "l1\nl2\nl3\nl4\nl5\n", "base")
        self.repo.checkout("feature", create=True)
        feature_tip = self.commit_file("shared.txt", "l1\nl2\nl3\nl4\nFEATURE\n",
                                       "feature edit")
        self.repo.checkout("main")
        main_tip = self.commit_file("shared.txt", "MAIN\nl2\nl3\nl4\nl5\n", "main edit")
        return base, main_tip, feature_tip

    def test_merge_base_of_diverged_branches(self):
        base, _, _ = self._diverged()
        self.assertEqual(self.repo.merge_base("main", "feature"), base)

    def test_merge_base_linear_history(self):
        c1 = self.commit_file("a.txt", "1\n", "one")
        c2 = self.commit_file("a.txt", "2\n", "two")
        self.assertEqual(self.repo.merge_base(c1, c2), c1)

    def test_fast_forward(self):
        self.commit_file("a.txt", "1\n", "one")
        self.repo.checkout("feature", create=True)
        tip = self.commit_file("a.txt", "2\n", "two on feature")
        self.repo.checkout("main")
        outcome = self.repo.merge("feature", timestamp=self.next_ts())
        self.assertEqual(outcome.kind, "fast-forward")
        self.assertEqual(outcome.commit, tip)
        self.assertEqual(self.read("a.txt"), "2\n")
        self.assertEqual(self.repo.head_commit(), tip)

    def test_up_to_date(self):
        self.commit_file("a.txt", "1\n", "one")
        self.repo.branch("feature")
        self.commit_file("a.txt", "2\n", "two")
        outcome = self.repo.merge("feature", timestamp=self.next_ts())
        self.assertEqual(outcome.kind, "up-to-date")

    def test_clean_merge_different_files(self):
        self.commit_file("a.txt", "a\n", "base")
        self.repo.checkout("feature", create=True)
        self.commit_file("b.txt", "b\n", "feature adds b")
        self.repo.checkout("main")
        self.commit_file("c.txt", "c\n", "main adds c")
        outcome = self.repo.merge("feature", timestamp=self.next_ts())
        self.assertEqual(outcome.kind, "merged")
        self.assertEqual(self.read("b.txt"), "b\n")
        self.assertEqual(self.read("c.txt"), "c\n")
        merge_commit = self.repo.read_commit(outcome.commit)
        self.assertEqual(len(merge_commit.parents), 2)
        self.assertTrue(self.repo.status().is_clean)

    def test_clean_merge_same_file_different_lines(self):
        self._diverged()
        outcome = self.repo.merge("feature", timestamp=self.next_ts())
        self.assertEqual(outcome.kind, "merged")
        self.assertEqual(self.read("shared.txt"), "MAIN\nl2\nl3\nl4\nFEATURE\n")

    def test_conflict_then_resolve_and_commit(self):
        self.commit_file("f.txt", "top\nmiddle\nbottom\n", "base")
        self.repo.checkout("feature", create=True)
        feature_tip = self.commit_file("f.txt", "top\nfeature middle\nbottom\n",
                                       "feature edit")
        self.repo.checkout("main")
        main_tip = self.commit_file("f.txt", "top\nmain middle\nbottom\n", "main edit")

        outcome = self.repo.merge("feature", timestamp=self.next_ts())
        self.assertEqual(outcome.kind, "conflict")
        self.assertEqual(outcome.conflicted, ["f.txt"])
        text = self.read("f.txt")
        self.assertIn("<<<<<<< main", text)
        self.assertIn("=======", text)
        self.assertIn(">>>>>>> feature", text)
        self.assertIn("main middle", text)
        self.assertIn("feature middle", text)
        self.assertEqual(self.repo.status().conflicted, ["f.txt"])
        # HEAD has not moved yet.
        self.assertEqual(self.repo.head_commit(), main_tip)

        # Resolve, stage, and commit: this completes the merge.
        self.write("f.txt", "top\nresolved middle\nbottom\n")
        self.repo.add("f.txt")
        self.assertEqual(self.repo.status().conflicted, [])
        merge_oid = self.repo.commit("Merge branch 'feature' (resolved)",
                                     timestamp=self.next_ts())
        merge_commit = self.repo.read_commit(merge_oid)
        self.assertEqual(merge_commit.parents, [main_tip, feature_tip])
        self.assertEqual(self.read("f.txt"), "top\nresolved middle\nbottom\n")
        self.assertTrue(self.repo.status().is_clean)
        # The merge is now up to date with feature.
        again = self.repo.merge("feature", timestamp=self.next_ts())
        self.assertEqual(again.kind, "up-to-date")

    def test_log_includes_both_sides_after_merge(self):
        self._diverged()
        self.repo.merge("feature", timestamp=self.next_ts())
        summaries = [c.summary for _, c in self.repo.log()]
        self.assertIn("feature edit", summaries)
        self.assertIn("main edit", summaries)
        self.assertIn("base", summaries)
        self.assertEqual(summaries[0], "Merge branch 'feature'")
