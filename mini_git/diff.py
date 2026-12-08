"""Line-level diff via the Myers O(ND) algorithm.

``myers_diff`` returns a minimal edit script: a list of ``(op, line)``
where ``op`` is ``' '`` (keep), ``'-'`` (delete from ``a``), or ``'+'``
(insert from ``b``). ``unified_diff`` renders that script in the familiar
unified format with hunks and context lines.
"""

from __future__ import annotations


def myers_diff(a: list[str], b: list[str]) -> list[tuple[str, str]]:
    """Compute a minimal edit script turning ``a`` into ``b`` (Myers O(ND))."""
    n, m = len(a), len(b)
    if n == 0:
        return [("+", line) for line in b]
    if m == 0:
        return [("-", line) for line in a]

    max_d = n + m
    # V arrays indexed by diagonal k, offset by max_d. Trace keeps a copy of
    # V before each D iteration so we can backtrack.
    offset = max_d
    v = [0] * (2 * max_d + 1)
    trace: list[list[int]] = []
    found_d = None

    for d in range(max_d + 1):
        trace.append(list(v))
        k = -d
        while k <= d:
            if k == -d or (k != d and v[k - 1 + offset] < v[k + 1 + offset]):
                x = v[k + 1 + offset]          # down (insertion)
            else:
                x = v[k - 1 + offset] + 1      # right (deletion)
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x += 1
                y += 1
            v[k + offset] = x
            if x >= n and y >= m:
                found_d = d
                break
            k += 2
        if found_d is not None:
            break

    assert found_d is not None
    return _backtrack(trace, a, b, found_d, offset)


def _backtrack(trace, a, b, found_d, offset):
    n, m = len(a), len(b)
    x, y = n, m
    ops: list[tuple[str, str]] = []
    for d in range(found_d, 0, -1):
        v = trace[d]  # V state before iteration d
        k = x - y
        if k == -d or (k != d and v[k - 1 + offset] < v[k + 1 + offset]):
            prev_k = k + 1  # came from down (insertion)
        else:
            prev_k = k - 1  # came from right (deletion)
        prev_x = v[prev_k + offset]
        prev_y = prev_x - prev_k
        while x > prev_x and y > prev_y:
            ops.append((" ", a[x - 1]))
            x -= 1
            y -= 1
        if x == prev_x:
            ops.append(("+", b[y - 1]))
            y -= 1
        else:
            ops.append(("-", a[x - 1]))
            x -= 1
    while x > 0 and y > 0:
        ops.append((" ", a[x - 1]))
        x -= 1
        y -= 1
    ops.reverse()
    return ops


def edit_distance(a: list[str], b: list[str]) -> int:
    """Number of insertions + deletions in the minimal edit script."""
    return sum(1 for op, _ in myers_diff(a, b) if op != " ")


def apply_ops(a: list[str], ops: list[tuple[str, str]]) -> list[str]:
    """Apply an edit script to ``a``; used to verify scripts rebuild ``b``."""
    out: list[str] = []
    idx = 0
    for op, line in ops:
        if op == " ":
            if idx >= len(a) or a[idx] != line:
                raise ValueError("edit script does not match source")
            out.append(line)
            idx += 1
        elif op == "-":
            if idx >= len(a) or a[idx] != line:
                raise ValueError("edit script does not match source")
            idx += 1
        elif op == "+":
            out.append(line)
        else:
            raise ValueError(f"unknown op {op!r}")
    if idx != len(a):
        raise ValueError("edit script did not consume the whole source")
    return out


def split_lines(text: str) -> list[str]:
    """Split text into lines without line endings (trailing newline dropped)."""
    if text == "":
        return []
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def unified_diff(
    a_text: str,
    b_text: str,
    fromfile: str = "a",
    tofile: str = "b",
    context: int = 3,
) -> str:
    """Render a unified diff between two texts. Returns '' if identical."""
    a = split_lines(a_text)
    b = split_lines(b_text)
    ops = myers_diff(a, b)
    if all(op == " " for op, _ in ops):
        return ""

    # Group ops into hunks: a hunk spans from (first change - context) to
    # (last change + context); changes closer than 2*context merge.
    hunks: list[tuple[int, int]] = []  # (start_op_idx, end_op_idx_exclusive)
    change_idx = [i for i, (op, _) in enumerate(ops) if op != " "]
    start = max(0, change_idx[0] - context)
    end = min(len(ops), change_idx[0] + context + 1)
    for ci in change_idx[1:]:
        if ci - context <= end:
            end = min(len(ops), ci + context + 1)
        else:
            hunks.append((start, end))
            start = max(0, ci - context)
            end = min(len(ops), ci + context + 1)
    hunks.append((start, end))

    # Precompute a/b line numbers at each op index.
    a_no = [0] * (len(ops) + 1)
    b_no = [0] * (len(ops) + 1)
    for i, (op, _) in enumerate(ops):
        a_no[i + 1] = a_no[i] + (0 if op == "+" else 1)
        b_no[i + 1] = b_no[i] + (0 if op == "-" else 1)

    out = [f"--- {fromfile}", f"+++ {tofile}"]
    for start, end in hunks:
        a_start = a_no[start] + 1
        b_start = b_no[start] + 1
        a_count = a_no[end] - a_no[start]
        b_count = b_no[end] - b_no[start]
        # Unified convention: a zero-count range starts at the line before.
        if a_count == 0:
            a_start -= 1
        if b_count == 0:
            b_start -= 1
        out.append(f"@@ -{a_start},{a_count} +{b_start},{b_count} @@")
        for op, line in ops[start:end]:
            out.append(f"{op}{line}")
    return "\n".join(out) + "\n"
