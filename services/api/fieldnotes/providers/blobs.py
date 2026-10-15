"""Private filesystem adapter for local development; never publicly served."""

from pathlib import Path
from uuid import UUID


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def put(self, workspace_id: str, blob_id: str, data: bytes) -> None:
        directory = self.root / str(UUID(workspace_id))
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / str(UUID(blob_id))
        with path.open("xb") as file:
            path.chmod(0o600)
            file.write(data)

    def get(self, workspace_id: str, blob_id: str) -> bytes:
        return (self.root / str(UUID(workspace_id)) / str(UUID(blob_id))).read_bytes()
