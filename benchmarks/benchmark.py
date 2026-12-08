"""Reproducible micro-benchmarks for mini-git.

Measures: 1,000 sequential commits, a 1,000-line diff (10% of lines
changed), 5,000 blob writes, and a 500-commit log walk. Timings use
``time.perf_counter``; each benchmark runs in a fresh temporary
repository. Run it yourself to get numbers for your machine:

    python benchmarks/benchmark.py
"""

import platform
import random
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_git import Repository, myers_diff, unified_diff


def bench_commits(n: int = 1000) -> float:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repository.init(Path(tmp) / "bench")
        start = time.perf_counter()
        for i in range(n):
            (repo.worktree / "file.txt").write_text(f"revision {i}\n", encoding="utf-8")
            repo.add("file.txt")
            repo.commit(f"commit {i}", timestamp=1700000000 + i)
        return time.perf_counter() - start


def bench_diff(lines: int = 1000, change_ratio: float = 0.1, repeats: int = 20) -> float:
    rng = random.Random(42)
    a = [f"line {i}" for i in range(lines)]
    b = list(a)
    for _ in range(int(lines * change_ratio)):
        b[rng.randrange(lines)] = f"changed {rng.randrange(10**6)}"
    a_text, b_text = "\n".join(a) + "\n", "\n".join(b) + "\n"
    start = time.perf_counter()
    for _ in range(repeats):
        unified_diff(a_text, b_text)
    return (time.perf_counter() - start) / repeats


def bench_blob_writes(n: int = 5000) -> float:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repository.init(Path(tmp) / "bench")
        start = time.perf_counter()
        for i in range(n):
            repo.write_blob(f"blob payload {i}\n".encode())
        return time.perf_counter() - start


def bench_log(n: int = 500) -> float:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repository.init(Path(tmp) / "bench")
        for i in range(n):
            (repo.worktree / "file.txt").write_text(f"revision {i}\n", encoding="utf-8")
            repo.add("file.txt")
            repo.commit(f"commit {i}", timestamp=1700000000 + i)
        start = time.perf_counter()
        log = repo.log()
        elapsed = time.perf_counter() - start
        assert len(log) == n
        return elapsed


def main() -> None:
    print(f"Python {platform.python_version()} on {platform.platform()}")
    commits = bench_commits()
    print(f"1,000 commits (write+add+commit each): {commits:.3f} s "
          f"({commits / 1000 * 1000:.2f} ms per commit)")
    diff = bench_diff()
    print(f"diff of 1,000 lines (10% changed), mean of 20: {diff * 1000:.2f} ms")
    blobs = bench_blob_writes()
    print(f"5,000 blob writes: {blobs:.3f} s ({blobs / 5000 * 1000:.3f} ms per blob)")
    log = bench_log()
    print(f"log walk over 500 commits: {log * 1000:.2f} ms")


if __name__ == "__main__":
    main()
