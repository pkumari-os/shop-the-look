import os
from pathlib import Path

from app.core.exceptions import StorageError
from app.storage.base import BlobStore

_UNSAFE_PATTERNS = ("..", "\x00")


class LocalStorageClient(BlobStore):
    def __init__(self, root_dir: str) -> None:
        self._root = Path(root_dir)

    def _validate_key(self, key: str) -> None:
        if not key or not key.strip():
            raise StorageError("invalid_key", "Key must not be empty")
        if key.startswith("/"):
            raise StorageError("invalid_key", f"Key must not start with /: {key!r}")
        for pat in _UNSAFE_PATTERNS:
            if pat in key:
                raise StorageError("invalid_key", f"Key contains unsafe pattern: {key!r}")

    def _resolve(self, key: str) -> Path:
        self._validate_key(key)
        resolved = (self._root / key).resolve()
        if not str(resolved).startswith(str(self._root.resolve())):
            raise StorageError("invalid_key", f"Path traversal detected: {key!r}")
        return resolved

    def read(self, key: str) -> bytes:
        path = self._resolve(key)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise StorageError("not_found", f"File not found: {key}")
        except PermissionError as exc:
            raise StorageError("permission_denied", str(exc))
        if len(data) == 0:
            raise StorageError("not_found", f"File is empty (treated as missing): {key}")
        return data

    def write(self, key: str, data: bytes) -> None:
        path = self._resolve(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(data)
            os.replace(str(tmp), str(path))
        except PermissionError as exc:
            raise StorageError("permission_denied", str(exc))
        except OSError as exc:
            raise StorageError("write_failed", str(exc))

    def exists(self, key: str) -> bool:
        path = self._resolve(key)
        return path.is_file() and path.stat().st_size > 0

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        try:
            path.unlink(missing_ok=True)
        except PermissionError as exc:
            raise StorageError("permission_denied", str(exc))
