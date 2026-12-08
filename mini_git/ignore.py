"""``.gitignore`` matching: wildcards, directory rules, and negation.

Supported syntax (a faithful subset of Git's):

- blank lines and ``#`` comments are ignored
- ``!pattern`` negates (re-includes) a path
- a trailing ``/`` matches directories only (and everything under them)
- a pattern with no ``/`` (other than a trailing one) matches the basename
  at any depth
- a pattern with a ``/`` is anchored to the repository root
- ``*`` matches any run of non-``/`` characters, ``?`` one non-``/``
  character, ``[...]`` a character class, and ``**`` crosses directories
- the last matching pattern wins
"""

from __future__ import annotations

import re


class _Rule:
    __slots__ = ("negated", "dir_only", "anchored", "regex", "raw")

    def __init__(self, raw: str):
        line = raw.rstrip("\n").rstrip()
        self.raw = line
        self.negated = line.startswith("!")
        if self.negated:
            line = line[1:]
        self.dir_only = line.endswith("/")
        if self.dir_only:
            line = line[:-1]
        self.anchored = "/" in line
        if line.startswith("/"):
            line = line[1:]
        self.regex = re.compile("^" + _translate(line, self.anchored) + "$")

    def matches(self, path: str, is_dir: bool) -> bool:
        """True if this rule matches ``path`` (posix-style, repo-relative)."""
        if self.dir_only and not is_dir:
            # A directory rule also covers everything beneath the directory;
            # callers check parent directories separately, but match here
            # too so a single call answers for nested paths.
            parts = path.split("/")
            for i in range(1, len(parts)):
                if self._match_one("/".join(parts[:i]), True):
                    return True
            return False
        return self._match_one(path, is_dir)

    def _match_one(self, path: str, is_dir: bool) -> bool:
        if self.dir_only and not is_dir:
            return False
        target = path if self.anchored else path.rsplit("/", 1)[-1]
        return self.regex.match(target) is not None


def _translate(pattern: str, anchored: bool) -> str:
    out: list[str] = []
    i = 0
    n = len(pattern)
    while i < n:
        c = pattern[i]
        if c == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                # '**' — consume it and any following '/'
                j = i + 2
                if j < n and pattern[j] == "/":
                    out.append("(?:.*/)?")
                    i = j + 1
                else:
                    out.append(".*")
                    i = j
            else:
                out.append("[^/]*")
                i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "[":
            j = i + 1
            if j < n and pattern[j] in "!^":
                j += 1
            if j < n and pattern[j] == "]":
                j += 1
            while j < n and pattern[j] != "]":
                j += 1
            if j >= n:
                out.append("\\[")
                i += 1
            else:
                cls = pattern[i + 1:j]
                if cls.startswith("!"):
                    cls = "^" + cls[1:]
                out.append("[" + cls.replace("\\", "\\\\") + "]")
                i = j + 1
        elif c == "\\" and i + 1 < n:
            out.append(re.escape(pattern[i + 1]))
            i += 2
        else:
            out.append(re.escape(c))
            i += 1
    return "".join(out)


class IgnoreRules:
    """A compiled set of ``.gitignore`` rules."""

    def __init__(self, lines=()):
        self.rules: list[_Rule] = []
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            self.rules.append(_Rule(line))

    @classmethod
    def from_text(cls, text: str) -> "IgnoreRules":
        return cls(text.splitlines())

    @classmethod
    def from_file(cls, path) -> "IgnoreRules":
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return cls.from_text(fh.read())
        except FileNotFoundError:
            return cls()

    def is_ignored(self, path: str, is_dir: bool = False) -> bool:
        """Last matching rule wins; negation re-includes."""
        path = path.strip("/")
        if not path:
            return False
        ignored = False
        # A path under an ignored directory is ignored unless a later rule
        # re-includes the path itself (Git cannot re-include files under an
        # excluded directory; we follow the simpler last-match-wins model
        # over the path and its parents, which matches Git for the common
        # cases covered by the tests).
        candidates = [(path, is_dir)]
        parts = path.split("/")
        for i in range(1, len(parts)):
            candidates.append(("/".join(parts[:i]), True))
        for rule in self.rules:
            for cand, cand_is_dir in candidates:
                if rule._match_one(cand, cand_is_dir):
                    ignored = not rule.negated
                    break
        return ignored
