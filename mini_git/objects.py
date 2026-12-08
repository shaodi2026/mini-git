"""Content-addressable object model: blob, tree, and commit.

Object framing follows real Git: ``"<type> <payload-length>\\0<payload>"``.
The SHA-1 of the framed bytes is the object id. Tree payloads use Git's
binary entry format: ``"<mode> <name>\\0<20-byte SHA-1>"`` repeated,
entries sorted by name. Commit payloads use Git's header layout
(``tree``/``parent``/``author``/``committer`` lines, blank line, message).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

BLOB = "blob"
TREE = "tree"
COMMIT = "commit"

MODE_FILE = "100644"
MODE_EXEC = "100755"
MODE_TREE = "40000"


def frame(obj_type: str, payload: bytes) -> bytes:
    return f"{obj_type} {len(payload)}\0".encode("ascii") + payload


def hash_object(obj_type: str, payload: bytes) -> str:
    """Return the SHA-1 hex id of a framed object."""
    return hashlib.sha1(frame(obj_type, payload)).hexdigest()


def unframe(data: bytes) -> tuple[str, bytes]:
    """Split framed object bytes into (type, payload), validating length."""
    nul = data.index(b"\0")
    header = data[:nul].decode("ascii")
    obj_type, _, size_str = header.partition(" ")
    payload = data[nul + 1:]
    if int(size_str) != len(payload):
        raise ValueError(
            f"object size mismatch: header says {size_str}, payload is {len(payload)}"
        )
    if obj_type not in (BLOB, TREE, COMMIT):
        raise ValueError(f"unknown object type: {obj_type!r}")
    return obj_type, payload


# --------------------------------------------------------------------------
# Blob
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Blob:
    data: bytes

    @property
    def type(self) -> str:
        return BLOB

    def serialize(self) -> bytes:
        return self.data

    @classmethod
    def deserialize(cls, payload: bytes) -> "Blob":
        return cls(data=payload)

    @property
    def oid(self) -> str:
        return hash_object(BLOB, self.data)


# --------------------------------------------------------------------------
# Tree
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class TreeEntry:
    mode: str
    name: str
    oid: str  # hex

    @property
    def is_tree(self) -> bool:
        return self.mode == MODE_TREE


@dataclass
class Tree:
    entries: list[TreeEntry] = field(default_factory=list)

    @property
    def type(self) -> str:
        return TREE

    def serialize(self) -> bytes:
        out = bytearray()
        for entry in sorted(self.entries, key=lambda e: e.name):
            if "/" in entry.name or "\0" in entry.name or not entry.name:
                raise ValueError(f"invalid tree entry name: {entry.name!r}")
            out += f"{entry.mode} {entry.name}\0".encode("utf-8")
            out += bytes.fromhex(entry.oid)
        return bytes(out)

    @classmethod
    def deserialize(cls, payload: bytes) -> "Tree":
        entries: list[TreeEntry] = []
        pos = 0
        while pos < len(payload):
            space = payload.index(b" ", pos)
            mode = payload[pos:space].decode("ascii")
            nul = payload.index(b"\0", space)
            name = payload[space + 1:nul].decode("utf-8")
            raw = payload[nul + 1:nul + 21]
            if len(raw) != 20:
                raise ValueError("truncated tree entry")
            entries.append(TreeEntry(mode=mode, name=name, oid=raw.hex()))
            pos = nul + 21
        return cls(entries=entries)

    @property
    def oid(self) -> str:
        return hash_object(TREE, self.serialize())


# --------------------------------------------------------------------------
# Commit
# --------------------------------------------------------------------------

@dataclass
class Commit:
    tree: str
    parents: list[str] = field(default_factory=list)
    author_name: str = "Mini Git"
    author_email: str = "mini-git@example.com"
    timestamp: int = 0
    message: str = ""

    @property
    def type(self) -> str:
        return COMMIT

    def serialize(self) -> bytes:
        lines = [f"tree {self.tree}"]
        for parent in self.parents:
            lines.append(f"parent {parent}")
        ident = f"{self.author_name} <{self.author_email}> {self.timestamp} +0000"
        lines.append(f"author {ident}")
        lines.append(f"committer {ident}")
        body = "\n".join(lines) + "\n\n" + self.message
        if not body.endswith("\n"):
            body += "\n"
        return body.encode("utf-8")

    @classmethod
    def deserialize(cls, payload: bytes) -> "Commit":
        text = payload.decode("utf-8")
        header, _, message = text.partition("\n\n")
        tree = ""
        parents: list[str] = []
        name, email, ts = "Mini Git", "mini-git@example.com", 0
        for line in header.split("\n"):
            key, _, value = line.partition(" ")
            if key == "tree":
                tree = value.strip()
            elif key == "parent":
                parents.append(value.strip())
            elif key == "author":
                # "Name <email> timestamp +0000"
                lt = value.index("<")
                gt = value.index(">", lt)
                name = value[:lt].strip()
                email = value[lt + 1:gt]
                rest = value[gt + 1:].strip().split()
                if rest:
                    ts = int(rest[0])
        if not tree:
            raise ValueError("commit object has no tree")
        return cls(
            tree=tree,
            parents=parents,
            author_name=name,
            author_email=email,
            timestamp=ts,
            message=message.rstrip("\n"),
        )

    @property
    def oid(self) -> str:
        return hash_object(COMMIT, self.serialize())

    @property
    def summary(self) -> str:
        return self.message.split("\n", 1)[0] if self.message else ""
