# Changelog

All notable changes to mini-git are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
uses [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-08

### Added

- Content-addressable object store: blob, tree, and commit objects with
  Git's `"<type> <length>\0<payload>"` framing, SHA-1 ids, and zlib
  compression with two-character fan-out directories.
- Staging area (index) persisted as JSON; survives repository reopening.
- Working-tree status: staged new/modified/deleted, unstaged
  modified/deleted, untracked, and conflicted paths.
- Myers O(ND) line diff with unified-diff rendering (hunks, context).
- Three-way merge: BFS merge-base search, fast-forward detection,
  line-level three-way file merging with `<<<<<<<` / `=======` /
  `>>>>>>>` conflict markers, and a resolve-stage-commit workflow that
  produces two-parent merge commits.
- Branches with symbolic `HEAD` refs, checkout that updates the worktree
  and index, and a timestamp-ordered topological `log`.
- `.gitignore` matching: wildcards (`*`, `?`, `[...]`), `**`, directory
  rules, root anchoring, comments, and `!` negation (last match wins).
- Empty-repository handling: initial commits, empty `log`, and clear
  errors for branching before the first commit.
- Test suite (92 tests across 9 files), a runnable demo in
  `examples/demo.py`, and reproducible benchmarks in
  `benchmarks/benchmark.py`.
