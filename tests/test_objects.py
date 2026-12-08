"""Object model: serialization round-trips and the on-disk store."""

import hashlib
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _base import RepoTestCase

from mini_git import Blob, Commit, MiniGitError, Tree, TreeEntry, hash_object
from mini_git.objects import MODE_FILE, MODE_TREE, frame, unframe


class TestBlob(RepoTestCase):
    def test_roundtrip_text_and_binary(self):
        for data in (b"", b"hello\n", bytes(range(256)), b"\x00\xff\x00"):
            blob = Blob.deserialize(Blob(data).serialize())
            self.assertEqual(blob.data, data)

    def test_oid_matches_manual_sha1(self):
        payload = b"hello\n"
        expected = hashlib.sha1(b"blob 6\0" + payload).hexdigest()
        self.assertEqual(Blob(payload).oid, expected)
        self.assertEqual(hash_object("blob", payload), expected)

    def test_frame_unframe(self):
        framed = frame("blob", b"abc")
        self.assertEqual(framed, b"blob 3\0abc")
        self.assertEqual(unframe(framed), ("blob", b"abc"))
        with self.assertRaises(ValueError):
            unframe(b"blob 99\0abc")


class TestTree(RepoTestCase):
    def test_roundtrip(self):
        entries = [
            TreeEntry(MODE_FILE, "a.txt", "a" * 40),
            TreeEntry(MODE_TREE, "sub", "b" * 40),
        ]
        tree = Tree.deserialize(Tree(entries).serialize())
        self.assertEqual(
            {(e.mode, e.name, e.oid) for e in tree.entries},
            {(e.mode, e.name, e.oid) for e in entries},
        )

    def test_serialization_is_sorted_and_deterministic(self):
        e1 = TreeEntry(MODE_FILE, "z.txt", "a" * 40)
        e2 = TreeEntry(MODE_FILE, "a.txt", "b" * 40)
        self.assertEqual(Tree([e1, e2]).serialize(), Tree([e2, e1]).serialize())
        self.assertEqual(Tree([e1, e2]).oid, Tree([e2, e1]).oid)

    def test_invalid_entry_name_rejected(self):
        with self.assertRaises(ValueError):
            Tree([TreeEntry(MODE_FILE, "a/b", "a" * 40)]).serialize()

    def test_nested_tree_via_repository(self):
        self.commit_file("dir/sub/deep.txt", "deep\n", "nested")
        head = self.repo.read_commit(self.repo.head_commit())
        flat = self.repo.flatten_tree(head.tree)
        self.assertEqual(list(flat), ["dir/sub/deep.txt"])
        self.assertEqual(self.repo.read_blob(flat["dir/sub/deep.txt"]).data, b"deep\n")


class TestCommit(RepoTestCase):
    def test_roundtrip_with_parents_and_multiline_message(self):
        commit = Commit(
            tree="c" * 40,
            parents=["a" * 40, "b" * 40],
            author_name="Ada Lovelace",
            author_email="ada@example.com",
            timestamp=1700000000,
            message="Subject line\n\nBody paragraph.\nSecond body line.",
        )
        back = Commit.deserialize(commit.serialize())
        self.assertEqual(back.tree, commit.tree)
        self.assertEqual(back.parents, commit.parents)
        self.assertEqual(back.author_name, "Ada Lovelace")
        self.assertEqual(back.author_email, "ada@example.com")
        self.assertEqual(back.timestamp, 1700000000)
        self.assertEqual(back.message, commit.message)
        self.assertEqual(back.summary, "Subject line")

    def test_root_commit_has_no_parents(self):
        commit = Commit(tree="c" * 40, message="root")
        self.assertNotIn(b"parent", commit.serialize())
        self.assertEqual(Commit.deserialize(commit.serialize()).parents, [])


class TestObjectStore(RepoTestCase):
    def test_write_read_roundtrip_all_types(self):
        blob_oid = self.repo.write_blob(b"data")
        self.assertEqual(self.repo.read_blob(blob_oid).data, b"data")

        tree_oid = self.repo.write_object("tree", Tree([]).serialize())
        self.assertEqual(self.repo.read_tree(tree_oid).entries, [])

        commit = Commit(tree=tree_oid, message="empty tree commit")
        commit_oid = self.repo.write_object("commit", commit.serialize())
        self.assertEqual(self.repo.read_commit(commit_oid).message, "empty tree commit")

    def test_objects_are_zlib_compressed_on_disk(self):
        oid = self.repo.write_blob(b"compress me")
        path = self.repo.git_dir / "objects" / oid[:2] / oid[2:]
        raw = zlib.decompress(path.read_bytes())
        self.assertEqual(raw, frame("blob", b"compress me"))

    def test_write_is_idempotent(self):
        oid1 = self.repo.write_blob(b"same")
        oid2 = self.repo.write_blob(b"same")
        self.assertEqual(oid1, oid2)

    def test_missing_object_raises(self):
        with self.assertRaises(MiniGitError):
            self.repo.read_object("0" * 40)

    def test_wrong_type_raises(self):
        oid = self.repo.write_blob(b"not a tree")
        with self.assertRaises(MiniGitError):
            self.repo.read_tree(oid)
