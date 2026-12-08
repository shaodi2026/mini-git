"""mini-git: a small, zero-dependency implementation of Git's core.

The public API is :class:`Repository` plus the object model in
:mod:`mini_git.objects`, the Myers diff in :mod:`mini_git.diff`, the
three-way merge in :mod:`mini_git.merge`, and ``.gitignore`` matching in
:mod:`mini_git.ignore`.
"""

from .diff import apply_ops, edit_distance, myers_diff, unified_diff
from .ignore import IgnoreRules
from .merge import MergeResult, merge_base, three_way_merge
from .objects import Blob, Commit, Tree, TreeEntry, hash_object
from .repo import (
    MergeOutcome,
    MiniGitError,
    NothingToCommit,
    Repository,
    Status,
)

__version__ = "1.0.0"

__all__ = [
    "Blob",
    "Commit",
    "IgnoreRules",
    "MergeOutcome",
    "MergeResult",
    "MiniGitError",
    "NothingToCommit",
    "Repository",
    "Status",
    "Tree",
    "TreeEntry",
    "apply_ops",
    "edit_distance",
    "hash_object",
    "merge_base",
    "myers_diff",
    "three_way_merge",
    "unified_diff",
]
