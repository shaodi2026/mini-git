"""Myers diff correctness: known cases, rebuild verification, and a
comparison against difflib's (non-minimal) edit distance on random texts."""

import difflib
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_git import apply_ops, edit_distance, myers_diff, unified_diff


def difflib_distance(a, b):
    matcher = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    dist = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("delete", "replace"):
            dist += i2 - i1
        if tag in ("insert", "replace"):
            dist += j2 - j1
    return dist


class TestMyersKnownCases(unittest.TestCase):
    def check(self, a, b, expected_distance=None):
        ops = myers_diff(a, b)
        self.assertEqual(apply_ops(a, ops), b)
        if expected_distance is not None:
            self.assertEqual(edit_distance(a, b), expected_distance)
        return ops

    def test_identical(self):
        ops = self.check(["a", "b"], ["a", "b"], 0)
        self.assertTrue(all(op == " " for op, _ in ops))

    def test_empty_inputs(self):
        self.check([], [], 0)
        self.check([], ["x", "y"], 2)
        self.check(["x", "y"], [], 2)

    def test_single_insert_and_delete(self):
        self.check(["a", "c"], ["a", "b", "c"], 1)
        self.check(["a", "b", "c"], ["a", "c"], 1)

    def test_replacement_is_delete_plus_insert(self):
        self.check(["a", "b", "c"], ["a", "x", "c"], 2)

    def test_complete_rewrite(self):
        self.check(["a", "b"], ["x", "y", "z"], 5)

    def test_repeated_lines(self):
        self.check(["a", "a", "a"], ["a", "a"], 1)
        self.check(["a", "b", "a", "b"], ["b", "a", "b", "a"], 2)

    def test_move_like_edit(self):
        # Moving the first line to the end costs one delete + one insert.
        self.check(["1", "2", "3", "4"], ["2", "3", "4", "1"], 2)


class TestMyersRandom(unittest.TestCase):
    def test_random_texts_rebuild_and_are_minimal(self):
        rng = random.Random(20261208)
        alphabet = [f"line-{i}" for i in range(12)]
        for trial in range(200):
            a = [rng.choice(alphabet) for _ in range(rng.randrange(0, 40))]
            b = list(a)
            for _ in range(rng.randrange(0, 12)):
                action = rng.choice(["insert", "delete", "replace"])
                if action == "insert":
                    b.insert(rng.randrange(0, len(b) + 1), rng.choice(alphabet))
                elif action == "delete" and b:
                    del b[rng.randrange(len(b))]
                elif action == "replace" and b:
                    b[rng.randrange(len(b))] = rng.choice(alphabet)
            ops = myers_diff(a, b)
            self.assertEqual(apply_ops(a, ops), b, f"trial {trial}")
            # Myers produces a minimal script, so its distance never
            # exceeds difflib's (heuristic, not always minimal) distance.
            self.assertLessEqual(
                edit_distance(a, b), difflib_distance(a, b), f"trial {trial}"
            )

    def test_random_unrelated_texts(self):
        rng = random.Random(7)
        for trial in range(50):
            a = [f"a{rng.randrange(5)}" for _ in range(rng.randrange(0, 25))]
            b = [f"b{rng.randrange(5)}" for _ in range(rng.randrange(0, 25))]
            self.assertEqual(apply_ops(a, myers_diff(a, b)), b, f"trial {trial}")


class TestUnifiedDiff(unittest.TestCase):
    def test_identical_texts_produce_empty_diff(self):
        self.assertEqual(unified_diff("a\nb\n", "a\nb\n"), "")

    def test_headers_and_hunk(self):
        diff = unified_diff("one\ntwo\nthree\n", "one\nTWO\nthree\n",
                            "a/f.txt", "b/f.txt")
        lines = diff.splitlines()
        self.assertEqual(lines[0], "--- a/f.txt")
        self.assertEqual(lines[1], "+++ b/f.txt")
        self.assertEqual(lines[2], "@@ -1,3 +1,3 @@")
        self.assertIn("-two", lines)
        self.assertIn("+TWO", lines)
        self.assertIn(" one", lines)

    def test_new_file_diff(self):
        diff = unified_diff("", "new line\n", "a/f.txt", "b/f.txt")
        self.assertIn("@@ -0,0 +1,1 @@", diff)
        self.assertIn("+new line", diff)

    def test_separate_hunks_for_distant_changes(self):
        a_lines = [f"line {i}" for i in range(30)]
        b_lines = list(a_lines)
        b_lines[2] = "changed early"
        b_lines[27] = "changed late"
        diff = unified_diff("\n".join(a_lines) + "\n", "\n".join(b_lines) + "\n")
        self.assertEqual(diff.count("@@ -"), 2)

    def test_context_is_limited(self):
        a_lines = [f"line {i}" for i in range(20)]
        b_lines = list(a_lines)
        b_lines[10] = "changed"
        diff = unified_diff("\n".join(a_lines) + "\n", "\n".join(b_lines) + "\n",
                            context=2)
        self.assertIn("@@ -9,5 +9,5 @@", diff)


if __name__ == "__main__":
    unittest.main()
