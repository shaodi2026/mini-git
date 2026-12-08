# mini-git

A small, zero-dependency implementation of Git's core in pure Python
(3.11+). It implements the parts of Git that make Git Git — a
content-addressable object store, a staging area, a real Myers diff,
three-way merges with conflict markers, branches, and `.gitignore` —
in about 1,400 lines of readable code you can study end to end.

mini-git is a learning and embedding tool, not a Git replacement. The
[honest comparison](#honest-comparison-with-real-git) below lists exactly
what it does and does not do.

## Quick start

No installation is needed to run the demo from a checkout:

```console
$ python examples/demo.py
Initialized empty repository (branch: main)
Status after add: hello.txt, notes/todo.txt
[main 3228e8f] Initial commit
--- diff (worktree vs index) ---
--- a/hello.txt
+++ b/hello.txt
@@ -1,2 +1,2 @@
 hello
-world
+brave new world
[main 46214bb] Greet the brave new world
Switched to branch 'feature'
[feature 97724fe] Add shipping to the todo list
Switched to branch 'main'
notes/todo.txt on main: 'write docs\n'
[main 6db348e] Add an exclamation
Merge outcome: merged (56651cf)
notes/todo.txt after merge: 'write docs\nship it\n'
--- log ---
56651cf parents: 6db348e 97724fe  Merge branch 'feature'
6db348e parents: 46214bb  Add an exclamation
97724fe parents: 46214bb  Add shipping to the todo list
46214bb parents: 3228e8f  Greet the brave new world
3228e8f parents: (root)  Initial commit
Status clean: True
```

The demo uses fixed timestamps, so this output — object ids included —
is identical on every run. Or use the library directly:

```python
from mini_git import Repository

repo = Repository.init("my-repo", author_name="Ada",
                       author_email="ada@example.com")
(repo.worktree / "hello.txt").write_text("hello\n")
repo.add("hello.txt")
oid = repo.commit("Initial commit")
print(repo.log()[0][1].summary)   # "Initial commit"
print(repo.status().is_clean)     # True
```

To install into an environment: `pip install .` (build metadata in
`pyproject.toml`; the library itself has no runtime dependencies).

## Architecture

```
                        +----------------------+
                        |       Repository     |
                        |  init / open / commit|
                        +----+-----------+-----+
                             |           |
              +--------------+           +---------------+
              v                                          v
   +-----------------------+                  +----------------------+
   |      Object store     |                  |        Index         |
   |  blob / tree / commit |                  |  path -> {sha, mode} |
   |  SHA-1, zlib, fan-out |                  |  persisted as JSON   |
   +-----------+-----------+                  +----------+-----------+
               ^                                         |
               |                                         v
   +-----------+-----------+     +----------------+  +---+--------------+
   |        Objects        |     |     Status     |  |    Worktree      |
   | frame: "<type> <n>\0" |<----| HEAD vs index  |  |  files on disk   |
   | tree: binary entries  |     | index vs files |  +---+--------------+
   +-----------------------+     +----------------+      |
               ^                                         |
               |        +---------------+                |
               +--------|  Diff (Myers) |<---------------+
                        |  unified hunks|
                        +-------+-------+
                                |
                        +-------v--------+      +----------------+
                        |  Three-way     |      |   .gitignore   |
                        |  merge +       |      |  wildcards,    |
                        |  merge-base BFS|      |  dirs, negations|
                        +----------------+      +----------------+

   Refs:  HEAD -> "ref: refs/heads/<branch>" (symbolic)
          refs/heads/<branch> -> hex commit id
```

On disk, a repository is a worktree plus a `.mini-git/` directory:

```
.mini-git/
  objects/aa/bbcc...     zlib-compressed framed objects (fan-out by prefix)
  refs/heads/<branch>    branch refs
  HEAD                   symbolic ref (or a hex id when detached)
  index.json             the staging area
  config.json            author identity
  MERGE_HEAD             present while a conflicted merge is unresolved
  MERGE_CONFLICTS.json   paths awaiting resolution
```

Object framing, tree entry encoding, and commit header layout follow
real Git's formats, so the bytes are recognizable to anyone who has
read Git's internals documentation — but mini-git repositories are not
interchangeable with real `.git` directories (see the comparison table).

## Feature matrix

| Area | Capability | Where |
|---|---|---|
| Objects | Blob/tree/commit serialization, SHA-1 ids, zlib store | `mini_git/objects.py`, `Repository.write_object` |
| Index | `add`, `add_all`, `remove`, JSON persistence, reopen | `Repository.add` / `add_all` / `remove` |
| Status | Staged new/modified/deleted, unstaged modified/deleted, untracked, conflicted | `Repository.status` |
| Diff | Myers O(ND) minimal edit script, unified hunks with context | `mini_git/diff.py` |
| Merge | BFS merge-base, fast-forward, three-way file merge, conflict markers, resolve-and-commit | `mini_git/merge.py`, `Repository.merge` |
| Branches | Create, list, symbolic HEAD, checkout (worktree + index update), dirty-tree refusal | `Repository.branch` / `checkout` |
| History | Timestamp-ordered topological log, parent chains | `Repository.log` |
| Ignore | `*`, `?`, `[...]`, `**`, directory rules, anchoring, `!` negation | `mini_git/ignore.py` |
| Edge cases | Initial commit, empty repo, empty-commit rejection, staged deletions | throughout |

## Honest comparison with real Git

| Feature | Real Git | mini-git |
|---|---|---|
| Blob/tree/commit objects, SHA-1, zlib | Yes | Yes — same framing and tree/commit encodings |
| Staging area (index) | Binary, stat-cached | JSON, re-hashes files (correct, slower) |
| Diff | Myers + histogram/patience variants, rename detection | Myers only, no rename detection |
| Merge | Recursive strategy, rename-aware, criss-cross handling | BFS merge-base + line-level three-way merge; no rename tracking, nearest-ancestor base |
| Branches / HEAD / checkout | Yes, plus reflogs, worktrees, detached HEAD workflows | Yes (symbolic HEAD, checkout); no reflogs or worktrees |
| `.gitignore` | Full spec incl. per-directory files, `$GIT_DIR/info/exclude` | Root `.gitignore` subset: wildcards, `**`, dir rules, anchoring, negation |
| Packfiles / delta compression | Yes | No — loose objects only |
| Remotes (clone/fetch/push) | Yes | No |
| Tags, stash, rebase, cherry-pick, bisect, hooks | Yes | No |
| Submodules, LFS, sparse checkout | Yes | No |
| Interoperable with real `.git` | — | No: `.mini-git/` layout and JSON index differ |
| Performance | C, heavily optimized | Pure Python; see benchmarks — fine for small repos and teaching |

## Performance

Measured with `benchmarks/benchmark.py` on Python 3.12.3 (Linux x86_64,
shared-vCPU VM — expect run-to-run variance; ranges below span four
consecutive runs on that machine). Run the script to get numbers for
your own hardware.

| Benchmark | Measured range |
|---|---|
| 1,000 commits (write + add + commit each) | 3.0–7.8 s total (3.0–7.8 ms per commit) |
| Diff of 1,000 lines, 10% changed (mean of 20) | 37–47 ms |
| 5,000 blob writes | 0.33–0.71 ms per blob |
| Log walk over 500 commits | 137–388 ms |

Relative takeaways that hold across machines: a commit costs a few
milliseconds (dominated by file I/O and re-hashing, since the index
keeps no stat cache), the Myers diff handles a 1,000-line file in tens
of milliseconds, and history walks are linear in the number of commits
visited.

## Tests

92 tests across 9 files, all passing:

```console
$ python -m unittest discover -s tests
............................................................................................
----------------------------------------------------------------------
Ran 92 tests in 3.6s

OK
```

Coverage by file: object round-trips and the store (`test_objects.py`,
14), history chains and empty repos (`test_history.py`, 11), branches
and checkout (`test_branch.py`, 8), merges and conflicts
(`test_merge.py`, 13), Myers diff correctness — known cases, rebuild
verification, and random texts checked against difflib's edit distance
(`test_diff.py`, 14), status states (`test_status.py`, 10), `.gitignore`
rules (`test_ignore.py`, 13), persistence across reopening
(`test_persistence.py`, 6), and seeded random operation sequences that
verify repository-wide consistency — every ref resolves, every reachable
object parses (`test_random_ops.py`, 3).

## Design notes

- **Why `.mini-git/`?** So a mini-git repository can live inside a real
  Git checkout (like this project's own) without confusing either tool.
- **Why a JSON index?** Readability and trivial reopening. Real Git's
  binary index caches stat data for speed; mini-git re-hashes instead
  and accepts the cost (visible in the commit benchmark).
- **Merge-base** is the nearest common ancestor found by BFS from one
  side against the other's ancestor set. That matches Git's result for
  histories without criss-cross merges; Git's recursive strategy handles
  criss-cross by merging bases recursively, which mini-git does not.
- **Checkout** refuses to switch with staged or unstaged changes to
  tracked files, and preserves untracked files.

## Roadmap

- [ ] Annotated and lightweight tags
- [ ] `reset` (soft/mixed/hard) and single-file restore
- [ ] Rename detection in diff and merge
- [ ] Packfile-style delta compression for the object store
- [ ] Per-directory `.gitignore` files
- [ ] A small CLI mirroring `init/add/commit/status/log/branch/checkout/merge`
- [ ] Criss-cross-aware recursive merge-base

## License

MIT — see [LICENSE](LICENSE).
