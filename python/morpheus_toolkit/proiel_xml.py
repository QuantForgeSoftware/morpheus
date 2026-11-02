"""XML parsing that preserves in-root comments/PIs and rejects discarded metadata."""
from __future__ import annotations
import xml.etree.ElementTree as ET

class _MetadataBuilder(ET.TreeBuilder):
    """Refuse XML constructs the ElementTree document model would discard."""

    def __init__(self):
        super().__init__(insert_comments=True, insert_pis=True)
        self.depth = 0

    def start(self, tag, attrs):
        self.depth += 1
        return super().start(tag, attrs)

    def end(self, tag):
        result = super().end(tag)
        self.depth -= 1
        return result

    def comment(self, text):
        if not self.depth:
            raise ValueError("document-level comments outside the root are unsupported")
        return super().comment(text)

    def pi(self, target, text):
        if not self.depth:
            raise ValueError("document-level processing instructions outside the root are unsupported")
        return super().pi(target, text)

    def doctype(self, name, pubid, system):
        raise ValueError("DOCTYPE declarations are unsupported in annotation patches")


def parse_xml(data: bytes) -> ET.Element:
    parser = ET.XMLParser(target=_MetadataBuilder())
    return ET.fromstring(data, parser=parser)




from contextlib import contextmanager
import os
from pathlib import Path


@contextmanager
def editing_lock(source_path: str):
    """Serialize cooperating writers across source-inode replacement (POSIX).

    The stable sibling lock remains after use; flock releases automatically on
    process exit. External editors that do not honor it still require checksum
    rechecks. Source directories must permit creating this small lock file.
    """
    try:
        import fcntl
    except ImportError as exc:
        raise OSError("PROIEL editing locks require POSIX flock") from exc
    if Path(source_path).is_symlink():
        raise OSError("annotation source symlinks are unsupported; use the resolved source path")
    lock = Path(str(Path(source_path).resolve()) + '.proiel.lock')
    flags = os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(lock, flags, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)
