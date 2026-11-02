"""Strict MorphGNT file discovery and raw-row parsing shared by build/review.

Blank lines are the only skipped records. Unknown two-character POS/eight-field
parse values remain available for review flags; structural row/reference errors
fail. IDs are allocated later from the complete supplied inventory before slices.
No syntax, annotation, licensing, or corpus-completeness approval is implied.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

from . import proiel


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def discover_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise ValueError(f"not a MorphGNT directory: {directory}")
    files = sorted(directory.glob("*-morphgnt.txt"))
    if not files:
        raise ValueError("no MorphGNT source files")
    books = set()
    for path in files:
        match = re.fullmatch(r"([0-9]{2})-.+-morphgnt\.txt", path.name)
        if not match or match[1] not in proiel.BOOKS or not path.is_file():
            raise ValueError(f"unknown/malformed MorphGNT filename: {path.name}")
        if match[1] in books:
            raise ValueError(f"multiple source files for book {match[1]}")
        books.add(match[1])
    return files


def strict_source(directory: Path) -> tuple[list, list, list]:
    tokens, origins, inventory = [], [], []
    for path in discover_files(directory):
        data = path.read_bytes()
        rows = 0
        for lineno, line in enumerate(data.decode("utf-8").splitlines(), 1):
            if not line.strip():
                continue  # Only empty lines are intentionally ignored.
            fields = line.split()
            if len(fields) != 7:
                raise ValueError(f"{path.name}:{lineno}: expected exactly seven fields")
            ref, pos, parse, text, word, normalized, lemma = fields
            if (not re.fullmatch(r"[0-9]{6}", ref) or int(ref[:2]) != int(path.name[:2]) - 60
                    or int(ref[2:4]) < 1 or int(ref[4:6]) < 1):
                raise ValueError(f"{path.name}:{lineno}: malformed/mismatched NT-book-ordinal BBCCVV reference")
            if len(pos) != 2 or len(parse) != 8:
                raise ValueError(f"{path.name}:{lineno}: expected two-character POS/eight-character parse")
            token = proiel.MorphToken(proiel.BOOKS[path.name[:2]], int(ref[2:4]), int(ref[4:6]),
                                      pos, parse, text, word, normalized, lemma)
            if not token.form or not any(char.isalnum() for char in token.form):
                raise ValueError(f"{path.name}:{lineno}: source row has no surface word")
            tokens.append(token)
            origins.append({"file": path.name, "line": lineno, "reference": ref})
            rows += 1
        inventory.append({"file": path.name, "sha256": _sha(data), "bytes": len(data), "rows": rows})
    if not tokens:
        raise ValueError("no MorphGNT source rows")
    return tokens, origins, inventory



def verify_inventory(directory: Path, inventory: list[dict]) -> None:
    """Reject changed, removed, replaced, or added source files before publishing."""
    current = []
    for path in discover_files(directory):
        data = path.read_bytes()
        current.append({"file": path.name, "sha256": _sha(data), "bytes": len(data)})
    expected = [{key: entry[key] for key in ("file", "sha256", "bytes")} for entry in inventory]
    if current != expected:
        raise ValueError("MorphGNT source inventory changed during preparation")
