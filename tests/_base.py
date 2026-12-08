"""Shared test scaffolding: a fresh repository per test, fixed timestamps."""

import tempfile
import unittest
from pathlib import Path

from mini_git import Repository


class RepoTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.repo = Repository.init(
            self.root, author_name="Test Author", author_email="test@example.com"
        )
        self._ts = 1700000000

    def next_ts(self) -> int:
        self._ts += 60
        return self._ts

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def commit_file(self, name: str, text: str, message: str) -> str:
        self.write(name, text)
        self.repo.add(name)
        return self.repo.commit(message, timestamp=self.next_ts())

    def commit_all(self, message: str) -> str:
        self.repo.add_all()
        return self.repo.commit(message, timestamp=self.next_ts())
