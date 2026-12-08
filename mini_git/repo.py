"""Repository: object store, index, refs, status, commit, checkout, merge.

On-disk layout (under ``<worktree>/.mini-git/``)::

    objects/aa/bbcc...   zlib-compressed framed objects, fan-out by prefix
    refs/heads/<name>    branch refs (hex commit id + newline)
    HEAD                 "ref: refs/heads/<name>" (symbolic) or a hex id
    index.json           staging area: {path: {sha, mode, size}}
    config.json          author identity
    MERGE_HEAD           present while a conflicted merge awaits resolution
    MERGE_CONFLICTS.json paths with unresolved conflicts
"""

from __future__ import annotations

import heapq
import json
import os
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .diff import unified_diff
from .ignore import IgnoreRules
from .merge import merge_base as _merge_base
from .merge import three_way_merge
from .objects import (
    MODE_EXEC,
    MODE_FILE,
    MODE_TREE,
    Blob,
    Commit,
    Tree,
    TreeEntry,
    frame,
    hash_object,
    unframe,
)

GIT_DIR_NAME = ".mini-git"
DEFAULT_BRANCH = "main"


class MiniGitError(Exception):
    """Base error for repository operations."""


class NothingToCommit(MiniGitError):
    pass


@dataclass
class Status:
    staged_new: list[str] = field(default_factory=list)
    staged_modified: list[str] = field(default_factory=list)
    staged_deleted: list[str] = field(default_factory=list)
    unstaged_modified: list[str] = field(default_factory=list)
    unstaged_deleted: list[str] = field(default_factory=list)
    untracked: list[str] = field(default_factory=list)
    conflicted: list[str] = field(default_factory=list)

    @property
    def staged(self) -> list[str]:
        return sorted(self.staged_new + self.staged_modified + self.staged_deleted)

    @property
    def modified(self) -> list[str]:
        return sorted(set(self.staged_modified) | set(self.unstaged_modified))

    @property
    def deleted(self) -> list[str]:
        return sorted(set(self.staged_deleted) | set(self.unstaged_deleted))

    @property
    def is_clean(self) -> bool:
        return not any([
            self.staged_new, self.staged_modified, self.staged_deleted,
            self.unstaged_modified, self.unstaged_deleted, self.untracked,
            self.conflicted,
        ])

    def summary_lines(self) -> list[str]:
        lines = []
        for p in self.conflicted:
            lines.append(f"conflicted: {p}")
        for p in self.staged_new:
            lines.append(f"staged (new): {p}")
        for p in self.staged_modified:
            lines.append(f"staged (modified): {p}")
        for p in self.staged_deleted:
            lines.append(f"staged (deleted): {p}")
        for p in self.unstaged_modified:
            lines.append(f"modified (unstaged): {p}")
        for p in self.unstaged_deleted:
            lines.append(f"deleted (unstaged): {p}")
        for p in self.untracked:
            lines.append(f"untracked: {p}")
        return lines


@dataclass
class MergeOutcome:
    kind: str  # "up-to-date" | "fast-forward" | "merged" | "conflict"
    commit: str | None = None
    conflicted: list[str] = field(default_factory=list)


class Repository:
    def __init__(self, path):
        self.worktree = Path(path).resolve()
        self.git_dir = self.worktree / GIT_DIR_NAME
        if not (self.git_dir / "HEAD").exists():
            raise MiniGitError(f"not a mini-git repository: {path}")
        self._load_config()
        self._load_index()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @classmethod
    def init(cls, path, author_name="Mini Git", author_email="mini-git@example.com"):
        worktree = Path(path).resolve()
        git_dir = worktree / GIT_DIR_NAME
        if (git_dir / "HEAD").exists():
            raise MiniGitError(f"repository already exists: {path}")
        (git_dir / "objects").mkdir(parents=True, exist_ok=True)
        (git_dir / "refs" / "heads").mkdir(parents=True, exist_ok=True)
        (git_dir / "HEAD").write_text(f"ref: refs/heads/{DEFAULT_BRANCH}\n", encoding="utf-8")
        (git_dir / "config.json").write_text(
            json.dumps({"author_name": author_name, "author_email": author_email}, indent=2),
            encoding="utf-8",
        )
        (git_dir / "index.json").write_text(json.dumps({"entries": {}}, indent=2), encoding="utf-8")
        return cls(worktree)

    @classmethod
    def is_repository(cls, path) -> bool:
        return (Path(path) / GIT_DIR_NAME / "HEAD").exists()

    def _load_config(self):
        cfg_path = self.git_dir / "config.json"
        cfg = {}
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.author_name = cfg.get("author_name", "Mini Git")
        self.author_email = cfg.get("author_email", "mini-git@example.com")

    # ------------------------------------------------------------------
    # Object store
    # ------------------------------------------------------------------

    def _object_path(self, oid: str) -> Path:
        return self.git_dir / "objects" / oid[:2] / oid[2:]

    def write_object(self, obj_type: str, payload: bytes) -> str:
        oid = hash_object(obj_type, payload)
        path = self._object_path(oid)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(zlib.compress(frame(obj_type, payload)))
            tmp.replace(path)
        return oid

    def read_object(self, oid: str) -> tuple[str, bytes]:
        path = self._object_path(oid)
        if not path.exists():
            raise MiniGitError(f"object not found: {oid}")
        raw = zlib.decompress(path.read_bytes())
        obj_type, payload = unframe(raw)
        if hash_object(obj_type, payload) != oid:
            raise MiniGitError(f"corrupt object: {oid}")
        return obj_type, payload

    def object_exists(self, oid: str) -> bool:
        return self._object_path(oid).exists()

    def read_blob(self, oid: str) -> Blob:
        obj_type, payload = self.read_object(oid)
        if obj_type != "blob":
            raise MiniGitError(f"object {oid} is a {obj_type}, not a blob")
        return Blob.deserialize(payload)

    def read_tree(self, oid: str) -> Tree:
        obj_type, payload = self.read_object(oid)
        if obj_type != "tree":
            raise MiniGitError(f"object {oid} is a {obj_type}, not a tree")
        return Tree.deserialize(payload)

    def read_commit(self, oid: str) -> Commit:
        obj_type, payload = self.read_object(oid)
        if obj_type != "commit":
            raise MiniGitError(f"object {oid} is a {obj_type}, not a commit")
        return Commit.deserialize(payload)

    def write_blob(self, data: bytes) -> str:
        return self.write_object("blob", Blob(data).serialize())

    # ------------------------------------------------------------------
    # Trees: build from / flatten to {path: oid}
    # ------------------------------------------------------------------

    def _write_tree_from_flat(self, flat: dict[str, str]) -> str:
        """Build nested trees from a flat {posix_path: blob_oid} mapping."""
        # Group by first path component.
        files: dict[str, str] = {}
        subdirs: dict[str, dict[str, str]] = {}
        for path, oid in flat.items():
            head, sep, rest = path.partition("/")
            if sep:
                subdirs.setdefault(head, {})[rest] = oid
            else:
                files[head] = oid
        entries = [TreeEntry(MODE_FILE, name, oid) for name, oid in files.items()]
        for name, sub in subdirs.items():
            entries.append(TreeEntry(MODE_TREE, name, self._write_tree_from_flat(sub)))
        tree = Tree(entries=entries)
        return self.write_object("tree", tree.serialize())

    def flatten_tree(self, tree_oid: str, prefix: str = "") -> dict[str, str]:
        flat: dict[str, str] = {}
        tree = self.read_tree(tree_oid)
        for entry in tree.entries:
            path = f"{prefix}{entry.name}"
            if entry.is_tree:
                flat.update(self.flatten_tree(entry.oid, prefix=path + "/"))
            else:
                flat[path] = entry.oid
        return flat

    def commit_tree_map(self, commit_oid: str | None) -> dict[str, str]:
        if commit_oid is None:
            return {}
        return self.flatten_tree(self.read_commit(commit_oid).tree)

    # ------------------------------------------------------------------
    # Index (staging area)
    # ------------------------------------------------------------------

    def _load_index(self):
        index_path = self.git_dir / "index.json"
        if index_path.exists():
            data = json.loads(index_path.read_text(encoding="utf-8"))
            self.index: dict[str, dict] = data.get("entries", {})
        else:
            self.index = {}

    def _save_index(self):
        (self.git_dir / "index.json").write_text(
            json.dumps({"entries": self.index}, indent=2, sort_keys=True),
            encoding="utf-8",
        )

    def _rel(self, path) -> str:
        p = Path(path)
        if not p.is_absolute():
            p = self.worktree / p
        try:
            rel = p.resolve().relative_to(self.worktree)
        except ValueError:
            raise MiniGitError(f"path is outside the worktree: {path}")
        return rel.as_posix()

    def ignore_rules(self) -> IgnoreRules:
        return IgnoreRules.from_file(self.worktree / ".gitignore")

    def is_ignored(self, rel_path: str, is_dir: bool = False) -> bool:
        if rel_path in self.index:
            return False  # tracked files are never ignored
        return self.ignore_rules().is_ignored(rel_path, is_dir)

    def add(self, path, force: bool = False) -> str:
        """Stage a file (or stage its deletion if it is gone but tracked)."""
        rel = self._rel(path)
        full = self.worktree / rel
        if not full.exists():
            if rel in self.index:
                del self.index[rel]
                self._save_index()
                self._clear_conflict(rel)
                return rel
            raise MiniGitError(f"path does not exist: {path}")
        if full.is_dir():
            raise MiniGitError(f"cannot add a directory directly: {path} (use add_all)")
        if not force and rel not in self.index and self.is_ignored(rel):
            raise MiniGitError(f"path is ignored by .gitignore: {rel} (use force=True)")
        data = full.read_bytes()
        oid = self.write_blob(data)
        mode = MODE_EXEC if os.access(full, os.X_OK) else MODE_FILE
        self.index[rel] = {"sha": oid, "mode": mode, "size": len(data)}
        self._save_index()
        self._clear_conflict(rel)
        return rel

    def add_all(self) -> list[str]:
        """Stage every worktree change (new, modified, deleted), honoring ignores."""
        staged = []
        seen = set()
        for rel in self._scan_worktree():
            seen.add(rel)
            full = self.worktree / rel
            oid = hash_object("blob", full.read_bytes())
            if rel not in self.index or self.index[rel]["sha"] != oid:
                self.add(rel, force=True)
                staged.append(rel)
        for rel in list(self.index):
            if rel not in seen:
                del self.index[rel]
                self._save_index()
                staged.append(rel)
        return sorted(staged)

    def remove(self, path, keep_file: bool = False) -> str:
        """Stage a deletion and (unless ``keep_file``) delete the worktree file."""
        rel = self._rel(path)
        if rel not in self.index:
            raise MiniGitError(f"path is not tracked: {rel}")
        del self.index[rel]
        self._save_index()
        if not keep_file:
            full = self.worktree / rel
            if full.exists():
                full.unlink()
        return rel

    def _scan_worktree(self) -> list[str]:
        """All non-ignored worktree files (tracked files always included)."""
        rules = self.ignore_rules()
        found = []
        for root, dirs, files in os.walk(self.worktree):
            root_path = Path(root)
            rel_root = root_path.relative_to(self.worktree).as_posix()
            if rel_root == ".":
                rel_root = ""
            dirs[:] = [
                d for d in dirs
                if d != GIT_DIR_NAME
                and not rules.is_ignored(f"{rel_root}/{d}".lstrip("/"), is_dir=True)
            ]
            for name in files:
                rel = f"{rel_root}/{name}".lstrip("/")
                if rel in self.index or not rules.is_ignored(rel):
                    found.append(rel)
        return sorted(found)

    # ------------------------------------------------------------------
    # Refs, HEAD, branches
    # ------------------------------------------------------------------

    def head_ref(self) -> str | None:
        """Branch name HEAD points at, or None when detached."""
        head = (self.git_dir / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref: refs/heads/"):
            return head[len("ref: refs/heads/"):]
        return None

    def _read_ref(self, name: str) -> str | None:
        ref_path = self.git_dir / "refs" / "heads" / name
        if ref_path.exists():
            return ref_path.read_text(encoding="utf-8").strip() or None
        return None

    def _write_ref(self, name: str, oid: str):
        ref_path = self.git_dir / "refs" / "heads" / name
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        ref_path.write_text(oid + "\n", encoding="utf-8")

    def head_commit(self) -> str | None:
        head = (self.git_dir / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref:"):
            return self._read_ref(head[len("ref: refs/heads/"):])
        return head or None

    def _advance_head(self, oid: str):
        branch = self.head_ref()
        if branch is not None:
            self._write_ref(branch, oid)
        else:
            (self.git_dir / "HEAD").write_text(oid + "\n", encoding="utf-8")

    def branches(self) -> list[str]:
        heads = self.git_dir / "refs" / "heads"
        if not heads.exists():
            return []
        return sorted(
            p.relative_to(heads).as_posix() for p in heads.rglob("*") if p.is_file()
        )

    def current_branch(self) -> str | None:
        return self.head_ref()

    def branch(self, name: str) -> str:
        """Create a branch at HEAD. Returns the branch name."""
        if not name or name.startswith("/") or ".." in name:
            raise MiniGitError(f"invalid branch name: {name!r}")
        head = self.head_commit()
        if head is None:
            raise MiniGitError("cannot create a branch before the first commit")
        if self._read_ref(name) is not None:
            raise MiniGitError(f"branch already exists: {name}")
        self._write_ref(name, head)
        return name

    def resolve(self, ref: str) -> str:
        """Resolve 'HEAD', a branch name, or a full hex id to a commit id."""
        if ref == "HEAD":
            oid = self.head_commit()
            if oid is None:
                raise MiniGitError("HEAD does not point at a commit yet")
            return oid
        oid = self._read_ref(ref)
        if oid is not None:
            return oid
        if len(ref) == 40 and self.object_exists(ref):
            return ref
        raise MiniGitError(f"unknown ref: {ref}")

    # ------------------------------------------------------------------
    # Commit
    # ------------------------------------------------------------------

    def commit(self, message: str, timestamp: int | None = None,
               allow_empty: bool = False) -> str:
        flat = {path: entry["sha"] for path, entry in self.index.items()}
        tree_oid = self._write_tree_from_flat(flat)
        head = self.head_commit()
        merge_head = self._merge_head()
        if head is not None and not allow_empty and merge_head is None:
            if self.read_commit(head).tree == tree_oid:
                raise NothingToCommit("nothing to commit: index matches HEAD")
        parents = []
        if head is not None:
            parents.append(head)
        if merge_head is not None and merge_head not in parents:
            parents.append(merge_head)
        commit = Commit(
            tree=tree_oid,
            parents=parents,
            author_name=self.author_name,
            author_email=self.author_email,
            timestamp=int(time.time()) if timestamp is None else int(timestamp),
            message=message,
        )
        oid = self.write_object("commit", commit.serialize())
        self._advance_head(oid)
        if merge_head is not None:
            self._clear_merge_state()
        return oid

    # ------------------------------------------------------------------
    # Status and diff
    # ------------------------------------------------------------------

    def status(self) -> Status:
        head_map = self.commit_tree_map(self.head_commit())
        index_map = {p: e["sha"] for p, e in self.index.items()}
        st = Status(conflicted=self._conflicts())

        for path, sha in sorted(index_map.items()):
            if path not in head_map:
                st.staged_new.append(path)
            elif head_map[path] != sha:
                st.staged_modified.append(path)
        for path in sorted(head_map):
            if path not in index_map:
                st.staged_deleted.append(path)

        for path, sha in sorted(index_map.items()):
            full = self.worktree / path
            if not full.exists():
                st.unstaged_deleted.append(path)
            elif hash_object("blob", full.read_bytes()) != sha:
                if path not in st.conflicted:
                    st.unstaged_modified.append(path)

        for rel in self._scan_worktree():
            if rel not in index_map:
                st.untracked.append(rel)
        return st

    def diff(self, staged: bool = False) -> str:
        """Unified diff: worktree vs index (default) or index vs HEAD."""
        parts = []
        if staged:
            head_map = self.commit_tree_map(self.head_commit())
            index_map = {p: e["sha"] for p, e in self.index.items()}
            for path in sorted(set(head_map) | set(index_map)):
                old = self._blob_text(head_map.get(path))
                new = self._blob_text(index_map.get(path))
                d = unified_diff(old, new, f"a/{path}", f"b/{path}")
                if d:
                    parts.append(d)
        else:
            for path, entry in sorted(self.index.items()):
                full = self.worktree / path
                old = self._blob_text(entry["sha"])
                new = full.read_text(encoding="utf-8", errors="replace") if full.exists() else ""
                d = unified_diff(old, new, f"a/{path}", f"b/{path}")
                if d:
                    parts.append(d)
        return "".join(parts)

    def _blob_text(self, oid: str | None) -> str:
        if oid is None:
            return ""
        return self.read_blob(oid).data.decode("utf-8", errors="replace")

    # ------------------------------------------------------------------
    # Log
    # ------------------------------------------------------------------

    def log(self, start: str | None = None) -> list[tuple[str, Commit]]:
        """Commits reachable from ``start`` (default HEAD), newest first.

        A timestamp-ordered traversal (parents always after children), the
        same default ordering real Git uses for ``git log``.
        """
        if start is None:
            start_oid = self.head_commit()
            if start_oid is None:
                return []
        else:
            start_oid = self.resolve(start)
        result: list[tuple[str, Commit]] = []
        seen: set[str] = set()
        heap: list[tuple[int, int, str]] = []
        counter = 0
        first = self.read_commit(start_oid)
        heapq.heappush(heap, (-first.timestamp, counter, start_oid))
        seen.add(start_oid)
        while heap:
            _, _, oid = heapq.heappop(heap)
            commit = self.read_commit(oid)
            result.append((oid, commit))
            for parent in commit.parents:
                if parent not in seen:
                    seen.add(parent)
                    counter += 1
                    pcommit = self.read_commit(parent)
                    heapq.heappush(heap, (-pcommit.timestamp, counter, parent))
        return result

    # ------------------------------------------------------------------
    # Checkout
    # ------------------------------------------------------------------

    def checkout(self, branch: str, create: bool = False) -> str:
        """Switch branches, updating the worktree and index to match.

        Refuses to switch with staged or unstaged changes to tracked
        files; untracked files are preserved.
        """
        if create:
            self.branch(branch)
        target = self._read_ref(branch)
        if target is None:
            raise MiniGitError(f"unknown branch: {branch}")
        if self._merge_head() is not None:
            raise MiniGitError("cannot switch branches during an unresolved merge")
        st = self.status()
        if st.staged or st.unstaged_modified or st.unstaged_deleted:
            raise MiniGitError(
                "cannot switch branches with uncommitted changes to tracked files"
            )
        target_map = self.commit_tree_map(target)
        self._apply_tree_to_worktree(target_map)
        (self.git_dir / "HEAD").write_text(f"ref: refs/heads/{branch}\n", encoding="utf-8")
        return branch

    def _apply_tree_to_worktree(self, target_map: dict[str, str]):
        current_map = {p: e["sha"] for p, e in self.index.items()}
        for path in current_map:
            if path not in target_map:
                full = self.worktree / path
                if full.exists():
                    full.unlink()
                self._prune_empty_dirs(full.parent)
        for path, oid in target_map.items():
            full = self.worktree / path
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_bytes(self.read_blob(oid).data)
        self.index = {
            path: {"sha": oid, "mode": MODE_FILE, "size": len(self.read_blob(oid).data)}
            for path, oid in target_map.items()
        }
        self._save_index()

    def _prune_empty_dirs(self, start: Path):
        current = start
        while current != self.worktree and self.worktree in current.parents:
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent

    # ------------------------------------------------------------------
    # Merge
    # ------------------------------------------------------------------

    def _merge_head(self) -> str | None:
        path = self.git_dir / "MERGE_HEAD"
        if path.exists():
            return path.read_text(encoding="utf-8").strip() or None
        return None

    def _conflicts(self) -> list[str]:
        path = self.git_dir / "MERGE_CONFLICTS.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return []

    def _clear_conflict(self, rel: str):
        conflicts = self._conflicts()
        if rel in conflicts:
            conflicts.remove(rel)
            (self.git_dir / "MERGE_CONFLICTS.json").write_text(
                json.dumps(conflicts), encoding="utf-8"
            )

    def _clear_merge_state(self):
        for name in ("MERGE_HEAD", "MERGE_CONFLICTS.json"):
            path = self.git_dir / name
            if path.exists():
                path.unlink()

    def merge_base(self, a: str, b: str) -> str | None:
        return _merge_base(self, self.resolve(a), self.resolve(b))

    def merge(self, branch: str, message: str | None = None,
              timestamp: int | None = None) -> MergeOutcome:
        """Merge ``branch`` into the current branch."""
        ours_oid = self.head_commit()
        if ours_oid is None:
            raise MiniGitError("cannot merge into an empty repository")
        theirs_oid = self.resolve(branch)
        if self._merge_head() is not None:
            raise MiniGitError("a merge is already in progress")
        st = self.status()
        if st.staged or st.unstaged_modified or st.unstaged_deleted:
            raise MiniGitError("cannot merge with uncommitted changes to tracked files")

        base_oid = _merge_base(self, ours_oid, theirs_oid)
        if base_oid == theirs_oid:
            return MergeOutcome(kind="up-to-date", commit=ours_oid)
        if base_oid == ours_oid:
            target_map = self.commit_tree_map(theirs_oid)
            self._apply_tree_to_worktree(target_map)
            self._advance_head(theirs_oid)
            return MergeOutcome(kind="fast-forward", commit=theirs_oid)

        base_map = self.commit_tree_map(base_oid)
        ours_map = self.commit_tree_map(ours_oid)
        theirs_map = self.commit_tree_map(theirs_oid)

        merged: dict[str, str] = {}
        conflicted: list[str] = []
        conflict_texts: dict[str, str] = {}
        for path in sorted(set(base_map) | set(ours_map) | set(theirs_map)):
            base_sha = base_map.get(path)
            ours_sha = ours_map.get(path)
            theirs_sha = theirs_map.get(path)
            if ours_sha == theirs_sha:
                if ours_sha is not None:
                    merged[path] = ours_sha
            elif base_sha == ours_sha:
                if theirs_sha is not None:
                    merged[path] = theirs_sha
            elif base_sha == theirs_sha:
                if ours_sha is not None:
                    merged[path] = ours_sha
            elif ours_sha is None or theirs_sha is None:
                # Deleted on one side, modified on the other: conflict.
                keep = ours_sha if theirs_sha is None else theirs_sha
                merged[path] = keep
                conflicted.append(path)
                conflict_texts[path] = self._blob_text(keep)
            else:
                result = three_way_merge(
                    self._blob_text(base_sha),
                    self._blob_text(ours_sha),
                    self._blob_text(theirs_sha),
                    ours_label=self.current_branch() or "ours",
                    theirs_label=branch,
                )
                merged[path] = self.write_blob(result.text.encode("utf-8"))
                if result.has_conflict:
                    conflicted.append(path)
                    conflict_texts[path] = result.text

        if conflicted:
            # Apply the merged tree, then overwrite conflicted files with
            # their marker text. Index keeps the merged (marker) blobs so
            # status stays coherent; staging a resolution replaces them.
            self._apply_tree_to_worktree(merged)
            for path, text in conflict_texts.items():
                (self.worktree / path).write_text(text, encoding="utf-8")
            (self.git_dir / "MERGE_HEAD").write_text(theirs_oid + "\n", encoding="utf-8")
            (self.git_dir / "MERGE_CONFLICTS.json").write_text(
                json.dumps(sorted(conflicted)), encoding="utf-8"
            )
            return MergeOutcome(kind="conflict", conflicted=sorted(conflicted))

        self._apply_tree_to_worktree(merged)
        msg = message or f"Merge branch '{branch}'"
        # Record MERGE_HEAD so commit() creates a two-parent merge commit
        # (and clears the merge state), exactly as in the conflict path.
        (self.git_dir / "MERGE_HEAD").write_text(theirs_oid + "\n", encoding="utf-8")
        commit_oid = self.commit(msg, timestamp=timestamp, allow_empty=True)
        return MergeOutcome(kind="merged", commit=commit_oid)
