"""Private local originals. Keys are server-generated; filenames never become paths."""

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    @staticmethod
    def sync_directory(directory: Path) -> None:
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def directory(self, workspace_id: str) -> Path:
        return self.root / hashlib.sha256(workspace_id.encode()).hexdigest()

    def path(self, workspace_id: str, blob_id: str) -> Path:
        return self.directory(workspace_id) / str(UUID(blob_id))

    def put(self, workspace_id: str, blob_id: str, data: bytes) -> None:
        directory = self.directory(workspace_id)
        directory.mkdir(mode=0o700, exist_ok=True)
        descriptor = os.open(
            self.path(workspace_id, blob_id),
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        self.sync_directory(directory)
        self.sync_directory(self.root)
        self.sync_directory(self.root.parent)

    def get(self, workspace_id: str, blob_id: str, limit: int = 25 * 1024 * 1024) -> bytes:
        descriptor = os.open(self.path(workspace_id, blob_id), os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as file:
            data = file.read(limit + 1)
        if len(data) > limit:
            raise OSError("Original exceeds expected size")
        return data

    def remove(self, workspace_id: str, blob_id: str) -> None:
        self.path(workspace_id, blob_id).unlink(missing_ok=True)
        directory = self.directory(workspace_id)
        if directory.exists():
            self.sync_directory(directory)

    def objects(self, workspace_id: str) -> Iterator[tuple[str, float]]:
        directory = self.directory(workspace_id)
        if not directory.exists():
            return
        for path in directory.iterdir():
            if path.is_symlink() or not path.is_file():
                continue
            try:
                blob_id = str(UUID(path.name))
            except ValueError:
                continue
            yield blob_id, path.stat().st_mtime
