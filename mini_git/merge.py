"""Three-way merge: merge-base search and line-level file merging."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .diff import myers_diff, split_lines


@dataclass
class MergeResult:
    text: str
    has_conflict: bool
    conflict_count: int


def ancestors(repo, start: str) -> set[str]:
    """All commits reachable from ``start`` (inclusive), via parent links."""
    seen: set[str] = set()
    queue = deque([start])
    while queue:
        oid = queue.popleft()
        if oid in seen:
            continue
        seen.add(oid)
        commit = repo.read_commit(oid)
        queue.extend(commit.parents)
    return seen


def merge_base(repo, a: str, b: str) -> str | None:
    """Best common ancestor of commits ``a`` and ``b`` (BFS over the DAG).

    Breadth-first search from ``b`` finds the nearest commit that is also
    an ancestor of ``a``; for the histories mini-git targets (including
    criss-cross-free merges) that is the merge base. Returns ``None`` for
    unrelated histories.
    """
    if a == b:
        return a
    a_ancestors = ancestors(repo, a)
    seen: set[str] = set()
    queue = deque([b])
    while queue:
        oid = queue.popleft()
        if oid in seen:
            continue
        seen.add(oid)
        if oid in a_ancestors:
            return oid
        commit = repo.read_commit(oid)
        queue.extend(commit.parents)
    return None


def _chunks(base: list[str], other: list[str]):
    """Changed regions of ``other`` relative to ``base``.

    Returns a list of ``(base_start, base_end, replacement_lines)`` where
    ``base[base_start:base_end]`` is replaced by ``replacement_lines``.
    """
    ops = myers_diff(base, other)
    chunks = []
    base_idx = 0
    i = 0
    while i < len(ops):
        op, _ = ops[i]
        if op == " ":
            base_idx += 1
            i += 1
            continue
        start = base_idx
        replacement: list[str] = []
        while i < len(ops) and ops[i][0] != " ":
            op, line = ops[i]
            if op == "-":
                base_idx += 1
            else:
                replacement.append(line)
            i += 1
        chunks.append((start, base_idx, replacement))
    return chunks


def _apply_chunks(base, start, end, chunks):
    out: list[str] = []
    i = start
    for c_start, c_end, replacement in chunks:
        out.extend(base[i:c_start])
        out.extend(replacement)
        i = c_end
    out.extend(base[i:end])
    return out


def three_way_merge(base_text: str, ours_text: str, theirs_text: str,
                    ours_label: str = "ours", theirs_label: str = "theirs") -> MergeResult:
    """Merge two revisions of a text against their common ancestor.

    Non-overlapping changes combine cleanly; overlapping changes that
    differ produce ``<<<<<<<`` / ``=======`` / ``>>>>>>>`` conflict blocks.
    """
    base = split_lines(base_text)
    ours = split_lines(ours_text)
    theirs = split_lines(theirs_text)

    if ours == theirs:
        return MergeResult(_join(ours), False, 0)
    if base == ours:
        return MergeResult(_join(theirs), False, 0)
    if base == theirs:
        return MergeResult(_join(ours), False, 0)

    o_chunks = _chunks(base, ours)
    t_chunks = _chunks(base, theirs)

    result: list[str] = []
    conflicts = 0
    i = 0
    oi = ti = 0
    while i < len(base) or oi < len(o_chunks) or ti < len(t_chunks):
        next_starts = []
        if oi < len(o_chunks):
            next_starts.append(o_chunks[oi][0])
        if ti < len(t_chunks):
            next_starts.append(t_chunks[ti][0])
        next_start = min(next_starts) if next_starts else len(base)
        if i < next_start:
            result.extend(base[i:next_start])
            i = next_start
            continue

        # Gather the overlapping group of chunks starting at (or before) i.
        group_end = i
        o_group = []
        t_group = []
        expanded = True
        while expanded:
            expanded = False
            while oi < len(o_chunks) and o_chunks[oi][0] <= group_end:
                if o_chunks[oi][1] > group_end:
                    group_end = o_chunks[oi][1]
                    expanded = True
                o_group.append(o_chunks[oi])
                oi += 1
            while ti < len(t_chunks) and t_chunks[ti][0] <= group_end:
                if t_chunks[ti][1] > group_end:
                    group_end = t_chunks[ti][1]
                    expanded = True
                t_group.append(t_chunks[ti])
                ti += 1

        ours_seg = _apply_chunks(base, i, group_end, o_group)
        theirs_seg = _apply_chunks(base, i, group_end, t_group)
        if ours_seg == theirs_seg:
            result.extend(ours_seg)
        elif not o_group:
            result.extend(theirs_seg)
        elif not t_group:
            result.extend(ours_seg)
        else:
            conflicts += 1
            result.append(f"<<<<<<< {ours_label}")
            result.extend(ours_seg)
            result.append("=======")
            result.extend(theirs_seg)
            result.append(f">>>>>>> {theirs_label}")
        i = group_end

    return MergeResult(_join(result), conflicts > 0, conflicts)


def _join(lines: list[str]) -> str:
    return "\n".join(lines) + "\n" if lines else ""
