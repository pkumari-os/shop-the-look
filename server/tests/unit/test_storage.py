import pytest

from app.core.exceptions import StorageError
from app.storage.local import LocalStorageClient


@pytest.fixture()
def store(tmp_path):
    return LocalStorageClient(str(tmp_path))


class TestReadWriteExistsDelete:
    def test_write_then_read(self, store):
        store.write("a/b.txt", b"hello")
        assert store.read("a/b.txt") == b"hello"

    def test_exists_after_write(self, store):
        assert not store.exists("x.txt")
        store.write("x.txt", b"data")
        assert store.exists("x.txt")

    def test_delete(self, store):
        store.write("x.txt", b"data")
        store.delete("x.txt")
        assert not store.exists("x.txt")

    def test_delete_missing_no_error(self, store):
        store.delete("nonexistent.txt")

    def test_read_missing_raises(self, store):
        with pytest.raises(StorageError, match="not found"):
            store.read("nonexistent.txt")

    def test_overwrite(self, store):
        store.write("f.txt", b"v1")
        store.write("f.txt", b"v2")
        assert store.read("f.txt") == b"v2"

    def test_zero_byte_treated_as_missing(self, store, tmp_path):
        (tmp_path / "empty.txt").write_bytes(b"")
        with pytest.raises(StorageError, match="empty"):
            store.read("empty.txt")

    def test_exists_false_for_zero_byte(self, store, tmp_path):
        (tmp_path / "empty.txt").write_bytes(b"")
        assert not store.exists("empty.txt")


class TestPathTraversal:
    UNSAFE_KEYS = [
        "../etc/passwd",
        "a/../../etc/passwd",
        "a/b/../../../secret",
        "/absolute/path",
        "null\x00byte",
        "..secret",
        "foo/../../../bar",
    ]

    @pytest.mark.parametrize("key", UNSAFE_KEYS)
    def test_unsafe_key_rejected(self, store, key):
        with pytest.raises(StorageError):
            store.write(key, b"data")

    @pytest.mark.parametrize("key", UNSAFE_KEYS)
    def test_unsafe_key_read_rejected(self, store, key):
        with pytest.raises(StorageError):
            store.read(key)

    def test_empty_key_rejected(self, store):
        with pytest.raises(StorageError):
            store.write("", b"data")

    def test_whitespace_key_rejected(self, store):
        with pytest.raises(StorageError):
            store.write("   ", b"data")


class TestAtomicWrite:
    def test_no_tmp_file_left(self, store, tmp_path):
        store.write("f.txt", b"data")
        files = list(tmp_path.rglob("*.tmp"))
        assert len(files) == 0

    def test_subdirectories_created_lazily(self, store, tmp_path):
        assert not (tmp_path / "a" / "b").exists()
        store.write("a/b/c.txt", b"data")
        assert (tmp_path / "a" / "b" / "c.txt").exists()
