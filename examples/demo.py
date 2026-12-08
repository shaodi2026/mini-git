"""End-to-end demo of mini-git: init, commit, branch, merge, log.

Runs in a temporary directory with fixed timestamps, so the output
(including object ids) is identical on every run.

Usage:  python examples/demo.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_git import Repository


def write(repo: Repository, name: str, text: str) -> None:
    path = repo.worktree / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Repository.init(Path(tmp) / "demo", author_name="Ada",
                               author_email="ada@example.com")
        print(f"Initialized empty repository (branch: {repo.current_branch()})")

        write(repo, "hello.txt", "hello\nworld\n")
        write(repo, "notes/todo.txt", "write docs\n")
        repo.add_all()
        print("Status after add:", ", ".join(repo.status().staged))
        c1 = repo.commit("Initial commit", timestamp=1700000000)
        print(f"[{repo.current_branch()} {c1[:7]}] Initial commit")

        write(repo, "hello.txt", "hello\nbrave new world\n")
        print("--- diff (worktree vs index) ---")
        print(repo.diff(), end="")
        repo.add("hello.txt")
        c2 = repo.commit("Greet the brave new world", timestamp=1700000060)
        print(f"[{repo.current_branch()} {c2[:7]}] Greet the brave new world")

        repo.checkout("feature", create=True)
        print(f"Switched to branch '{repo.current_branch()}'")
        write(repo, "notes/todo.txt", "write docs\nship it\n")
        repo.add("notes/todo.txt")
        c3 = repo.commit("Add shipping to the todo list", timestamp=1700000120)
        print(f"[{repo.current_branch()} {c3[:7]}] Add shipping to the todo list")

        repo.checkout("main")
        print(f"Switched to branch '{repo.current_branch()}'")
        print("notes/todo.txt on main:", repr(
            (repo.worktree / "notes/todo.txt").read_text(encoding="utf-8")))

        write(repo, "hello.txt", "hello\nbrave new world\nexclamation!\n")
        repo.add("hello.txt")
        c4 = repo.commit("Add an exclamation", timestamp=1700000180)
        print(f"[{repo.current_branch()} {c4[:7]}] Add an exclamation")

        outcome = repo.merge("feature", timestamp=1700000240)
        print(f"Merge outcome: {outcome.kind} ({outcome.commit[:7]})")
        print("notes/todo.txt after merge:", repr(
            (repo.worktree / "notes/todo.txt").read_text(encoding="utf-8")))

        print("--- log ---")
        for oid, commit in repo.log():
            parents = " ".join(p[:7] for p in commit.parents) or "(root)"
            print(f"{oid[:7]} parents: {parents}  {commit.summary}")
        print("Status clean:", repo.status().is_clean)


if __name__ == "__main__":
    main()
